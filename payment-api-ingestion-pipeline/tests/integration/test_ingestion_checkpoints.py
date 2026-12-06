
import uuid
from datetime import datetime, timezone

import pytest


from payment_pipeline.config.base import Environment
from payment_pipeline.config.postgres import PostgresSettings
from payment_pipeline.control.postgres import PostgresConnectionPool
from payment_pipeline.ingestion.ingestion_checkpoints import (
    IngestionCheckpointRepository,
)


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


def test_ensure_checkpoint_is_idempotent(pool):
    repository = IngestionCheckpointRepository(pool)
    account_id = f"test-{uuid.uuid4()}"

    try:
        repository.ensure_checkpoint(account_id)

        with pool.get_connection() as conn:
            conn.execute(
                """
                UPDATE control.ingestion_checkpoints
                SET
                    last_updated_at = '2026-01-01 10:00:00+00',
                    last_event_id = 'EVT001'
                WHERE account_id = %s
                """,
                (account_id,),
            )

        repository.ensure_checkpoint(account_id)

        with pool.get_connection() as conn:
            result = conn.execute(
                """
                SELECT last_updated_at, last_event_id
                FROM control.ingestion_checkpoints
                WHERE account_id = %s
                """,
                (account_id,),
            ).fetchone()

        assert result[0] is not None
        assert result[1] == "EVT001"

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                """
                DELETE FROM control.ingestion_checkpoints
                WHERE account_id = %s
                """,
                (account_id,),
            )



def test_update_empty_checkpoint(pool):
    repository = IngestionCheckpointRepository(pool)
    account_id = f"test-{uuid.uuid4()}"

    try:
        repository.ensure_checkpoint(account_id)

        event_timestamp = datetime(
            2026, 11, 22, 10, 0, 0,
            tzinfo=timezone.utc
        )

        updated = repository.update_checkpoint(
            account_id=account_id,
            last_updated_at=event_timestamp,
            last_event_id="EVT001",
        )

        assert updated is True

        with pool.get_connection() as conn:
            result = conn.execute(
                """
                SELECT last_updated_at, last_event_id
                FROM control.ingestion_checkpoints
                WHERE account_id = %s
                """,
                (account_id,),
            ).fetchone()

        assert result == (event_timestamp, "EVT001")

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                """
                DELETE FROM control.ingestion_checkpoints
                WHERE account_id = %s
                """,
                (account_id,),
            )



def test_older_checkpoint_cannot_overwrite_newer(pool):
    repository = IngestionCheckpointRepository(pool)
    account_id = f"test-{uuid.uuid4()}"

    try:
        repository.ensure_checkpoint(account_id)

        newer_timestamp = datetime(
            2026, 11, 22, 10, 5, 0,
            tzinfo=timezone.utc
        )

        older_timestamp = datetime(
            2026, 11, 22, 10, 0, 0,
            tzinfo=timezone.utc
        )

        repository.update_checkpoint(
            account_id, newer_timestamp, "EVT150"
        )

        updated = repository.update_checkpoint(
            account_id, older_timestamp, "EVT100"
        )

        assert updated is False

        with pool.get_connection() as conn:
            result = conn.execute(
                """
                SELECT last_updated_at, last_event_id
                FROM control.ingestion_checkpoints
                WHERE account_id = %s
                """,
                (account_id,),
            ).fetchone()

        assert result == (newer_timestamp, "EVT150")

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                """
                DELETE FROM control.ingestion_checkpoints
                WHERE account_id = %s
                """,
                (account_id,),
            )



def test_checkpoint_uses_event_id_as_tiebreaker(pool):
    repository = IngestionCheckpointRepository(pool)
    account_id = f"test-{uuid.uuid4()}"

    timestamp = datetime(
        2026, 11, 22, 10, 0, 0,
        tzinfo=timezone.utc
    )

    try:
        repository.ensure_checkpoint(account_id)

        first_update = repository.update_checkpoint(
            account_id, timestamp, "EVT100"
        )

        second_update = repository.update_checkpoint(
            account_id, timestamp, "EVT200"
        )

        older_update = repository.update_checkpoint(
            account_id, timestamp, "EVT150"
        )

        assert first_update is True
        assert second_update is True
        assert older_update is False

        with pool.get_connection() as conn:
            result = conn.execute(
                """
                SELECT last_updated_at, last_event_id
                FROM control.ingestion_checkpoints
                WHERE account_id = %s
                """,
                (account_id,),
            ).fetchone()

        assert result == (timestamp, "EVT200")

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                """
                DELETE FROM control.ingestion_checkpoints
                WHERE account_id = %s
                """,
                (account_id,),
            )


def test_get_checkpoint(pool):
    repository = IngestionCheckpointRepository(pool)
    account_id = f"test-{uuid.uuid4()}"

    timestamp = datetime(
        2026, 11, 22, 10, 0, 0,
        tzinfo=timezone.utc
    )

    try:
        repository.ensure_checkpoint(account_id)

        repository.update_checkpoint(
            account_id,
            timestamp,
            "EVT100"
        )

        result = repository.get_checkpoint(account_id)

        assert result is not None
        assert result["account_id"] == account_id
        assert result["last_updated_at"] == timestamp
        assert result["last_event_id"] == "EVT100"
        assert result["updated_at"] is not None

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                """
                DELETE FROM control.ingestion_checkpoints
                WHERE account_id = %s
                """,
                (account_id,),
            )


def test_multiple_accounts_have_independent_checkpoints(pool):
    repository = IngestionCheckpointRepository(pool)

    merchant_a = f"merchant_A_{uuid.uuid4()}"
    merchant_b = f"merchant_B_{uuid.uuid4()}"

    timestamp_a = datetime(
        2026, 11, 22, 10, 0, 0,
        tzinfo=timezone.utc
    )

    timestamp_b = datetime(
        2026, 11, 22, 11, 0, 0,
        tzinfo=timezone.utc
    )

    try:
        repository.ensure_checkpoint(merchant_a)
        repository.ensure_checkpoint(merchant_b)

        repository.update_checkpoint(
            merchant_a, timestamp_a, "EVT100"
        )

        repository.update_checkpoint(
            merchant_b, timestamp_b, "EVT200"
        )

        checkpoint_a = repository.get_checkpoint(merchant_a)
        checkpoint_b = repository.get_checkpoint(merchant_b)

        assert checkpoint_a["last_event_id"] == "EVT100"
        assert checkpoint_b["last_event_id"] == "EVT200"

        assert checkpoint_a["last_updated_at"] == timestamp_a
        assert checkpoint_b["last_updated_at"] == timestamp_b

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                """
                DELETE FROM control.ingestion_checkpoints
                WHERE account_id IN (%s, %s)
                """,
                (merchant_a, merchant_b),
            )
