
from uuid import uuid4
from unittest.mock import Mock
from datetime import datetime, timezone

import pytest

from payment_pipeline.ingestion.coordinator import (
    IngestionCoordinator,
    PayloadChangedError,
)


def test_start_ingestion_marks_run_failed_when_checkpoint_fails():
    run_repository = Mock()
    checkpoint_repository = Mock()
    event_repository = Mock()

    run_id = uuid4()
    run_repository.create_run.return_value = run_id

    checkpoint_repository.ensure_checkpoint.side_effect = (
        RuntimeError("Database unavailable")
    )

    coordinator = IngestionCoordinator(
        run_repository=run_repository,
        checkpoint_repository=checkpoint_repository,
        event_repository=event_repository,
    )

    with pytest.raises(RuntimeError, match="Database unavailable"):
        coordinator.start_ingestion("merchant_A")

    run_repository.create_run.assert_called_once_with("merchant_A")
    checkpoint_repository.ensure_checkpoint.assert_called_once_with(
        "merchant_A"
    )

    run_repository.mark_failed.assert_called_once()

    call_kwargs = run_repository.mark_failed.call_args.kwargs

    assert call_kwargs["run_id"] == run_id
    assert call_kwargs["records_fetched"] == 0
    assert call_kwargs["records_persisted"] == 0
    assert "Checkpoint initialization failed" in call_kwargs["error_message"]


def test_start_ingestion_preserves_original_error_when_recovery_fails():
    run_repository = Mock()
    checkpoint_repository = Mock()
    event_repository = Mock()

    run_id = uuid4()
    run_repository.create_run.return_value = run_id

    checkpoint_repository.ensure_checkpoint.side_effect = (
        RuntimeError("Checkpoint database failure")
    )

    run_repository.mark_failed.side_effect = (
        RuntimeError("Recovery database failure")
    )

    coordinator = IngestionCoordinator(
        run_repository=run_repository,
        checkpoint_repository=checkpoint_repository,
        event_repository=event_repository,
    )

    with pytest.raises(
        RuntimeError,
        match="Checkpoint database failure"
    ) as exc_info:
        coordinator.start_ingestion("merchant_A")

    run_repository.mark_failed.assert_called_once()

    assert any(
        "Recovery database failure" in note
        for note in exc_info.value.__notes__
    )


def test_register_persisted_event_advances_checkpoint():
    run_repository = Mock()
    checkpoint_repository = Mock()
    event_repository = Mock()

    run_id = uuid4()

    run_repository.get_run.return_value = {
        "account_id": "merchant_A",
        "status": "RUNNING",
    }

    event_repository.register_event.return_value = "inserted"

    coordinator = IngestionCoordinator(
        run_repository=run_repository,
        checkpoint_repository=checkpoint_repository,
        event_repository=event_repository,
    )

    timestamp = datetime(
        2026, 11, 24, 10, 0,
        tzinfo=timezone.utc
    )

    result = coordinator.register_persisted_event(
        run_id=run_id,
        account_id="merchant_A",
        event_id="EVT001",
        transaction_id="TXN100",
        source_updated_at=timestamp,
        payload_hash="a" * 64,
        records_fetched=1,
        records_persisted=1,
        bronze_uri="s3://bronze/EVT001.json",
    )

    assert result == "inserted"

    run_repository.get_run.assert_called_once_with(run_id)

    checkpoint_repository.update_checkpoint.assert_called_once_with(
        account_id="merchant_A",
        last_updated_at=timestamp,
        last_event_id="EVT001",
    )


def test_register_duplicate_event_advances_checkpoint():
    run_repository = Mock()
    checkpoint_repository = Mock()
    event_repository = Mock()

    run_id = uuid4()

    run_repository.get_run.return_value = {
        "account_id": "merchant_A",
        "status": "RUNNING",
    }

    event_repository.register_event.return_value = "duplicate"

    coordinator = IngestionCoordinator(
        run_repository=run_repository,
        checkpoint_repository=checkpoint_repository,
        event_repository=event_repository,
    )

    timestamp = datetime(
        2026, 11, 24, 10, 0,
        tzinfo=timezone.utc
    )

    result = coordinator.register_persisted_event(
        run_id=run_id,
        account_id="merchant_A",
        event_id="EVT001",
        transaction_id="TXN100",
        source_updated_at=timestamp,
        payload_hash="a" * 64,
        records_fetched=1,
        records_persisted=1,
        bronze_uri="s3://bronze/EVT001.json",
    )

    assert result == "duplicate"

    run_repository.get_run.assert_called_once_with(run_id)

    checkpoint_repository.update_checkpoint.assert_called_once_with(
        account_id="merchant_A",
        last_updated_at=timestamp,
        last_event_id="EVT001",
    )


def test_register_changed_payload_does_not_advance_checkpoint():
    run_repository = Mock()
    checkpoint_repository = Mock()
    event_repository = Mock()

    run_id = uuid4()

    run_repository.get_run.return_value = {
        "account_id": "merchant_A",
        "status": "RUNNING",
    }

    event_repository.register_event.return_value = "payload_changed"

    coordinator = IngestionCoordinator(
        run_repository=run_repository,
        checkpoint_repository=checkpoint_repository,
        event_repository=event_repository,
    )

    timestamp = datetime(
        2026, 11, 24, 10, 0,
        tzinfo=timezone.utc
    )

    with pytest.raises(PayloadChangedError):
        coordinator.register_persisted_event(
            run_id=run_id,
            account_id="merchant_A",
            event_id="EVT001",
            transaction_id="TXN100",
            source_updated_at=timestamp,
            payload_hash="b" * 64,
            records_fetched=100,
            records_persisted=100,
            bronze_uri="s3://bronze/EVT001.json",
        )

    run_repository.mark_failed.assert_called_once()

    call_kwargs = run_repository.mark_failed.call_args.kwargs

    assert call_kwargs["run_id"] == run_id
    assert call_kwargs["records_fetched"] == 100
    assert call_kwargs["records_persisted"] == 100
    assert "Payload changed" in call_kwargs["error_message"]

    checkpoint_repository.update_checkpoint.assert_not_called()


def test_fail_ingestion_delegates_to_run_repository():
    run_repository = Mock()
    checkpoint_repository = Mock()
    event_repository = Mock()

    run_id = uuid4()

    coordinator = IngestionCoordinator(
        run_repository=run_repository,
        checkpoint_repository=checkpoint_repository,
        event_repository=event_repository,
    )

    coordinator.fail_ingestion(
        run_id=run_id,
        records_fetched=1000,
        records_persisted=700,
        error_message="Bronze storage failure",
    )

    run_repository.mark_failed.assert_called_once_with(
        run_id=run_id,
        records_fetched=1000,
        records_persisted=700,
        error_message="Bronze storage failure",
    )


def test_register_event_rejects_wrong_account():
    run_repository = Mock()
    checkpoint_repository = Mock()
    event_repository = Mock()

    run_id = uuid4()

    run_repository.get_run.return_value = {
        "account_id": "merchant_A",
        "status": "RUNNING",
    }

    coordinator = IngestionCoordinator(
        run_repository=run_repository,
        checkpoint_repository=checkpoint_repository,
        event_repository=event_repository,
    )

    with pytest.raises(ValueError, match="does not belong"):
        coordinator.register_persisted_event(
            run_id=run_id,
            account_id="merchant_B",
            event_id="EVT001",
            transaction_id="TXN100",
            source_updated_at=datetime.now(timezone.utc),
            payload_hash="a" * 64,
            bronze_uri="s3://bronze/EVT001.json",
            records_fetched=1,
            records_persisted=1,
        )

    run_repository.get_run.assert_called_once_with(run_id)
    event_repository.register_event.assert_not_called()
    checkpoint_repository.update_checkpoint.assert_not_called()


def test_register_event_rejects_nonexistent_run():
    run_repository = Mock()
    checkpoint_repository = Mock()
    event_repository = Mock()

    run_repository.get_run.return_value = None

    coordinator = IngestionCoordinator(
        run_repository,
        checkpoint_repository,
        event_repository,
    )

    with pytest.raises(ValueError, match="does not exist"):
        coordinator.register_persisted_event(
            run_id=uuid4(),
            account_id="merchant_A",
            event_id="EVT001",
            transaction_id="TXN100",
            source_updated_at=datetime.now(timezone.utc),
            payload_hash="a" * 64,
            bronze_uri="s3://bronze/EVT001.json",
            records_fetched=1,
            records_persisted=1,
        )

    event_repository.register_event.assert_not_called()


@pytest.mark.parametrize("status", ["SUCCEEDED", "FAILED"])
def test_register_event_rejects_completed_run(status):
    run_repository = Mock()
    checkpoint_repository = Mock()
    event_repository = Mock()

    run_id = uuid4()

    run_repository.get_run.return_value = {
        "account_id": "merchant_A",
        "status": status,
    }

    coordinator = IngestionCoordinator(
        run_repository,
        checkpoint_repository,
        event_repository,
    )

    with pytest.raises(ValueError, match="Cannot process events"):
        coordinator.register_persisted_event(
            run_id=run_id,
            account_id="merchant_A",
            event_id="EVT001",
            transaction_id="TXN100",
            source_updated_at=datetime.now(timezone.utc),
            payload_hash="a" * 64,
            bronze_uri="s3://bronze/EVT001.json",
            records_fetched=1,
            records_persisted=1,
        )

    event_repository.register_event.assert_not_called()
    checkpoint_repository.update_checkpoint.assert_not_called()


def test_get_checkpoint_delegates_to_repository():
    run_repository = Mock()
    checkpoint_repository = Mock()
    event_repository = Mock()

    expected_checkpoint = {
        "last_updated_at": datetime(2026, 11, 24, 10, 0, tzinfo=timezone.utc),
        "last_event_id": "EVT001",
    }
    checkpoint_repository.get_checkpoint.return_value = expected_checkpoint

    coordinator = IngestionCoordinator(
        run_repository=run_repository,
        checkpoint_repository=checkpoint_repository,
        event_repository=event_repository,
    )

    result = coordinator.get_checkpoint("merchant_A")

    checkpoint_repository.get_checkpoint.assert_called_once_with("merchant_A")
    assert result == expected_checkpoint


def test_get_extraction_start_uses_checkpoint_with_overlap():
    checkpoint_repository = Mock()
    checkpoint_repository.get_checkpoint.return_value = {
        "account_id": "merchant_A",
        "last_updated_at": datetime(2025, 1, 10, 12, 0, tzinfo=timezone.utc),
        "last_event_id": "evt_9",
        "updated_at": datetime(2025, 1, 10, 12, 5, tzinfo=timezone.utc),
    }

    coordinator = IngestionCoordinator(
        run_repository=Mock(),
        checkpoint_repository=checkpoint_repository,
        event_repository=Mock(),
    )

    result = coordinator.get_extraction_start("merchant_A")

    assert result == datetime(2025, 1, 9, 12, 0, tzinfo=timezone.utc)
    checkpoint_repository.get_checkpoint.assert_called_once_with("merchant_A")


def test_get_extraction_start_is_none_for_initial_load():
    checkpoint_repository = Mock()
    checkpoint_repository.get_checkpoint.return_value = None

    coordinator = IngestionCoordinator(
        run_repository=Mock(),
        checkpoint_repository=checkpoint_repository,
        event_repository=Mock(),
    )

    assert coordinator.get_extraction_start("merchant_A") is None