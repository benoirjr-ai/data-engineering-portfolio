from typing import Literal
from uuid import UUID

from payment_pipeline.ingestion.api_models import PaymentEvent
from payment_pipeline.ingestion.coordinator import (
    IngestionCoordinator
)
from payment_pipeline.storage.bronze import BronzeStorage, BronzePayloadConflictError
from payment_pipeline.storage.dead_letter import DeadLetterQueue


class IngestionService:

    def __init__(
            self,
            coordinator: IngestionCoordinator,
            bronze_storage: BronzeStorage,
            dead_letter_queue: DeadLetterQueue,
    ):
        self._coordinator = coordinator
        self._bronze_storage = bronze_storage
        self._dead_letter_queue = dead_letter_queue


    def persist_event(
            self,
            run_id: UUID,
            account_id: str,
            event: PaymentEvent,
            records_fetched: int,
            records_persisted: int,
    ) -> Literal["inserted", "duplicate"]:

        # 1. Validate the run before touching Bronze.
        self._coordinator.validate_run(run_id, account_id)

        try:
            # 2. Persist the event to Bronze.
            bronze_result = self._bronze_storage.write_event(
                account_id=account_id,
                event=event,
            )

        except BronzePayloadConflictError as conflict:

            # 3. Preserve the changed payload in the DLQ.
            try: 
                self._dead_letter_queue.write_anomaly(
                    run_id=run_id,
                    account_id=account_id,
                    event=event,
                    existing_payload_hash=conflict.existing_hash,
                    incoming_payload_hash=conflict.incoming_hash,
                )

            except Exception as dlq_error:

                # DLQ failure must not prevent us from failing the run.
                try:
                    self._coordinator.fail_ingestion(
                        run_id=run_id,
                        records_fetched=records_fetched,
                        records_persisted=records_persisted,
                        error_message=(
                            f"{conflict} DLQ persistence failed: {dlq_error}"
                        ),
                    )

                except Exception as fail_error:
                    dlq_error.add_note(
                        f"Additionally, marking run {run_id} as FAILED "
                        f"failed: {fail_error}"
                    )

                raise RuntimeError(
                    f"Could not persist anomaly to DLQ: {dlq_error}"
                ) from dlq_error

            # 4. DLQ succeeded. Now fail the ingestion run.
            try:
                self._coordinator.fail_ingestion(
                    run_id=run_id,
                    records_fetched=records_fetched,
                    records_persisted=records_persisted,
                    error_message=str(conflict),
                )

            except Exception as fail_error:
                conflict.add_note(
                    f"DLQ record was persisted, but marking run "
                    f"{run_id} as FAILED failed: {fail_error}"
                )
            raise

        # 5. Register the successfully persisted event in PostgreSQL.
        return self._coordinator.register_persisted_event(
            run_id=run_id,
            account_id=account_id,
            event_id=event.event_id,
            transaction_id=event.transaction_id,
            source_updated_at=event.updated_at,
            payload_hash=bronze_result.payload_hash,
            bronze_uri=bronze_result.uri,
            records_fetched=records_fetched,
            records_persisted=(
                records_persisted + 1
                if bronze_result.created
                else records_persisted
            ),
        )
        
