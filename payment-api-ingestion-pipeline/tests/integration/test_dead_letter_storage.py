
import json
from uuid import uuid4

from payment_pipeline.ingestion.api_models import PaymentEvent
from payment_pipeline.storage.dead_letter import DeadLetterQueue


def make_event(status="CAPTURED"):
    return PaymentEvent.model_validate({
        "event_id": "EVT001",
        "transaction_id": "TXN100",
        "status": status,
        "amount": "500.00",
        "currency": "USD",
        "created_at": "2026-11-24T10:00:00Z",
        "updated_at": "2026-11-24T10:05:00Z",
    })


def get_only_json_file(tmp_path):
    files = list(tmp_path.rglob("*.json"))

    assert len(files) == 1

    return files[0]


def test_write_new_anomaly(tmp_path):
    dlq = DeadLetterQueue(root=tmp_path)

    run_id = uuid4()

    result = dlq.write_anomaly(
        run_id=run_id,
        account_id="merchant_A",
        event=make_event(),
        existing_payload_hash="a" * 64,
        incoming_payload_hash="b" * 64,
    )

    file_path = get_only_json_file(tmp_path)

    assert result.created is True
    assert file_path.exists()
    assert result.uri.startswith("file://")

    record = json.loads(
        file_path.read_text(encoding="utf-8")
    )

    assert record["account_id"] == "merchant_A"
    assert record["event_id"] == "EVT001"
    assert record["run_id"] == str(run_id)
    assert record["reason"] == "PAYLOAD_CHANGED"
    assert record["existing_payload_hash"] == "a" * 64
    assert record["incoming_payload_hash"] == "b" * 64
    assert record["payload"]["status"] == "CAPTURED"
    assert record["detected_at"] is not None


def test_duplicate_anomaly_reuses_existing_record(tmp_path):
    dlq = DeadLetterQueue(root=tmp_path)

    first_run_id = uuid4()
    second_run_id = uuid4()

    first_result = dlq.write_anomaly(
        run_id=first_run_id,
        account_id="merchant_A",
        event=make_event(),
        existing_payload_hash="a" * 64,
        incoming_payload_hash="b" * 64,
    )

    second_result = dlq.write_anomaly(
        run_id=second_run_id,
        account_id="merchant_A",
        event=make_event(),
        existing_payload_hash="a" * 64,
        incoming_payload_hash="b" * 64,
    )

    assert first_result.created is True
    assert second_result.created is False

    assert first_result.uri == second_result.uri

    file_path = get_only_json_file(tmp_path)

    record = json.loads(
        file_path.read_text(encoding="utf-8")
    )

    # The original anomaly record must be preserved.
    assert record["run_id"] == str(first_run_id)

    assert len(list(tmp_path.rglob("*.json"))) == 1


def test_different_payload_hashes_create_separate_anomalies(tmp_path):
    dlq = DeadLetterQueue(root=tmp_path)

    first_result = dlq.write_anomaly(
        run_id=uuid4(),
        account_id="merchant_A",
        event=make_event(status="CAPTURED"),
        existing_payload_hash="a" * 64,
        incoming_payload_hash="b" * 64,
    )

    second_result = dlq.write_anomaly(
        run_id=uuid4(),
        account_id="merchant_A",
        event=make_event(status="REFUNDED"),
        existing_payload_hash="a" * 64,
        incoming_payload_hash="c" * 64,
    )

    assert first_result.created is True
    assert second_result.created is True

    assert first_result.uri != second_result.uri

    files = list(tmp_path.rglob("*.json"))

    assert len(files) == 2


def test_different_merchants_have_independent_dlq_records(tmp_path):
    dlq = DeadLetterQueue(root=tmp_path)

    event = make_event()

    merchant_a_result = dlq.write_anomaly(
        run_id=uuid4(),
        account_id="merchant_A",
        event=event,
        existing_payload_hash="a" * 64,
        incoming_payload_hash="b" * 64,
    )

    merchant_b_result = dlq.write_anomaly(
        run_id=uuid4(),
        account_id="merchant_B",
        event=event,
        existing_payload_hash="a" * 64,
        incoming_payload_hash="b" * 64,
    )

    assert merchant_a_result.created is True
    assert merchant_b_result.created is True

    assert merchant_a_result.uri != merchant_b_result.uri

    files = list(tmp_path.rglob("*.json"))

    assert len(files) == 2
