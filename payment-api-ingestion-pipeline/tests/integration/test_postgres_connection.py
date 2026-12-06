
import uuid

import pytest

from payment_pipeline.config.base import Environment
from payment_pipeline.config.postgres import PostgresSettings
from payment_pipeline.control.postgres import PostgresConnectionPool


@pytest.fixture
def pool():
    """Create and close a real PostgreSQL connection pool."""

    settings = PostgresSettings(
        environment=Environment.DEVELOPMENT
    )

    connection_pool = PostgresConnectionPool(settings)
    connection_pool.open()

    try:
        yield connection_pool
    finally:
        connection_pool.close()


@pytest.fixture
def pool_test_table(pool):
    """Create a test table and remove it after testing."""

    with pool.get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pool_test_transactions (
                id TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        conn.execute("TRUNCATE TABLE pool_test_transactions")

    try:
        yield
    finally:
        with pool.get_connection() as conn:
            conn.execute("""
                DROP TABLE IF EXISTS pool_test_transactions
            """)


def test_real_postgres_connection(pool):
    """Verify that Python can execute SQL against PostgreSQL."""

    with pool.get_connection() as conn:
        result = conn.execute("SELECT 1").fetchone()

    assert result == (1,)


def test_transaction_commit(pool, pool_test_table):
    """Verify that successful transactions are committed."""

    test_id = str(uuid.uuid4())

    with pool.get_connection() as conn:
        conn.execute(
            """
            INSERT INTO pool_test_transactions (id, value)
            VALUES (%s, %s)
            """,
            (test_id, "committed")
        )

    with pool.get_connection() as conn:
        result = conn.execute(
            """
            SELECT value
            FROM pool_test_transactions
            WHERE id = %s
            """,
            (test_id,)
        ).fetchone()

    assert result == ("committed",)


def test_transaction_rollback(pool, pool_test_table):
    """Verify that failed transactions are rolled back."""

    test_id = str(uuid.uuid4())

    with pytest.raises(ValueError, match="Simulated failure"):
        with pool.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO pool_test_transactions (id, value)
                VALUES (%s, %s)
                """,
                (test_id, "should_rollback")
            )

            raise ValueError("Simulated failure")

    with pool.get_connection() as conn:
        result = conn.execute(
            """
            SELECT value
            FROM pool_test_transactions
            WHERE id = %s
            """,
            (test_id,)
        ).fetchone()

    assert result is None
