import os 

from psycopg_pool import ConnectionPool

from contextlib import contextmanager
from collections.abc import Generator
from psycopg import Connection

from payment_pipeline.config.postgres import PostgresSettings
from psycopg.conninfo import make_conninfo

class PostgresConnectionPool:
    def __init__(self, settings: PostgresSettings):
        self._settings = settings 
        self._pool: ConnectionPool | None = None
        self._pid: int | None = None

    def _build_conninfo(self) -> str:
        return make_conninfo(
            host=self._settings.host,
            port=self._settings.port,
            dbname=self._settings.database,
            user=self._settings.username,
            password=self._settings.password.get_secret_value(),
        )

    def open(self) -> None:
        if self._pool is not None:
            raise RuntimeError("Connection pool is already initialized")

        pool = ConnectionPool(
            conninfo=self._build_conninfo(),
            min_size=self._settings.min_pool_size,
            max_size=self._settings.max_pool_size,
            timeout=self._settings.pool_timeout_seconds,
            open=False
        )

        try:
            pool.open(wait=True)
        except Exception:
            pool.close()
            raise

        self._pool = pool
        self._pid = os.getpid()


    def close(self) -> None:
        if self._pool is None:
            return

        if self._pid != os.getpid():
            raise RuntimeError(
                "Connection pool cannot be closed from a different process."
            )

        self._pool.close()
        self._pool = None
        self._pid = None


    @contextmanager
    def get_connection(self) -> Generator[Connection, None, None]:
        if self._pool is None:
            raise RuntimeError("Connection pool is not initialized")

        if self._pid != os.getpid():
            raise RuntimeError(
                "Connection pool cannot be used from a different process."
            )

        with self._pool.connection() as connection:
            yield connection