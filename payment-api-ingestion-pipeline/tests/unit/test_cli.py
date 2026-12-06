from pathlib import Path
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest

from payment_pipeline import cli
from payment_pipeline.config.exceptions import ConfigurationError
from payment_pipeline.ingestion.pipeline import IngestionSummary


def test_parse_args_uses_defaults():
    args = cli.parse_args(["--account", "merchant_A"])

    assert args.account == "merchant_A"
    assert args.bronze_dir == Path("data/bronze")
    assert args.dlq_dir == Path("data/dlq")


def test_parse_args_accepts_custom_directories():
    args = cli.parse_args(
        ["--account", "merchant_A", "--bronze-dir", "b", "--dlq-dir", "d"]
    )

    assert args.bronze_dir == Path("b")
    assert args.dlq_dir == Path("d")


def test_parse_args_requires_account():
    with pytest.raises(SystemExit) as exc_info:
        cli.parse_args([])

    assert exc_info.value.code == 2


def test_main_returns_config_error_code(monkeypatch):
    monkeypatch.setattr(
        cli,
        "load_config",
        Mock(side_effect=ConfigurationError(["Missing environment"])),
    )
    run = Mock()
    monkeypatch.setattr(cli, "run_ingestion", run)

    assert cli.main(["--account", "merchant_A"]) == cli.EXIT_CONFIG_ERROR
    run.assert_not_called()


def test_main_returns_zero_on_success(monkeypatch):
    config = Mock()
    summary = IngestionSummary(
        run_id=uuid4(),
        records_fetched=3,
        records_persisted=2,
        records_duplicate=1,
    )
    monkeypatch.setattr(cli, "load_config", Mock(return_value=config))
    run = Mock(return_value=summary)
    monkeypatch.setattr(cli, "run_ingestion", run)

    exit_code = cli.main(
        ["--account", "merchant_A", "--bronze-dir", "b", "--dlq-dir", "d"]
    )

    assert exit_code == cli.EXIT_OK
    run.assert_called_once_with(
        config=config,
        account_id="merchant_A",
        bronze_dir=Path("b"),
        dlq_dir=Path("d"),
    )


def test_main_returns_failure_code_when_ingestion_raises(monkeypatch):
    monkeypatch.setattr(cli, "load_config", Mock(return_value=Mock()))
    monkeypatch.setattr(
        cli, "run_ingestion", Mock(side_effect=RuntimeError("boom"))
    )

    assert cli.main(["--account", "merchant_A"]) == cli.EXIT_INGESTION_FAILED


def test_run_ingestion_closes_pool_and_client_when_pipeline_fails(
    monkeypatch, tmp_path
):
    pool = Mock()
    monkeypatch.setattr(cli, "PostgresConnectionPool", Mock(return_value=pool))

    for name in (
        "IngestionCoordinator",
        "IngestionRunRepository",
        "IngestionCheckpointRepository",
        "IngestedEventRepository",
        "IngestionService",
        "BronzeStorage",
        "DeadLetterQueue",
    ):
        monkeypatch.setattr(cli, name, Mock())

    client = MagicMock()
    client.__enter__.return_value = client
    client.__exit__.return_value = False
    monkeypatch.setattr(cli, "PaymentAPIClient", Mock(return_value=client))

    pipeline = Mock()
    pipeline.run.side_effect = RuntimeError("boom")
    monkeypatch.setattr(cli, "IngestionPipeline", Mock(return_value=pipeline))

    with pytest.raises(RuntimeError, match="boom"):
        cli.run_ingestion(
            config=Mock(),
            account_id="merchant_A",
            bronze_dir=tmp_path / "b",
            dlq_dir=tmp_path / "d",
        )

    pool.open.assert_called_once()
    pool.close.assert_called_once()
    client.__exit__.assert_called_once()