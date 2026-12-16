import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from producer import consumer
from producer.consumer import ClaimDeliveryError, handle_message, process_message
from producer.duplicate_checker import reset_seen_claims
from producer.logging_config import configure_logging


VALID_CLAIM = {
    "claim_id": "CLM-TEST-0001",
    "customer_id": "CUS-0001",
    "customer_name": "Jane Doe",
    "claim_type": "AUTO",
    "claim_amount": 5000,
    "country": "France",
    "incident_date": "2026-09-28",
    "created_at": "2026-09-29T07:30:00+00:00",
}


class FakeKafkaMessage:
    """Minimal Kafka message used to test process_message()."""

    def __init__(self, key, value):
        self._key = key
        self._value = value

    def key(self):
        return self._key.encode("utf-8") if self._key else None

    def value(self):
        return self._value.encode("utf-8")

    def error(self):
        return None


class RawMessage:
    """Kafka message with arbitrary bytes (or None) as its value."""

    def __init__(self, value, key=b"raw-key"):
        self._value = value
        self._key = key

    def key(self):
        return self._key


    def value(self):
        return self._value
    

def make_message(claim):
    return FakeKafkaMessage(
        key=claim.get("claim_id", "no-id"),
        value=json.dumps(claim),
    )


def deliver_ok(**kwargs):
    kwargs["callback"](None, Mock())


def deliver_failed(**kwargs):
    kwargs["callback"]("broker unavailable", None)


@pytest.fixture(autouse=True)
def fake_kafka(monkeypatch):
    """Replace the real Kafka producers, so no test touches a broker."""
    configure_logging()
    reset_seen_claims()

    dlq = Mock()
    dlq.flush.return_value = 0

    validated = Mock()
    validated.flush.return_value = 0
    validated.produce.side_effect = deliver_ok

    monkeypatch.setattr(consumer, "dlq_producer", dlq)
    monkeypatch.setattr(consumer, "validated_producer", validated)

    return SimpleNamespace(dlq=dlq, validated=validated)


def test_missing_claim_id_is_sent_to_dlq(fake_kafka):
    claim_without_id = {
        key: value for key, value in VALID_CLAIM.items() if key != "claim_id"
    }

    result = process_message(
        FakeKafkaMessage(key="missing-key", value=json.dumps(claim_without_id))
    )

    assert result == "dlq"
    fake_kafka.dlq.produce.assert_called_once()


def test_valid_claim_is_published_to_validated_topic(fake_kafka):
    result = process_message(make_message(VALID_CLAIM))

    assert result == "validated"
    assert (
        fake_kafka.validated.produce.call_args.kwargs["topic"]
        == "insurance.claims.validated"
    )


def test_duplicate_claim_is_sent_to_dlq(fake_kafka):
    assert process_message(make_message(VALID_CLAIM)) == "validated"
    assert process_message(make_message(VALID_CLAIM)) == "dlq"

    fake_kafka.dlq.produce.assert_called_once()


def test_failed_delivery_returns_error_and_allows_retry(fake_kafka):
    fake_kafka.validated.produce.side_effect = deliver_failed

    assert process_message(make_message(VALID_CLAIM)) == "error"

    # Kafka recovers. The same claim must be accepted, not rejected
    # as a duplicate.
    fake_kafka.validated.produce.side_effect = deliver_ok

    assert process_message(make_message(VALID_CLAIM)) == "validated"


def test_unflushed_message_returns_error_and_allows_retry(fake_kafka):
    fake_kafka.validated.flush.return_value = 1

    assert process_message(make_message(VALID_CLAIM)) == "error"

    fake_kafka.validated.flush.return_value = 0

    assert process_message(make_message(VALID_CLAIM)) == "validated"


def test_invalid_utf8_message_is_sent_to_dlq(fake_kafka):
    assert process_message(RawMessage(b"\xff\xfe\x00")) == "dlq"

    fake_kafka.dlq.produce.assert_called_once()


def test_message_without_value_is_sent_to_dlq(fake_kafka):
    assert process_message(RawMessage(None)) == "dlq"

    fake_kafka.dlq.produce.assert_called_once()


@pytest.mark.parametrize("payload", ["[1, 2, 3]", '"just text"', "42", "null"])
def test_json_that_is_not_an_object_is_sent_to_dlq(fake_kafka, payload):
    message = FakeKafkaMessage(key="some-key", value=payload)

    assert process_message(message) == "dlq"

    fake_kafka.dlq.produce.assert_called_once()


def test_offset_is_committed_after_a_validated_claim(fake_kafka):
    kafka_consumer = Mock()
    message = make_message(VALID_CLAIM)

    handle_message(kafka_consumer, message)

    kafka_consumer.commit.assert_called_once_with(
        message=message,
        asynchronous=False,
    )


def test_offset_is_committed_after_a_dlq_rejection(fake_kafka):
    kafka_consumer = Mock()
    message = FakeKafkaMessage(key="k", value="not json")

    handle_message(kafka_consumer, message)

    fake_kafka.dlq.produce.assert_called_once()
    kafka_consumer.commit.assert_called_once()


def test_offset_is_not_committed_when_delivery_fails(fake_kafka):
    fake_kafka.validated.produce.side_effect = deliver_failed
    kafka_consumer = Mock()

    with pytest.raises(ClaimDeliveryError):
        handle_message(kafka_consumer, make_message(VALID_CLAIM))

        kafka_consumer.commit.assert_not_called()


def test_offset_is_not_committed_when_dlq_delivery_fails(fake_kafka):
    fake_kafka.dlq.produce.side_effect = deliver_failed
    kafka_consumer = Mock()
    message = FakeKafkaMessage(key="k", value="not json")

    with pytest.raises(ClaimDeliveryError):
        handle_message(kafka_consumer, message)

    kafka_consumer.commit.assert_not_called()


def test_kafka_level_error_is_skipped_without_commit(fake_kafka):
    kafka_consumer = Mock()
    message = Mock()
    message.error.return_value = "partition error"

    handle_message(kafka_consumer, message)

    kafka_consumer.commit.assert_not_called()
    fake_kafka.dlq.produce.assert_not_called()