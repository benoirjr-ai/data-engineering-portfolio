import uuid
from datetime import datetime, timezone
from decimal import Decimal

import pytest
import requests

from payment_pipeline.config.base import Environment
from payment_pipeline.config.postgres import PostgresSettings
from payment_pipeline.control.postgres import PostgresConnectionPool
from payment_pipeline.ingestion.api_models import PaymentEvent
from payment_pipeline.ingestion.coordinator import IngestionCoordinator
from payment_pipeline.ingestion.ingested_events import IngestedEventRepository
from payment_pipeline.ingestion.ingestion_checkpoints import (
    IngestionCheckpointRepository,
)
from payment_pipeline.ingestion.ingestion_runs import IngestionRunRepository
from payment_pipeline.ingestion.ingestion_service import IngestionService
from payment_pipeline.ingestion.pipeline import IngestionPipeline
from payment_pipeline.storage.bronze import BronzeStorage
from payment_pipeline.storage.dead_letter import DeadLetterQueue


def make_event(event_id, updated_at):
    return PaymentEvent(
        event_id=event_id,
        transaction_id=f"txn_{event_id}",
        status="succeeded",
        amount=Decimal("10.00"),
        currency="USD",
        created_at=updated_at,
        updated_at=updated_at,
    )


class FakeProvider:
    """Imitates the provider contract: sorted, inclusive filter, can crash."""

    def __init__(self, events, fail_after=None):
        self._events = sorted(
            events, key=lambda e: (e.updated_at, e.event_id)
        )
        self.fail_after = fail_after
        self.requested_since = []

    def iter_events(self, updated_since=None):
        self.requested_since.append(updated_since)
        returned = 0

        for event in self._events:
            if updated_since is not None and event.updated_at < updated_since:
                continue

            if self.fail_after is not None and returned == self.fail_after:
                raise requests.ConnectionError("provider unreachable")

            returned += 1
            yield event


@pytest.fixture
def pool():
    settings = PostgresSettings(environment=Environment.DEVELOPMENT)
    pool = PostgresConnectionPool(settings)
    pool.open()

    try:
        yield pool
    finally:
        pool.close()


@pytest.fixture
def account_id(pool):
    account_id = f"merchant_{uuid.uuid4()}"

    yield account_id

    with pool.get_connection() as conn:
        conn.execute(
            "DELETE FROM control.ingested_events WHERE account_id = %s",
            (account_id,),
        )
        conn.execute(
            "DELETE FROM control.ingestion_runs WHERE account_id = %s",
            (account_id,),
        )
        conn.execute(
            "DELETE FROM control.ingestion_checkpoints WHERE account_id = %s",
            (account_id,),
        )


def build_pipeline(pool, provider, tmp_path):
    coordinator = IngestionCoordinator(
        run_repository=IngestionRunRepository(pool),
        checkpoint_repository=IngestionCheckpointRepository(pool),
        event_repository=IngestedEventRepository(pool),
    )
    service = IngestionService(
        coordinator=coordinator,
        bronze_storage=BronzeStorage(tmp_path / "bronze"),
        dead_letter_queue=DeadLetterQueue(tmp_path / "dlq"),
    )

    pipeline = IngestionPipeline(
        coordinator=coordinator,
        ingestion_service=service,
        api_client=provider,
    )

    return pipeline, coordinator


def get_run(pool, run_id):
    with pool.get_connection() as conn:
        return conn.execute(
            """
            SELECT status, records_fetched, records_persisted, error_message
            FROM control.ingestion_runs
            WHERE run_id = %s
            """,
            (run_id,),
        ).fetchone()


def count_events(pool, account_id):
    with pool.get_connection() as conn:
        return conn.execute(
            """
            SELECT COUNT(*) FROM control.ingested_events
            WHERE account_id = %s
            """,
            (account_id,),
        ).fetchone()[0]


T1 = datetime(2025, 1, 10, 10, 0, 0, tzinfo=timezone.utc)
T2 = datetime(2025, 1, 10, 10, 5, 0, tzinfo=timezone.utc)


def three_events():
    # evt_a and evt_b share a timestamp: the event_id is the tie-breaker.
    return [
        make_event("evt_a", T1),
        make_event("evt_b", T1),
        make_event("evt_c", T2),
    ]


def test_initial_load_ingests_everything_and_sets_checkpoint(
    pool, account_id, tmp_path
):
    provider = FakeProvider(three_events())
    pipeline, coordinator = build_pipeline(pool, provider, tmp_path)

    summary = pipeline.run(account_id)

    assert provider.requested_since == [None]
    assert summary.records_fetched == 3
    assert summary.records_persisted == 3
    assert summary.records_duplicate == 0

    assert get_run(pool, summary.run_id) == ("SUCCEEDED", 3, 3, None)
    assert count_events(pool, account_id) == 3

    checkpoint = coordinator.get_checkpoint(account_id)
    assert checkpoint["last_updated_at"] == T2
    assert checkpoint["last_event_id"] == "evt_c"


def test_rerun_rereads_overlap_and_registers_only_duplicates(
    pool, account_id, tmp_path
):
    provider = FakeProvider(three_events())
    pipeline, coordinator = build_pipeline(pool, provider, tmp_path)

    pipeline.run(account_id)
    second = pipeline.run(account_id)

    # Window starts 24h before the checkpoint (T2), floored to the second.
    assert provider.requested_since[1] == datetime(
        2025, 1, 9, 10, 5, 0, tzinfo=timezone.utc
    )

    assert second.records_fetched == 3
    assert second.records_persisted == 0
    assert second.records_duplicate == 3
    assert get_run(pool, second.run_id) == ("SUCCEEDED", 3, 0, None)

    assert count_events(pool, account_id) == 3

    checkpoint = coordinator.get_checkpoint(account_id)
    assert checkpoint["last_updated_at"] == T2
    assert checkpoint["last_event_id"] == "evt_c"


def test_crash_mid_stream_then_rerun_recovers_without_loss_or_duplicates(
    pool, account_id, tmp_path
):
    provider = FakeProvider(three_events(), fail_after=2)
    pipeline, coordinator = build_pipeline(pool, provider, tmp_path)

    with pytest.raises(requests.ConnectionError):
        pipeline.run(account_id)

    with pool.get_connection() as conn:
        failed_run_id = conn.execute(
            """
            SELECT run_id FROM control.ingestion_runs
            WHERE account_id = %s
            """,
            (account_id,),
        ).fetchone()[0]

    assert get_run(pool, failed_run_id) == (
        "FAILED", 2, 2, "provider unreachable"
    )

    # Checkpoint stopped at the last safely registered event.
    checkpoint = coordinator.get_checkpoint(account_id)
    assert checkpoint["last_updated_at"] == T1
    assert checkpoint["last_event_id"] == "evt_b"
    assert count_events(pool, account_id) == 2

    # Provider recovers; rerun fills the gap.
    provider.fail_after = None
    summary = pipeline.run(account_id)

    assert summary.records_fetched == 3
    assert summary.records_persisted == 1
    assert summary.records_duplicate == 2
    assert count_events(pool, account_id) == 3

    checkpoint = coordinator.get_checkpoint(account_id)
    assert checkpoint["last_updated_at"] == T2
    assert checkpoint["last_event_id"] == "evt_c"