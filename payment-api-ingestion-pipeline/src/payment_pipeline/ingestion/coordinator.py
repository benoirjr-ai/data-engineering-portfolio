from uuid import UUID
from datetime import datetime, timedelta
from typing import Literal

from payment_pipeline.ingestion.ingestion_checkpoints import (
    IngestionCheckpointRepository,
)
from payment_pipeline.ingestion.ingested_events import (
    IngestedEventRepository,
)
from payment_pipeline.ingestion.ingestion_runs import (
    IngestionRunRepository,
)
from payment_pipeline.ingestion.extraction_window import (
    DEFAULT_OVERLAP,
    calculate_updated_since,
)

class PayloadChangedError(RuntimeError):

    def __init__(
            self,
            account_id: str,
            event_id: str,
            existing_hash: str,
            incoming_hash: str,
    ):
        self.account_id = account_id
        self.event_id = event_id
        self.existing_hash = existing_hash
        self.incoming_hash = incoming_hash

        super().__init__(
            f"Payload changed for event {event_id} "
            f"belonging to {account_id}."
        )


class IngestionCoordinator:

    def __init__(
        self,
        run_repository: IngestionRunRepository,
        checkpoint_repository: IngestionCheckpointRepository,
        event_repository: IngestedEventRepository
    ):
        self._run_repository = run_repository
        self._checkpoint_repository = checkpoint_repository
        self._event_repository = event_repository


    def start_ingestion(self, account_id: str) -> UUID:

        run_id = self._run_repository.create_run(account_id)

        try:
            self._checkpoint_repository.ensure_checkpoint(account_id)

        except Exception as exc:
            try:
                self._run_repository.mark_failed(
                    run_id=run_id,
                    records_fetched=0,
                    records_persisted=0,
                    error_message=f"Checkpoint initialization failed: {exc}",
                )
            except Exception as recovery_error:
                exc.add_note(
                    f"Additionally, marking run {run_id} as FAILED failed: "
                    f"{recovery_error}"
                )

            raise

        return run_id


    def register_persisted_event(
            self,
            run_id: UUID,
            account_id: str,
            event_id: str,
            transaction_id: str,
            source_updated_at: datetime,
            payload_hash: str,
            bronze_uri: str,
            records_fetched: int,
            records_persisted: int,
    ) -> Literal["inserted", "duplicate"]:

        self.validate_run(run_id, account_id)

        result = self._event_repository.register_event(
            account_id=account_id,
            event_id=event_id,
            transaction_id=transaction_id,
            source_updated_at=source_updated_at,
            payload_hash=payload_hash,
            bronze_uri=bronze_uri,
        )

        if result == "payload_changed":

            existing_hash = self._event_repository.get_payload_hash(
                account_id=account_id,
                event_id=event_id,
            )

            if existing_hash is None:
                raise RuntimeError(
                    f"Existing payload hash could not be retrieved "
                    f"for event {event_id}."
                )

            error = PayloadChangedError(
                account_id=account_id,
                event_id=event_id,
                existing_hash=existing_hash,
                incoming_hash=payload_hash,
            )

            try:
                self.fail_ingestion(
                    run_id=run_id,
                    records_fetched=records_fetched,
                    records_persisted=records_persisted,
                    error_message=str(error),
                )
            except Exception as recovery_error:
                error.add_note(
                    f"Additionally, marking run {run_id} as FAILED failed: "
                    f"{recovery_error}"
                )

            raise error

        self._checkpoint_repository.update_checkpoint(
            account_id=account_id,
            last_updated_at=source_updated_at,
            last_event_id=event_id,
        )

        return result
    

    def complete_ingestion(
            self,
            run_id: UUID,
            records_fetched: int,
            records_persisted: int,
    ) -> None:

        self._run_repository.mark_succeeded(
            run_id=run_id,
            records_fetched=records_fetched,
            records_persisted=records_persisted,
        )


    def fail_ingestion(
            self,
            run_id: UUID,
            records_fetched: int,
            records_persisted: int,
            error_message: str,
    ) -> None:

        self._run_repository.mark_failed(
            run_id=run_id,
            records_fetched=records_fetched,
            records_persisted=records_persisted,
            error_message=error_message,
        )


    def validate_run(self, run_id: UUID, account_id: str) -> None:
        run = self._run_repository.get_run(run_id)

        if run is None:
            raise ValueError(f"Ingestion run {run_id} does not exist.")

        if run["account_id"] != account_id:
            raise ValueError(
                "Ingestion run does not belong to the supplied account."
            )

        if run["status"] != "RUNNING":
            raise ValueError(
                f"Cannot process events for a run with status {run['status']}."
            )

    def get_checkpoint(self, account_id: str) -> dict[str, object] | None:
        return self._checkpoint_repository.get_checkpoint(account_id)


    def get_extraction_start(
            self,
            account_id: str,
            overlap: timedelta = DEFAULT_OVERLAP,
    ) -> datetime | None:
        checkpoint = self.get_checkpoint(account_id)

        return calculate_updated_since(checkpoint, overlap)