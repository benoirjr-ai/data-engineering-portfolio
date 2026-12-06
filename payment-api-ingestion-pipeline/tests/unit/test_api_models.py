
from decimal import Decimal

import pytest
from pydantic import ValidationError

from payment_pipeline.ingestion.api_models import PaymentEvent


@pytest.fixture
def valid_event():
    return {
        "event_id": "EVT001",
        "transaction_id": "TXN100",
        "status": "AUTHORIZED",
        "amount": Decimal("500.00"),
        "currency": "USD",
        "created_at": "2026-11-24T10:00:00Z",
        "updated_at": "2026-11-24T10:05:00Z",
    }


def test_valid_payment_event(valid_event):
    event = PaymentEvent.model_validate(valid_event)

    assert event.event_id == "EVT001"
    assert event.transaction_id == "TXN100"
    assert event.amount == Decimal("500.00")
    assert event.currency == "USD"


def test_payment_event_rejects_empty_event_id(valid_event):
    valid_event["event_id"] = "   "

    with pytest.raises(ValidationError):
        PaymentEvent.model_validate(valid_event)


def test_payment_event_rejects_negative_amount(valid_event):
    valid_event["amount"] = Decimal("-100.00")

    with pytest.raises(ValidationError):
        PaymentEvent.model_validate(valid_event)


def test_payment_event_rejects_invalid_currency(valid_event):
    valid_event["currency"] = "US"

    with pytest.raises(ValidationError):
        PaymentEvent.model_validate(valid_event)


def test_payment_event_rejects_naive_timestamp(valid_event):
    valid_event["updated_at"] = "2026-11-24T10:05:00"

    with pytest.raises(ValidationError):
        PaymentEvent.model_validate(valid_event)


def test_payment_event_preserves_unknown_fields(valid_event):
    valid_event["customer_reference"] = "CUS001"

    event = PaymentEvent.model_validate(valid_event)

    assert event.customer_reference == "CUS001"

    assert (
        event.model_dump()["customer_reference"]
        == "CUS001"
    )