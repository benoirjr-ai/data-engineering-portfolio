import json

from confluent_kafka import Consumer, KafkaException, Producer

from producer.duplicate_checker import forget_claim, is_duplicate
from producer.logging_config import configure_logging, get_logger
from producer.validator import validate_claim


# ==========================================
# Logging
# ==========================================

logger = get_logger(__name__)


# ==========================================
# Kafka configuration
# ==========================================

KAFKA_BOOTSTRAP_SERVERS = "localhost:9092"

CLAIMS_TOPIC = "insurance.claims"
DLQ_TOPIC = "insurance.claims.dlq"
VALIDATED_TOPIC = "insurance.claims.validated"

CONSUMER_GROUP = "insurance-claims-consumer"


# ==========================================
# Kafka clients
# ==========================================

consumer = Consumer({
    "bootstrap.servers": KAFKA_BOOTSTRAP_SERVERS,
    "group.id": CONSUMER_GROUP,
    "auto.offset.reset": "earliest",
    "enable.auto.commit": False,
})

dlq_producer = Producer({
    "bootstrap.servers": KAFKA_BOOTSTRAP_SERVERS,
})

validated_producer = Producer({
    "bootstrap.servers": KAFKA_BOOTSTRAP_SERVERS,
})


# ==========================================
# Delivery callbacks
# ==========================================

def delivery_report(error, message):
    """Log the result of a DLQ message delivery."""

    if error is not None:
        logger.error(
            "DLQ delivery failed | error=%s",
            error,
        )
        return

    logger.info(
        "DLQ message delivered | topic=%s | partition=%s | offset=%s",
        message.topic(),
        message.partition(),
        message.offset(),
    )


def validated_delivery_report(error, message):
    """Log the result of a validated claim delivery."""

    if error is not None:
        logger.error(
            "Validated claim delivery failed | error=%s",
            error,
        )
        return

    logger.info(
        "Validated claim delivered | topic=%s | "
        "partition=%s | offset=%s",
        message.topic(),
        message.partition(),
        message.offset(),
    )


class DeadLetterDeliveryError(Exception):
    """A rejected record could not be delivered to the DLQ topic."""


class ClaimDeliveryError(Exception):
    """A claim could not be delivered; its offset was not committed."""


# ==========================================
# DLQ handling
# ==========================================

def send_to_dlq(key, payload):
    """
    Send a rejected record to the dead-letter topic.

    The producer is flushed so the consumer can confirm that
    the rejected message reached Kafka before continuing.
    """
    delivery_errors = []

    def on_delivery(error, message):
        delivery_report(error, message)

        if error is not None:
            delivery_errors.append(error)


    dlq_producer.produce(
        topic=DLQ_TOPIC,
        key=key,
        value=json.dumps(payload),
        callback=on_delivery,
    )

    remaining = dlq_producer.flush(timeout=10)

    if remaining > 0 or delivery_errors:
        raise DeadLetterDeliveryError(
            f"pending={remaining} errors={delivery_errors}"
        )


# ==========================================
# Claim processing
# ==========================================
def process_message(message):
    """
    Process one Kafka message.

    A claim whose rejection could not be written to the DLQ counts as
    an "error", the same as a claim that could not be published.
    """

    try:
        return _process_message(message)

    except DeadLetterDeliveryError as error:
        logger.error("DLQ delivery failed | %s", error)

        return "error"
    

def _process_message(message):
    """
    Process one Kafka message.

    Returns:
        "validated" when the claim is accepted.
        "dlq" when the claim is rejected.
        "error" when a Kafka-level processing error occurs.
    """

    raw_bytes = message.value()

    # ==========================================
    # Decoding
    # ==========================================

    try:
        if raw_bytes is None:
            raise ValueError("message has no value")

        raw_message = raw_bytes.decode("utf-8")

    except ValueError as error:
        # UnicodeDecodeError is a kind of ValueError.
        logger.error(
            "Undecodable message received | key=%s | error=%s",
            message.key(),
            error,
        )

        send_to_dlq(
            key=message.key(),
            payload={
                "error_type": "Undecodable_message",
                "raw_message": repr(raw_bytes),
                "error": str(error),
            },
        )

        return "dlq"

    # ==========================================
    # JSON parsing
    # ==========================================

    try:
        claim = json.loads(raw_message)

    except json.JSONDecodeError as error:
        logger.error(
            "Malformed JSON received | key=%s | error=%s",
            message.key(),
            error,
        )

        malformed_record = {
            "error_type": "malformed_json",
            "raw_message": raw_message,
            "error": str(error),
        }

        send_to_dlq(
            key=message.key(),
            payload=malformed_record,
        )

        return "dlq"

    # A claim must be a JSON object, not a list, a number or text.
    if not isinstance(claim, dict):
        logger.error(
            "Message is not a JSON object | key=%s",
            message.key(),
        )

        send_to_dlq(
            key=message.key(),
            payload={
                "error_type": "not_a_json_object",
                "raw_message": raw_message,
            },
        )

        return "dlq"

    # ==========================================
    # Claim validation
    # ==========================================

    errors = validate_claim(claim)

    if errors:
        logger.warning(
            "Claim validation failed | claim_id=%s | errors=%s",
            claim.get("claim_id"),
            errors,
        )

        claim["validation_errors"] = errors

        send_to_dlq(
            key=claim.get("claim_id") or "UNKNOWN",
            payload=claim,
        )

        return "dlq"

    logger.info(
        "Claim validation passed | claim_id=%s",
        claim["claim_id"],
    )

    # ==========================================
    # Duplicate detection
    # ==========================================

    if is_duplicate(claim["claim_id"]):
        logger.warning(
            "Duplicate claim detected | claim_id=%s",
            claim["claim_id"],
        )

        claim["validation_errors"] = [
            "Duplicate claim_id"
        ]

        send_to_dlq(
            key=claim["claim_id"],
            payload=claim,
        )

        return "dlq"

    logger.info(
        "Claim accepted | claim_id=%s",
        claim["claim_id"],
    )

    delivery_errors = []

    def on_delivery(error, message):
        validated_delivery_report(error, message)

        if error is not None:
            delivery_errors.append(error)

    validated_producer.produce(
        topic=VALIDATED_TOPIC,
        key=claim["claim_id"],
        value=json.dumps(claim),
        callback=on_delivery,
    )

    remaining = validated_producer.flush(timeout=10)

    if remaining > 0 or delivery_errors:
        logger.error(
            "Validated claim was not delivered | claim_id=%s | "
            "pending=%s | errors=%s",
            claim["claim_id"],
            remaining,
            delivery_errors,
        )

        # The claim was marked as seen before delivery. Forget it again,
        # otherwise a retry would be rejected as a duplicate and the
        # claim would be lost.
        forget_claim(claim["claim_id"])

        return "error"

    return "validated"



def handle_message(kafka_consumer, message):
    """Process one polled message and commit its offset once it is handled.

    The offset is committed only after the claim reached the validated
    topic or the DLQ. If delivery failed, ClaimDeliveryError is raised and
    the offset is NOT committed, so the message is read again after a restart.
    """

    if message.error():
        logger.error(
            "kafka consumer error | error=%s",
            message.error(),
        )
        return

    result = process_message(message)

    if result == "error":
        raise ClaimDeliveryError(
            "Claim could not be delivered, offset not committed."
        )

    kafka_consumer.commit(message=message, asynchronous=False)



# ==========================================
# Consumer loop
# ==========================================

def consume_claims():
    """Continuously consume and process insurance claims."""

    consumer.subscribe([CLAIMS_TOPIC])

    logger.info(
        "Consumer started | topic=%s | group=%s",
        CLAIMS_TOPIC,
        CONSUMER_GROUP,
    )

    while True:
        message = consumer.poll(1.0)

        if message is None:
            continue

        handle_message(consumer, message)


# ==========================================
# Application entry point
# ==========================================

def main():
    """Start the insurance claims consumer."""

    configure_logging()

    try:
        consume_claims()

    except KeyboardInterrupt:
        logger.info("Consumer stopped by user.")

    except ClaimDeliveryError:
        logger.exception(
            "Stopping: a claim could not be delivered. Its offset was not "
            "committed, so it will be processed again after a restart."
        )

    except KafkaException:
        logger.exception("Kafka error stopped the consumer.")

    except Exception:
        logger.exception(
            "Unexpected error stopped the consumer."
        )

    finally:
        consumer.close()
        logger.info("Consumer closed.")


if __name__ == "__main__":
    main()