from datetime import datetime, timezone
from unittest.mock import Mock, call
from uuid import uuid4

import pytest
import requests

from payment_pipeline.ingestion.coordinator import PayloadChangedError
from payment_pipeline.ingestion.pipeline import (
    IngestionPipeline,
    IngestionSummary,
)


def make_pipeline():
    coordinator = Mock()
    service = Mock()
    client = Mock()

    run_id = uuid4()
    coordinator.start_ingestion.return_value = run_id
    coordinator.get_extraction_start.return_value = None

    pipeline = IngestionPipeline(
        coordinator=coordinator,
        ingestion_service=service,
        api_client=client,
    )

    return pipeline, coordinator, service, client, run_id


def test_run_counts_inserted_and_duplicate_events():
    pipeline, coordinator, service, client, run_id = make_pipeline()

    updated_since = datetime(2025, 1, 9, 12, 0, tzinfo=timezone.utc)
    coordinator.get_extraction_start.return_value = updated_since

    events = [Mock(), Mock(), Mock()]
    client.iter_events.return_value = iter(events)
    service.persist_event.side_effect = ["inserted", "duplicate", "inserted"]

    summary = pipeline.run("merchant_A")

    assert summary == IngestionSummary(
        run_id=run_id,
        records_fetched=3,
        records_persisted=2,
        records_duplicate=1,
    )

    client.iter_events.assert_called_once_with(updated_since=updated_since)

    assert service.persist_event.call_args_list == [
        call(run_id=run_id, account_id="merchant_A", event=events[0],
             records_fetched=1, records_persisted=0),
        call(run_id=run_id, account_id="merchant_A", event=events[1],
             records_fetched=2, records_persisted=1),
        call(run_id=run_id, account_id="merchant_A", event=events[2],
             records_fetched=3, records_persisted=1),
    ]

    coordinator.complete_ingestion.assert_called_once_with(
        run_id=run_id,
        records_fetched=3,
        records_persisted=2,
    )
    coordinator.fail_ingestion.assert_not_called()


def test_initial_load_requests_full_history():
    pipeline, coordinator, service, client, run_id = make_pipeline()

    client.iter_events.return_value = iter([])

    summary = pipeline.run("merchant_A")

    client.iter_events.assert_called_once_with(updated_since=None)
    assert summary.records_fetched == 0
    coordinator.complete_ingestion.assert_called_once_with(
        run_id=run_id,
        records_fetched=0,
        records_persisted=0,
    )


def test_payload_changed_is_reraised_without_failing_run_again():
    pipeline, coordinator, service, client, run_id = make_pipeline()

    client.iter_events.return_value = iter([Mock()])
    service.persist_event.side_effect = PayloadChangedError(
        account_id="merchant_A",
        event_id="evt_1",
        existing_hash="old",
        incoming_hash="new",
    )

    with pytest.raises(PayloadChangedError):
        pipeline.run("merchant_A")

    # The service already failed the run; doing it again would raise.
    coordinator.fail_ingestion.assert_not_called()
    coordinator.complete_ingestion.assert_not_called()


def test_api_failure_mid_stream_marks_run_failed_with_counts():
    pipeline, coordinator, service, client, run_id = make_pipeline()

    def failing_stream():
        yield Mock()
        raise requests.ConnectionError("provider unreachable")

    client.iter_events.return_value = failing_stream()
    service.persist_event.return_value = "inserted"

    with pytest.raises(requests.ConnectionError):
        pipeline.run("merchant_A")

    coordinator.fail_ingestion.assert_called_once_with(
        run_id=run_id,
        records_fetched=1,
        records_persisted=1,
        error_message="provider unreachable",
    )
    coordinator.complete_ingestion.assert_not_called()


def test_failure_before_streaming_marks_run_failed():
    pipeline, coordinator, service, client, run_id = make_pipeline()

    coordinator.get_extraction_start.side_effect = RuntimeError("db down")

    with pytest.raises(RuntimeError, match="db down"):
        pipeline.run("merchant_A")

    client.iter_events.assert_not_called()
    coordinator.fail_ingestion.assert_called_once_with(
        run_id=run_id,
        records_fetched=0,
        records_persisted=0,
        error_message="db down",
    )


def test_original_error_survives_when_marking_failed_also_fails():
    pipeline, coordinator, service, client, run_id = make_pipeline()

    client.iter_events.return_value = iter([Mock()])
    service.persist_event.side_effect = RuntimeError("disk full")
    coordinator.fail_ingestion.side_effect = ValueError("not RUNNING")

    with pytest.raises(RuntimeError, match="disk full") as exc_info:
        pipeline.run("merchant_A")

    assert any(
        "marking run" in note for note in exc_info.value.__notes__
    )