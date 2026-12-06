import argparse
import logging
from pathlib import Path

from payment_pipeline.config.exceptions import ConfigurationError
from payment_pipeline.config.loader import AppConfig, load_config
from payment_pipeline.control.postgres import PostgresConnectionPool
from payment_pipeline.ingestion.api_client import PaymentAPIClient
from payment_pipeline.ingestion.coordinator import IngestionCoordinator
from payment_pipeline.ingestion.ingested_events import IngestedEventRepository
from payment_pipeline.ingestion.ingestion_checkpoints import (
    IngestionCheckpointRepository
)
from payment_pipeline.ingestion.ingestion_runs import IngestionRunRepository
from payment_pipeline.ingestion.ingestion_service import IngestionService
from payment_pipeline.ingestion.pipeline import (
    IngestionPipeline,
    IngestionSummary,
)
from payment_pipeline.storage.bronze import BronzeStorage
from payment_pipeline.storage.dead_letter import DeadLetterQueue

logger = logging.getLogger("payment_pipeline")

EXIT_OK = 0
EXIT_INGESTION_FAILED = 1
EXIT_CONFIG_ERROR = 2


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="payment-ingest",
        description="Ingest payment events for one account.",
    )
    parser.add_argument(
        "--account",
        required=True,
        help="Account (merchant) identifier to ingest.",
    )
    parser.add_argument(
        "--bronze-dir",
        type=Path,
        default=Path("data/bronze"),
        help="Root directory for raw Bronze payloads.",
    )
    parser.add_argument(
        "--dlq-dir",
        type=Path,
        default=Path("data/dlq"),
        help="Root directory for dead-letter anomaly records.",
    )

    return parser.parse_args(argv)


def run_ingestion(
        config: AppConfig,
        account_id: str,
        bronze_dir: Path,
        dlq_dir: Path,
) -> IngestionSummary:
    pool = PostgresConnectionPool(config.postgres)
    pool.open()

    try:
        coordinator = IngestionCoordinator(
            run_repository=IngestionRunRepository(pool),
            checkpoint_repository=IngestionCheckpointRepository(pool),
            event_repository=IngestedEventRepository(pool),
        )
        service = IngestionService(
            coordinator=coordinator,
            bronze_storage=BronzeStorage(bronze_dir),
            dead_letter_queue=DeadLetterQueue(dlq_dir),
        )

        with PaymentAPIClient(config.api) as client:
            pipeline = IngestionPipeline(
                coordinator=coordinator,
                ingestion_service=service,
                api_client=client,
            )

            return pipeline.run(account_id)

    finally:
        pool.close()


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",  
    )

    args = parse_args(argv)

    try:
        config = load_config()
    except ConfigurationError as exc:
        logger.error("Configuration error: %s", exc)
        return EXIT_CONFIG_ERROR

    try:
        summary = run_ingestion(
            config=config,
            account_id=args.account,
            bronze_dir=args.bronze_dir,
            dlq_dir=args.dlq_dir,
        )
    except Exception:
        logger.exception("Ingestion failed for account %s", args.account)
        return EXIT_INGESTION_FAILED

    logger.info(
        "Ingestion succeeded: run_id=%s fetched=%d persisted=%d duplicates=%d",
        summary.run_id,
        summary.records_fetched,
        summary.records_persisted,
        summary.records_duplicate,
    )

    return EXIT_OK