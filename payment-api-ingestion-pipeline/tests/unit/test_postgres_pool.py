
import pytest
from unittest.mock import MagicMock, Mock

from payment_pipeline.control.postgres import PostgresConnectionPool
from payment_pipeline.control import postgres as postgres_module


def test_get_connection_fails_when_pool_is_not_initialized():
    pool = PostgresConnectionPool(settings=Mock())

    with pytest.raises(
        RuntimeError,
        match=r"^Connection pool is not initialized$"
):
        with pool.get_connection():
            pass


def test_get_connection_returns_connection_from_pool():
    pool_manager = PostgresConnectionPool(settings=Mock())

    mock_pool = MagicMock()
    mock_connection = Mock()

    mock_pool.connection.return_value.__enter__.return_value = (
        mock_connection
    )

    pool_manager._pool = mock_pool
    pool_manager._pid = postgres_module.os.getpid()

    with pool_manager.get_connection() as connection:
        assert connection is mock_connection

    mock_pool.connection.assert_called_once()
    mock_pool.connection.return_value.__exit__.assert_called_once()


def test_get_connection_handles_exception():
    pool_manager = PostgresConnectionPool(settings=Mock())

    mock_pool = MagicMock()
    mock_connection = Mock()

    context_manager = MagicMock()
    context_manager.__enter__.return_value = mock_connection
    context_manager.__exit__.return_value = False

    mock_pool.connection.return_value = context_manager
    pool_manager._pool = mock_pool
    pool_manager._pid = postgres_module.os.getpid()

    with pytest.raises(ValueError, match="query failed"):
        with pool_manager.get_connection():
            raise ValueError("query failed")

    context_manager.__exit__.assert_called_once()

    assert context_manager.__exit__.call_args.args[0] is ValueError



def test_close_when_pool_is_not_initialized():
    pool_manager = PostgresConnectionPool(settings=Mock())

    pool_manager.close()

    assert pool_manager._pool is None


def test_close_shuts_down_pool():
    pool_manager = PostgresConnectionPool(settings=Mock())
    mock_pool = Mock()

    pool_manager._pool = mock_pool
    pool_manager._pid = postgres_module.os.getpid()

    pool_manager.close()

    mock_pool.close.assert_called_once()
    assert pool_manager._pool is None
    assert pool_manager._pid is None


def test_open_initializes_connection_pool(monkeypatch):
    settings = Mock(
        min_pool_size=1,
        max_pool_size=5,
        pool_timeout_seconds=10,
    )

    manager = PostgresConnectionPool(settings=settings)
    manager._build_conninfo = Mock(return_value="test_conninfo")

    mock_pool = Mock()

    pool_factory = Mock(return_value=mock_pool)

    monkeypatch.setattr(
        postgres_module,
        "ConnectionPool",
        pool_factory,
    )

    manager.open()

    pool_factory.assert_called_once_with(
        conninfo="test_conninfo",
        min_size=1,
        max_size=5,
        timeout=10,
        open=False,
    )

    mock_pool.open.assert_called_once_with(wait=True)

    assert manager._pool is mock_pool
    assert manager._pid == postgres_module.os.getpid()

def test_open_closes_pool_when_initialization_fails(monkeypatch):
    settings = Mock(
        min_pool_size=1,
        max_pool_size=5,
        pool_timeout_seconds=10,
    )

    manager = PostgresConnectionPool(settings=settings)
    manager._build_conninfo = Mock(return_value="test_conninfo")

    mock_pool = Mock()
    mock_pool.open.side_effect = RuntimeError("Database unavailable")

    monkeypatch.setattr(
        postgres_module,
        "ConnectionPool",
        Mock(return_value=mock_pool),
    )

    with pytest.raises(RuntimeError, match="Database unavailable"):
        manager.open()

    mock_pool.close.assert_called_once()
    assert manager._pool is None

def test_pool_rejects_connection_from_different_process(monkeypatch):
    manager = PostgresConnectionPool(settings=Mock())

    mock_pool = MagicMock()
    manager._pool = mock_pool
    manager._pid = 100

    monkeypatch.setattr(
        postgres_module.os,
        "getpid",
        lambda: 200,
    )

    with pytest.raises(
        RuntimeError,
        match="different process"
    ):
        with manager.get_connection():
            pass

    mock_pool.connection.assert_not_called()


def test_close_rejects_different_process(monkeypatch):
    manager = PostgresConnectionPool(settings=Mock())

    mock_pool = Mock()
    manager._pool = mock_pool
    manager._pid = 100

    monkeypatch.setattr(
        postgres_module.os,
        "getpid",
        lambda: 200,
    )

    with pytest.raises(RuntimeError, match="different process"):
        manager.close()

    mock_pool.close.assert_not_called()