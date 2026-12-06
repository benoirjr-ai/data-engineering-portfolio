
import uuid

from datetime import datetime, timezone

import pytest

from payment_pipeline.config.base import Environment
from payment_pipeline.config.postgres import PostgresSettings
from payment_pipeline.control.postgres import PostgresConnectionPool
from payment_pipeline.ingestion.ingested_events import IngestedEventRepository


@pytest.fixture
def pool():
    settings = PostgresSettings(
        environment=Environment.DEVELOPMENT
    )

    connection_pool = PostgresConnectionPool(settings)
    connection_pool.open()

    try:
        yield connection_pool
    finally:
        connection_pool.close()


def test_register_new_event(pool):
    repository = IngestedEventRepository(pool)

    account_id = f"merchant_{uuid.uuid4()}"
    event_id = "EVT001"

    result = repository.register_event(
        account_id=account_id,
        event_id=event_id,
        transaction_id="TXN100",
        source_updated_at=datetime(
            2026, 11, 23, 10, 0, tzinfo=timezone.utc
        ),
        payload_hash="a" * 64,
        bronze_uri=f"s3://payment-bronze/{account_id}/{event_id}.json",
    )

    assert result == "inserted"

    with pool.get_connection() as conn:
        conn.execute(
            """
            DELETE FROM control.ingested_events
            WHERE account_id = %s AND event_id = %s
            """,
            (account_id, event_id),
        )



def test_register_duplicate_event(pool):
    repository = IngestedEventRepository(pool)

    account_id = f"merchant_{uuid.uuid4()}"
    event_id = "EVT001"
    payload_hash = "a" * 64

    event_data = {
        "account_id": account_id,
        "event_id": event_id,
        "transaction_id": "TXN100",
        "source_updated_at": datetime(
            2026, 11, 23, 10, 0,
            tzinfo=timezone.utc
        ),
        "payload_hash": payload_hash,
        "bronze_uri": f"s3://bronze/{account_id}/{event_id}.json",
    }

    try:
        first_result = repository.register_event(**event_data)
        second_result = repository.register_event(**event_data)

        assert first_result == "inserted"
        assert second_result == "duplicate"

        with pool.get_connection() as conn:
            count = conn.execute(
                """
                SELECT COUNT(*)
                FROM control.ingested_events
                WHERE account_id = %s AND event_id = %s
                """,
                (account_id, event_id),
            ).fetchone()[0]

        assert count == 1

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                """
                DELETE FROM control.ingested_events
                WHERE account_id = %s AND event_id = %s
                """,
                (account_id, event_id),
            )



def test_register_event_with_changed_payload(pool):
    repository = IngestedEventRepository(pool)

    account_id = f"merchant_{uuid.uuid4()}"
    event_id = "EVT001"

    event_data = {
        "account_id": account_id,
        "event_id": event_id,
        "transaction_id": "TXN100",
        "source_updated_at": datetime(
            2026, 11, 23, 10, 0,
            tzinfo=timezone.utc
        ),
        "payload_hash": "a" * 64,
        "bronze_uri": f"s3://bronze/{account_id}/{event_id}.json",
    }

    try:
        first_result = repository.register_event(**event_data)

        changed_data = {
            **event_data,
            "payload_hash": "b" * 64,
        }

        second_result = repository.register_event(**changed_data)

        assert first_result == "inserted"
        assert second_result == "payload_changed"

        with pool.get_connection() as conn:
            result = conn.execute(
                """
                SELECT payload_hash
                FROM control.ingested_events
                WHERE account_id = %s AND event_id = %s
                """,
                (account_id, event_id),
            ).fetchone()

        assert result[0] == "a" * 64

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                """
                DELETE FROM control.ingested_events
                WHERE account_id = %s AND event_id = %s
                """,
                (account_id, event_id),
            )



def test_same_event_id_for_different_accounts(pool):
    repository = IngestedEventRepository(pool)

    merchant_a = f"merchant_A_{uuid.uuid4()}"
    merchant_b = f"merchant_B_{uuid.uuid4()}"

    event_data = {
        "event_id": "EVT001",
        "transaction_id": "TXN100",
        "source_updated_at": datetime(
            2026, 11, 23, 10, 0,
            tzinfo=timezone.utc
        ),
        "payload_hash": "a" * 64,
        "bronze_uri": "s3://bronze/EVT001.json",
    }

    try:
        result_a = repository.register_event(
            account_id=merchant_a, **event_data
        )

        result_b = repository.register_event(
            account_id=merchant_b, **event_data
        )

        assert result_a == "inserted"
        assert result_b == "inserted"

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                """
                DELETE FROM control.ingested_events
                WHERE account_id IN (%s, %s)
                  AND event_id = %s
                """,
                (merchant_a, merchant_b, "EVT001"),
            )


def test_register_event_rejects_naive_timestamp(pool):
    repository = IngestedEventRepository(pool)

    with pytest.raises(
        ValueError,
        match="source_updated_at must be timezone-aware"
    ):
        repository.register_event(
            account_id="merchant_A",
            event_id="EVT999",
            transaction_id="TXN999",
            source_updated_at=datetime(2026, 11, 23, 10, 0),
            payload_hash="a" * 64,
            bronze_uri="s3://bronze/EVT999.json",
        )