import re
from datetime import datetime
from typing import Literal

from payment_pipeline.control.postgres import PostgresConnectionPool


class IngestedEventRepository:

    def __init__(self, pool: PostgresConnectionPool):
        self._pool = pool


    def register_event(
        self, 
        account_id: str,
        event_id: str,
        transaction_id: str,
        source_updated_at: datetime,
        payload_hash: str,
        bronze_uri: str,
    ) -> Literal["inserted", "duplicate", "payload_changed"]:

        if not account_id.strip():
            raise ValueError("account_id cannot be empty.")

        if not event_id.strip():
            raise ValueError("event_id cannot be empty.")

        if not transaction_id.strip():
            raise ValueError("transaction_id cannot be empty.")

        if not bronze_uri.strip():
            raise ValueError("bronze_uri cannot be empty.")

        if (
            source_updated_at.tzinfo is None
            or source_updated_at.utcoffset() is None
        ):
            raise ValueError("source_updated_at must be timezone-aware.")

        if not  re.fullmatch(r"[0-9a-f]{64}", payload_hash):
            raise ValueError("payload_hash must be a valid SHA-256 hex digest.")
        

        with self._pool.get_connection() as conn:
            result = conn.execute(
                """
                INSERT INTO control.ingested_events(
                    account_id,
                    event_id,
                    transaction_id,
                    source_updated_at,
                    payload_hash,
                    bronze_uri
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (account_id, event_id) DO NOTHING
                RETURNING event_id;
                """,
                (
                    account_id,
                    event_id,
                    transaction_id,
                    source_updated_at,
                    payload_hash,
                    bronze_uri,
                ),
            ).fetchone()

            if result is not None:
                return "inserted"

            existing = conn.execute(
                """
                SELECT payload_hash
                FROM control.ingested_events
                WHERE account_id = %s
                  AND event_id = %s;
                """,
                (account_id, event_id),
            ).fetchone()

            if existing is None:
                raise RuntimeError("Unable to retrieve existing event.")

            if existing[0] == payload_hash:
                return "duplicate"

            return "payload_changed"


    def get_payload_hash(
            self,
            account_id: str,
            event_id: str,
    ) -> str | None:

        with self._pool.get_connection() as conn:
            result = conn.execute(
                """
                SELECT payload_hash
                FROM control.ingested_events
                WHERE account_id = %s
                 AND event_id = %s;
                """,
                (account_id, event_id),
            ).fetchone()

        if result is None:
            return None

        return result[0]