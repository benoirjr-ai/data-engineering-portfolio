from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4
import pytest 

from payment_pipeline.ingestion.api_models import PaymentEvent
from payment_pipeline.ingestion.ingestion_service import IngestionService
from payment_pipeline.storage.bronze import BronzePayloadConflictError

def test_persist_event_registers_new_event_and_increments_count():
    coordinator = Mock()
    bronze_storage = Mock()
    dead_letter_queue = Mock()

    service = IngestionService(
        coordinator=coordinator,
        bronze_storage=bronze_storage,
        dead_letter_queue=dead_letter_queue,
    )

    run_id = uuid4()
    account_id = "merchant_A"

    event = PaymentEvent(
        event_id="EVT001",
        transaction_id="TXN100",
        status="AUTHORIZED",
        amount="500.00",
        currency="USD",
        created_at=datetime(2026, 11, 24, 10, 0, tzinfo=timezone.utc),
        updated_at=datetime(2026, 11, 24, 10, 5, tzinfo=timezone.utc),
    )

    bronze_storage.write_event.return_value = SimpleNamespace(
        payload_hash="a" * 64,
        uri="file:///bronze/EVT001.json",
        created=True,
    )

    coordinator.register_persisted_event.return_value = "inserted"

    result = service.persist_event(
        run_id=run_id,
        account_id=account_id,
        event=event,
        records_fetched=1,
        records_persisted=0,
    )

    assert result == "inserted"

    coordinator.validate_run.assert_called_once_with(
        run_id,
        account_id,
    )

    bronze_storage.write_event.assert_called_once_with(
        account_id=account_id,
        event=event,
    )

    coordinator.register_persisted_event.assert_called_once_with(
        run_id=run_id,
        account_id=account_id,
        event_id="EVT001",
        transaction_id="TXN100",
        source_updated_at=event.updated_at,
        payload_hash="a" * 64,
        bronze_uri="file:///bronze/EVT001.json",
        records_fetched=1,
        records_persisted=1,
    )

    dead_letter_queue.write_anomaly.assert_not_called()

def test_persist_duplicate_event_does_not_increment_count():
    coordinator = Mock()
    bronze_storage = Mock()
    dead_letter_queue = Mock()

    service = IngestionService(
        coordinator=coordinator,
        bronze_storage=bronze_storage,
        dead_letter_queue=dead_letter_queue,
    )

    run_id = uuid4()
    account_id = "merchant_A"

    event = PaymentEvent(
        event_id="EVT001",
        transaction_id="TXN100",
        status="AUTHORIZED",
        amount="500.00",
        currency="USD",
        created_at=datetime(2026, 11, 24, 10, 0, tzinfo=timezone.utc),
        updated_at=datetime(2026, 11, 24, 10, 5, tzinfo=timezone.utc),
    )

    bronze_storage.write_event.return_value = SimpleNamespace(
        payload_hash="a" * 64,
        uri="file:///bronze/EVT001.json",
        created=False,
    )

    coordinator.register_persisted_event.return_value = "duplicate"

    result = service.persist_event(
        run_id=run_id,
        account_id=account_id,
        event=event,
        records_fetched=5,
        records_persisted=3,
    )

    assert result == "duplicate"

    coordinator.register_persisted_event.assert_called_once_with(
        run_id=run_id,
        account_id=account_id,
        event_id="EVT001",
        transaction_id="TXN100",
        source_updated_at=event.updated_at,
        payload_hash="a" * 64,
        bronze_uri="file:///bronze/EVT001.json",
        records_fetched=5,
        records_persisted=3,
    )

    dead_letter_queue.write_anomaly.assert_not_called()

def test_persist_event_sends_payload_conflict_to_dlq_and_fails_run():
    coordinator = Mock()
    bronze_storage = Mock()
    dead_letter_queue = Mock()

    service = IngestionService(
        coordinator=coordinator,
        bronze_storage=bronze_storage,
        dead_letter_queue=dead_letter_queue,
    )

    run_id = uuid4()
    account_id = "merchant_A"

    event = PaymentEvent(
        event_id="EVT001",
        transaction_id="TXN100",
        status="AUTHORIZED",
        amount="500.00",
        currency="USD",
        created_at=datetime(2026, 11, 24, 10, 0, tzinfo=timezone.utc),
        updated_at=datetime(2026, 11, 24, 10, 5, tzinfo=timezone.utc),
    )

    conflict = BronzePayloadConflictError(
        account_id=account_id,
        event_id=event.event_id,
        existing_hash="a" * 64,
        incoming_hash="b" * 64,
    )

    bronze_storage.write_event.side_effect = conflict

    with pytest.raises(BronzePayloadConflictError) as exc_info:
        service.persist_event(
            run_id=run_id,
            account_id=account_id,
            event=event,
            records_fetched=5,
            records_persisted=3,
        )

    assert exc_info.value is conflict

    dead_letter_queue.write_anomaly.assert_called_once_with(
        run_id=run_id,
        account_id=account_id,
        event=event,
        existing_payload_hash="a" * 64,
        incoming_payload_hash="b" * 64,
    )

    coordinator.fail_ingestion.assert_called_once_with(
        run_id=run_id,
        records_fetched=5,
        records_persisted=3,
        error_message=str(conflict),
    )

    coordinator.register_persisted_event.assert_not_called()

def test_persist_event_fails_run_when_dlq_write_fails():
    coordinator = Mock()
    bronze_storage = Mock()
    dead_letter_queue = Mock()

    service = IngestionService(
        coordinator=coordinator,
        bronze_storage=bronze_storage,
        dead_letter_queue=dead_letter_queue,
    )

    run_id = uuid4()
    account_id = "merchant_A"

    event = PaymentEvent(
        event_id="EVT001",
        transaction_id="TXN100",
        status="AUTHORIZED",
        amount="500.00",
        currency="USD",
        created_at=datetime(2026, 11, 24, 10, 0, tzinfo=timezone.utc),
        updated_at=datetime(2026, 11, 24, 10, 5, tzinfo=timezone.utc),
    )

    conflict = BronzePayloadConflictError(
        account_id=account_id,
        event_id=event.event_id,
        existing_hash="a" * 64,
        incoming_hash="b" * 64,
    )

    bronze_storage.write_event.side_effect = conflict

    dead_letter_queue.write_anomaly.side_effect = RuntimeError(
        "DLQ storage unavailable"
    )

    with pytest.raises(
        RuntimeError,
        match="Could not persist anomaly to DLQ",
    ) as exc_info:
        service.persist_event(
            run_id=run_id,
            account_id=account_id,
            event=event,
            records_fetched=5,
            records_persisted=3,
        )

    # The DLQ error is preserved as the exception cause.
    assert isinstance(exc_info.value.__cause__, RuntimeError)
    assert str(exc_info.value.__cause__) == "DLQ storage unavailable"

    coordinator.fail_ingestion.assert_called_once()

    failure_kwargs = coordinator.fail_ingestion.call_args.kwargs

    assert failure_kwargs["run_id"] == run_id
    assert failure_kwargs["records_fetched"] == 5
    assert failure_kwargs["records_persisted"] == 3
    assert "DLQ persistence failed" in failure_kwargs["error_message"]

    coordinator.register_persisted_event.assert_not_called()

def test_persist_event_preserves_dlq_error_when_run_failure_also_fails():
    coordinator = Mock()
    bronze_storage = Mock()
    dead_letter_queue = Mock()

    service = IngestionService(
        coordinator=coordinator,
        bronze_storage=bronze_storage,
        dead_letter_queue=dead_letter_queue,
    )

    run_id = uuid4()
    account_id = "merchant_A"

    event = PaymentEvent(
        event_id="EVT001",
        transaction_id="TXN100",
        status="AUTHORIZED",
        amount="500.00",
        currency="USD",
        created_at=datetime(2026, 11, 24, 10, 0, tzinfo=timezone.utc),
        updated_at=datetime(2026, 11, 24, 10, 5, tzinfo=timezone.utc),
    )

    conflict = BronzePayloadConflictError(
        account_id=account_id,
        event_id=event.event_id,
        existing_hash="a" * 64,
        incoming_hash="b" * 64,
    )

    bronze_storage.write_event.side_effect = conflict

    dlq_error = RuntimeError("DLQ storage unavailable")
    fail_error = RuntimeError("Run repository unavailable")

    dead_letter_queue.write_anomaly.side_effect = dlq_error
    coordinator.fail_ingestion.side_effect = fail_error

    with pytest.raises(
        RuntimeError,
        match="Could not persist anomaly to DLQ",
    ) as exc_info:
        service.persist_event(
            run_id=run_id,
            account_id=account_id,
            event=event,
            records_fetched=5,
            records_persisted=3,
        )

    # The raised service error is chained to the original DLQ error.
    assert exc_info.value.__cause__ is dlq_error

    # The secondary recovery failure is attached to the DLQ error.
    assert any(
        "Run repository unavailable" in note
        for note in dlq_error.__notes__
    )

    coordinator.fail_ingestion.assert_called_once_with(
        run_id=run_id,
        records_fetched=5,
        records_persisted=3,
        error_message=(
            f"{conflict} DLQ persistence failed: {dlq_error}"
        ),
    )

    coordinator.register_persisted_event.assert_not_called()

def test_persist_event_rejects_invalid_run_before_storage():
    coordinator = Mock()
    bronze_storage = Mock()
    dead_letter_queue = Mock()

    service = IngestionService(
        coordinator=coordinator,
        bronze_storage=bronze_storage,
        dead_letter_queue=dead_letter_queue,
    )

    run_id = uuid4()
    account_id = "merchant_A"

    event = PaymentEvent(
        event_id="EVT001",
        transaction_id="TXN100",
        status="AUTHORIZED",
        amount="500.00",
        currency="USD",
        created_at=datetime(
            2026, 11, 24, 10, 0, tzinfo=timezone.utc
        ),
        updated_at=datetime(
            2026, 11, 24, 10, 5, tzinfo=timezone.utc
        ),
    )

    validation_error = ValueError("Ingestion run does not exist.")
    coordinator.validate_run.side_effect = validation_error

    with pytest.raises(ValueError) as exc_info:
        service.persist_event(
            run_id=run_id,
            account_id=account_id,
            event=event,
            records_fetched=1,
            records_persisted=0,
        )

    assert exc_info.value is validation_error

    coordinator.validate_run.assert_called_once_with(
        run_id,
        account_id,
    )

    bronze_storage.write_event.assert_not_called()
    dead_letter_queue.write_anomaly.assert_not_called()
    coordinator.register_persisted_event.assert_not_called()