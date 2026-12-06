
import uuid

from datetime import datetime, timezone

import pytest

from payment_pipeline.config.base import Environment
from payment_pipeline.config.postgres import PostgresSettings
from payment_pipeline.control.postgres import PostgresConnectionPool

from payment_pipeline.ingestion.ingestion_checkpoints import (
    IngestionCheckpointRepository,
)
from payment_pipeline.ingestion.ingested_events import (
    IngestedEventRepository,
)
from payment_pipeline.ingestion.ingestion_runs import (
    IngestionRunRepository,
)
from payment_pipeline.ingestion.coordinator import (
    IngestionCoordinator,
    PayloadChangedError,
)


@pytest.fixture
def setup_coordinator():
    settings = PostgresSettings(
        environment=Environment.DEVELOPMENT
    )

    pool = PostgresConnectionPool(settings)
    pool.open()

    coordinator = IngestionCoordinator(
        run_repository=IngestionRunRepository(pool),
        checkpoint_repository=IngestionCheckpointRepository(pool),
        event_repository=IngestedEventRepository(pool),
    )

    try:
        yield coordinator, pool
    finally:
        pool.close()


def test_start_ingestion(setup_coordinator):
    coordinator, pool = setup_coordinator
    account_id = f"merchant_{uuid.uuid4()}"

    run_id = coordinator.start_ingestion(account_id)

    try:
        assert isinstance(run_id, uuid.UUID)

        with pool.get_connection() as conn:
            run = conn.execute(
                """
                SELECT account_id, status
                FROM control.ingestion_runs
                WHERE run_id = %s
                """,
                (run_id,),
            ).fetchone()

            checkpoint = conn.execute(
                """
                SELECT account_id, last_updated_at, last_event_id
                FROM control.ingestion_checkpoints
                WHERE account_id = %s
                """,
                (account_id,),
            ).fetchone()

        assert run == (account_id, "RUNNING")
        assert checkpoint == (account_id, None, None)

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                "DELETE FROM control.ingestion_runs WHERE run_id = %s",
                (run_id,),
            )
            conn.execute(
                """
                DELETE FROM control.ingestion_checkpoints
                WHERE account_id = %s
                """,
                (account_id,),
            )


def test_register_persisted_event_updates_database(setup_coordinator):
    coordinator, pool = setup_coordinator

    account_id = f"merchant_{uuid.uuid4()}"
    event_id = "EVT001"

    timestamp = datetime(
        2026, 11, 24, 10, 0,
        tzinfo=timezone.utc
    )

    run_id = coordinator.start_ingestion(account_id)

    try:
        result = coordinator.register_persisted_event(
            run_id=run_id,
            account_id=account_id,
            event_id=event_id,
            transaction_id="TXN100",
            source_updated_at=timestamp,
            payload_hash="a" * 64,
            bronze_uri=f"s3://bronze/{account_id}/{event_id}.json",
            records_fetched=1,
            records_persisted=1,
        )

        assert result == "inserted"

        with pool.get_connection() as conn:
            event = conn.execute(
                """
                SELECT event_id, payload_hash
                FROM control.ingested_events
                WHERE account_id = %s AND event_id = %s
                """,
                (account_id, event_id),
            ).fetchone()

            checkpoint = conn.execute(
                """
                SELECT last_updated_at, last_event_id
                FROM control.ingestion_checkpoints
                WHERE account_id = %s
                """,
                (account_id,),
            ).fetchone()

        assert event == (event_id, "a" * 64)
        assert checkpoint == (timestamp, event_id)

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                "DELETE FROM control.ingested_events WHERE account_id = %s",
                (account_id,),
            )
            conn.execute(
                "DELETE FROM control.ingestion_runs WHERE run_id = %s",
                (run_id,),
            )
            conn.execute(
                "DELETE FROM control.ingestion_checkpoints WHERE account_id = %s",
                (account_id,),
            )


def test_duplicate_event_recovery(setup_coordinator):
    coordinator, pool = setup_coordinator

    account_id = f"merchant_{uuid.uuid4()}"
    event_id = "EVT001"

    timestamp = datetime(
        2026, 11, 24, 10, 0,
        tzinfo=timezone.utc
    )

    run_id = coordinator.start_ingestion(account_id)

    try:
        # Simulate an event registered during a previous run.
        with pool.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO control.ingested_events (
                    account_id,
                    event_id,
                    transaction_id,
                    source_updated_at,
                    payload_hash,
                    bronze_uri
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    account_id,
                    event_id,
                    "TXN100",
                    timestamp,
                    "a" * 64,
                    f"s3://bronze/{account_id}/{event_id}.json",
                ),
            )

        result = coordinator.register_persisted_event(
            run_id=run_id,
            account_id=account_id,
            event_id=event_id,
            transaction_id="TXN100",
            source_updated_at=timestamp,
            payload_hash="a" * 64,
            bronze_uri=f"s3://bronze/{account_id}/{event_id}.json",
            records_fetched=1,
            records_persisted=1,
        )

        assert result == "duplicate"

        with pool.get_connection() as conn:
            checkpoint = conn.execute(
                """
                SELECT last_updated_at, last_event_id
                FROM control.ingestion_checkpoints
                WHERE account_id = %s
                """,
                (account_id,),
            ).fetchone()

        assert checkpoint == (timestamp, event_id)

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                "DELETE FROM control.ingested_events WHERE account_id = %s",
                (account_id,),
            )
            conn.execute(
                "DELETE FROM control.ingestion_runs WHERE run_id = %s",
                (run_id,),
            )
            conn.execute(
                "DELETE FROM control.ingestion_checkpoints WHERE account_id = %s",
                (account_id,),
            )


def test_changed_payload_does_not_advance_checkpoint(setup_coordinator):
    coordinator, pool = setup_coordinator

    account_id = f"merchant_{uuid.uuid4()}"

    previous_timestamp = datetime(
        2026, 11, 24, 10, 0,
        tzinfo=timezone.utc
    )

    changed_timestamp = datetime(
        2026, 11, 24, 10, 5,
        tzinfo=timezone.utc
    )

    run_id = coordinator.start_ingestion(account_id)

    try:
        with pool.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO control.ingested_events (
                    account_id,
                    event_id,
                    transaction_id,
                    source_updated_at,
                    payload_hash,
                    bronze_uri
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    account_id,
                    "EVT001",
                    "TXN100",
                    changed_timestamp,
                    "a" * 64,
                    f"s3://bronze/{account_id}/EVT001.json",
                ),
            )

        coordinator._checkpoint_repository.update_checkpoint(
            account_id,
            previous_timestamp,
            "EVT000",
        )

        with pytest.raises(PayloadChangedError):
            coordinator.register_persisted_event(
                run_id=run_id,
                account_id=account_id,
                event_id="EVT001",
                transaction_id="TXN100",
                source_updated_at=changed_timestamp,
                payload_hash="b" * 64,
                bronze_uri=f"s3://bronze/{account_id}/EVT001.json",
                records_fetched=1,
                records_persisted=1,
            )

        # Verify that the run was marked FAILED.
        run = coordinator._run_repository.get_run(run_id)

        assert run["status"] == "FAILED"
        assert run["error_message"] is not None

        # Verify that the checkpoint did not advance.
        checkpoint = coordinator._checkpoint_repository.get_checkpoint(
            account_id
        )

        assert checkpoint["last_updated_at"] == previous_timestamp
        assert checkpoint["last_event_id"] == "EVT000"

        # Verify that the original event hash was preserved.
        with pool.get_connection() as conn:
            event = conn.execute(
                """
                SELECT payload_hash
                FROM control.ingested_events
                WHERE account_id = %s AND event_id = %s
                """,
                (account_id, "EVT001"),
            ).fetchone()

        assert event[0] == "a" * 64

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                "DELETE FROM control.ingested_events WHERE account_id = %s",
                (account_id,),
            )
            conn.execute(
                "DELETE FROM control.ingestion_runs WHERE run_id = %s",
                (run_id,),
            )
            conn.execute(
                "DELETE FROM control.ingestion_checkpoints WHERE account_id = %s",
                (account_id,),
            )


def test_complete_ingestion_lifecycle(setup_coordinator):
    coordinator, pool = setup_coordinator

    account_id = f"merchant_{uuid.uuid4()}"

    timestamp = datetime(
        2026, 11, 24, 10, 0,
        tzinfo=timezone.utc
    )

    run_id = None

    try:
        # 1. Start ingestion.
        run_id = coordinator.start_ingestion(account_id)

        # 2. Register an event already persisted to Bronze.
        result = coordinator.register_persisted_event(
            run_id=run_id,
            account_id=account_id,
            event_id="EVT001",
            transaction_id="TXN100",
            source_updated_at=timestamp,
            payload_hash="a" * 64,
            bronze_uri=f"s3://bronze/{account_id}/EVT001.json",
            records_fetched=1,
            records_persisted=1,
        )

        assert result == "inserted"

        # 3. Complete ingestion.
        coordinator.complete_ingestion(
            run_id=run_id,
            records_fetched=1,
            records_persisted=1,
        )

        # 4. Verify ingestion run.
        run = coordinator._run_repository.get_run(run_id)

        assert run["status"] == "SUCCEEDED"
        assert run["records_fetched"] == 1
        assert run["records_persisted"] == 1
        assert run["completed_at"] is not None

        # 5. Verify checkpoint.
        checkpoint = coordinator._checkpoint_repository.get_checkpoint(
            account_id
        )

        assert checkpoint["last_event_id"] == "EVT001"
        assert checkpoint["last_updated_at"] == timestamp

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                "DELETE FROM control.ingested_events WHERE account_id = %s",
                (account_id,),
            )

            if run_id is not None:
                conn.execute(
                    "DELETE FROM control.ingestion_runs WHERE run_id = %s",
                    (run_id,),
                )

            conn.execute(
                "DELETE FROM control.ingestion_checkpoints WHERE account_id = %s",
                (account_id,),
            )
