
import json
import hashlib

from payment_pipeline.ingestion.api_models import PaymentEvent
from payment_pipeline.storage.bronze import (
    BronzeStorage,
    BronzePayloadConflictError,
)


def make_event(status="AUTHORIZED"):
    return PaymentEvent.model_validate({
        "event_id": "EVT001",
        "transaction_id": "TXN100",
        "status": status,
        "amount": "500.00",
        "currency": "USD",
        "created_at": "2026-11-24T10:00:00Z",
        "updated_at": "2026-11-24T10:05:00Z",
    })


def test_write_new_event(tmp_path):
    storage = BronzeStorage(root=tmp_path)

    event = make_event()

    result = storage.write_event(
        account_id="merchant_A",
        event=event,
    )

    expected_path = storage._get_event_path(
        "merchant_A",
        "EVT001",
    )

    assert result.created is True
    assert expected_path.exists()
    assert result.uri == expected_path.resolve().as_uri()

    stored_payload = expected_path.read_bytes()

    assert json.loads(stored_payload) == event.model_dump(mode="json")

    expected_hash = hashlib.sha256(stored_payload).hexdigest()

    assert result.payload_hash == expected_hash
    assert len(result.payload_hash) == 64


def test_write_duplicate_event_reuses_existing_file(tmp_path):
    storage = BronzeStorage(root=tmp_path)

    event = make_event()

    first_result = storage.write_event(
        account_id="merchant_A",
        event=event,
    )

    second_result = storage.write_event(
        account_id="merchant_A",
        event=event,
    )

    expected_path = storage._get_event_path(
        "merchant_A",
        "EVT001",
    )

    assert first_result.created is True
    assert second_result.created is False

    assert first_result.uri == second_result.uri
    assert first_result.payload_hash == second_result.payload_hash

    assert expected_path.exists()


def test_write_changed_payload_raises_conflict(tmp_path):
    storage = BronzeStorage(root=tmp_path)

    original_event = make_event(status="AUTHORIZED")
    changed_event = make_event(status="CAPTURED")

    first_result = storage.write_event(
        account_id="merchant_A",
        event=original_event,
    )

    try:
        storage.write_event(
            account_id="merchant_A",
            event=changed_event,
        )

        assert False, "Expected BronzePayloadConflictError"

    except BronzePayloadConflictError as exc:
        assert exc.account_id == "merchant_A"
        assert exc.event_id == "EVT001"

        assert exc.existing_hash == first_result.payload_hash
        assert exc.incoming_hash != exc.existing_hash

    expected_path = storage._get_event_path(
        "merchant_A",
        "EVT001",
    )

    stored_event = json.loads(expected_path.read_bytes())

    assert stored_event["status"] == "AUTHORIZED"


def test_different_merchants_have_independent_event_files(tmp_path):
    storage = BronzeStorage(root=tmp_path)

    event = make_event()

    merchant_a_result = storage.write_event(
        account_id="merchant_A",
        event=event,
    )

    merchant_b_result = storage.write_event(
        account_id="merchant_B",
        event=event,
    )

    assert merchant_a_result.created is True
    assert merchant_b_result.created is True

    assert merchant_a_result.uri != merchant_b_result.uri

    assert merchant_a_result.payload_hash == merchant_b_result.payload_hash

    path_a = storage._get_event_path("merchant_A", "EVT001")
    path_b = storage._get_event_path("merchant_B", "EVT001")

    assert path_a.exists()
    assert path_b.exists()
