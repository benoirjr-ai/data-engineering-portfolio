
from decimal import Decimal

from payment_pipeline.ingestion.api_models import PaymentEvent
from payment_pipeline.storage.bronze import BronzeStorage


def test_serialize_event_produces_deterministic_json():
    storage = BronzeStorage(root=None)

    event_a = PaymentEvent.model_validate({
        "event_id": "EVT001",
        "transaction_id": "TXN100",
        "status": "AUTHORIZED",
        "amount": Decimal("500.00"),
        "currency": "USD",
        "created_at": "2026-11-24T10:00:00Z",
        "updated_at": "2026-11-24T10:05:00Z",
    })

    event_b = PaymentEvent.model_validate({
        "updated_at": "2026-11-24T10:05:00Z",
        "currency": "USD",
        "amount": Decimal("500.00"),
        "status": "AUTHORIZED",
        "transaction_id": "TXN100",
        "created_at": "2026-11-24T10:00:00Z",
        "event_id": "EVT001",
    })

    payload_a = storage._serialize_event(event_a)
    payload_b = storage._serialize_event(event_b)

    assert payload_a == payload_b


def test_calculate_payload_hash_is_deterministic():
    storage = BronzeStorage(root=None)

    payload = b'{"event_id":"EVT001","amount":"500.00"}'

    hash_a = storage._calculate_payload_hash(payload)
    hash_b = storage._calculate_payload_hash(payload)

    assert hash_a == hash_b
    assert len(hash_a) == 64


def test_serialize_event_preserves_unknown_api_fields():
    storage = BronzeStorage(root=None)

    event = PaymentEvent.model_validate({
        "event_id": "EVT001",
        "transaction_id": "TXN100",
        "status": "AUTHORIZED",
        "amount": "500.00",
        "currency": "USD",
        "created_at": "2026-11-24T10:00:00Z",
        "updated_at": "2026-11-24T10:05:00Z",
        "customer_reference": "CUS001",
    })

    payload = storage._serialize_event(event)

    assert b'"customer_reference":"CUS001"' in payload
