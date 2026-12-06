from dataclasses import dataclass
from uuid import UUID

from payment_pipeline.ingestion.api_client import PaymentAPIClient
from payment_pipeline.ingestion.coordinator import (
    IngestionCoordinator,
    PayloadChangedError,
)
from payment_pipeline.ingestion.ingestion_service import IngestionService
from payment_pipeline.storage.bronze import BronzePayloadConflictError


@dataclass
class IngestionSummary:
    run_id: UUID
    records_fetched: int
    records_persisted: int
    records_duplicate: int


class IngestionPipeline:

    def __init__(
            self,
            coordinator: IngestionCoordinator,
            ingestion_service: IngestionService,
            api_client: PaymentAPIClient,
    ):
        self._coordinator = coordinator
        self._ingestion_service = ingestion_service
        self._api_client = api_client

    def run(self, account_id: str) -> IngestionSummary:
        run_id = self._coordinator.start_ingestion(account_id)

        fetched = 0
        persisted = 0
        duplicates = 0

        try:
            update_since = self._coordinator.get_extraction_start(account_id)

            for event in self._api_client.iter_events(
                updated_since=update_since
            ):
                fetched += 1

                result = self._ingestion_service.persist_event(
                    run_id=run_id,
                    account_id=account_id,
                    event=event,
                    records_fetched=fetched,
                    records_persisted=persisted,
                )

                if result == "inserted":
                    persisted += 1
                else:
                    duplicates += 1

            self._coordinator.complete_ingestion(
                run_id=run_id,
                records_fetched=fetched,
                records_persisted=persisted,
            )

        except (PayloadChangedError, BronzePayloadConflictError):
            # The service has already failed the run and recorded ther anomaly.
            raise

        except Exception as exc:
            try:
                self._coordinator.fail_ingestion(
                    run_id=run_id,
                    records_fetched=fetched,
                    records_persisted=persisted,
                    error_message=str(exc),
                )
            except Exception as fail_error:
                exc.add_note(
                    f"Additionally, marking run {run_id} as FAILED "
                    f"failed: {fail_error}"
                )

            raise

        return IngestionSummary(
            run_id=run_id,
            records_fetched=fetched,
            records_persisted=persisted,
            records_duplicate=duplicates,
        )