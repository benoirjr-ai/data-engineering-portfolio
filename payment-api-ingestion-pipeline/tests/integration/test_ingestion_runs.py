import uuid

import pytest

from payment_pipeline.config.base import Environment
from payment_pipeline.config.postgres import PostgresSettings
from payment_pipeline.control.postgres import PostgresConnectionPool
from payment_pipeline.ingestion.ingestion_runs import IngestionRunRepository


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


def test_create_run(pool):
    repository = IngestionRunRepository(pool)

    run_id = repository.create_run("merchant_A")

    assert isinstance(run_id, uuid.UUID)

    with pool.get_connection() as conn:
        result = conn.execute(
            """
            SELECT account_id, status, records_fetched,
                   records_persisted, completed_at
            FROM control.ingestion_runs
            WHERE run_id = %s
            """,
            (run_id,)
        ).fetchone()

        conn.execute(
            "DELETE FROM control.ingestion_runs WHERE run_id = %s",
            (run_id,)
        )

    assert result == ("merchant_A", "RUNNING", 0, 0, None)


def test_mark_run_succeeded(pool):
    repository = IngestionRunRepository(pool)

    run_id = repository.create_run("merchant_A")

    repository.mark_succeeded(
        run_id=run_id,
        records_fetched=1000,
        records_persisted=1000,
    )

    with pool.get_connection() as conn:
        result = conn.execute(
            """
            SELECT status, records_fetched,
                   records_persisted, completed_at
            FROM control.ingestion_runs
            WHERE run_id = %s
            """,
            (run_id,)
        ).fetchone()

        conn.execute(
            "DELETE FROM control.ingestion_runs WHERE run_id = %s",
            (run_id,)
        )

    assert result[0] == "SUCCEEDED"
    assert result[1] == 1000
    assert result[2] == 1000
    assert result[3] is not None




def test_mark_run_failed(pool):
    repository = IngestionRunRepository(pool)

    run_id = repository.create_run("merchant_A")

    repository.mark_failed(
        run_id=run_id,
        records_fetched=1000,
        records_persisted=700,
        error_message="Bronze storage failure",
    )

    with pool.get_connection() as conn:
        result = conn.execute(
            """
            SELECT status, records_fetched,
                   records_persisted, completed_at, error_message
            FROM control.ingestion_runs
            WHERE run_id = %s
            """,
            (run_id,)
        ).fetchone()

        conn.execute(
            "DELETE FROM control.ingestion_runs WHERE run_id = %s",
            (run_id,)
        )

    assert result[0] == "FAILED"
    assert result[1] == 1000
    assert result[2] == 700
    assert result[3] is not None
    assert result[4] == "Bronze storage failure"



def test_get_run(pool):
    repository = IngestionRunRepository(pool)

    run_id = repository.create_run("merchant_A")

    repository.mark_succeeded(
        run_id=run_id,
        records_fetched=500,
        records_persisted=500,
    )

    result = repository.get_run(run_id)

    assert result is not None
    assert result["run_id"] == run_id
    assert result["status"] == "SUCCEEDED"
    assert result["records_fetched"] == 500
    assert result["records_persisted"] == 500
    assert result["completed_at"] is not None
    assert result["account_id"] == "merchant_A"

    with pool.get_connection() as conn:
        conn.execute(
            "DELETE FROM control.ingestion_runs WHERE run_id = %s",
            (run_id,)
        )


def test_get_run_returns_none_when_not_found(pool):
    repository = IngestionRunRepository(pool)

    result = repository.get_run(uuid.uuid4())

    assert result is None


def test_cannot_mark_succeeded_run_as_failed(pool):
    repository = IngestionRunRepository(pool)

    run_id = repository.create_run("merchant_A")

    repository.mark_succeeded(
        run_id=run_id,
        records_fetched=100,
        records_persisted=100,
    )

    with pytest.raises(ValueError, match="not RUNNING"):
        repository.mark_failed(
            run_id=run_id,
            records_fetched=100,
            records_persisted=100,
            error_message="Late failure",
        )

    result = repository.get_run(run_id)

    assert result["status"] == "SUCCEEDED"

    with pool.get_connection() as conn:
        conn.execute(
            "DELETE FROM control.ingestion_runs WHERE run_id = %s",
            (run_id,)
        )


def test_multiple_accounts_have_independent_runs(pool):
    repository = IngestionRunRepository(pool)

    merchant_a_run = repository.create_run("merchant_A")
    merchant_b_run = repository.create_run("merchant_B")

    try:
        repository.mark_succeeded(
            merchant_a_run,
            records_fetched=100,
            records_persisted=100,
        )

        merchant_a = repository.get_run(merchant_a_run)
        merchant_b = repository.get_run(merchant_b_run)

        assert merchant_a["account_id"] == "merchant_A"
        assert merchant_b["account_id"] == "merchant_B"

        assert merchant_a["status"] == "SUCCEEDED"
        assert merchant_b["status"] == "RUNNING"

    finally:
        with pool.get_connection() as conn:
            conn.execute(
                """
                DELETE FROM control.ingestion_runs
                WHERE run_id IN (%s, %s)
                """,
                (merchant_a_run, merchant_b_run),
            )