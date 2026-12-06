from datetime import datetime

from payment_pipeline.control.postgres import PostgresConnectionPool


class IngestionCheckpointRepository:
    
    def __init__(self, pool: PostgresConnectionPool):
        self._pool = pool


    def ensure_checkpoint(self, account_id: str) -> None:
        if not account_id.strip():
            raise ValueError("account_id cannot be empty.")

        with self._pool.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO control.ingestion_checkpoints (account_id)
                VALUES (%s)
                ON CONFLICT (account_id) DO NOTHING;
                """,
                (account_id,),
            )

    def update_checkpoint(
        self, 
        account_id: str, 
        last_updated_at: datetime,
        last_event_id: str,
    ) -> bool:

        if not account_id.strip():
            raise ValueError("account_id cannot be empty.")

        if not last_event_id.strip():
            raise ValueError("last_event_id cannot be empty.")

        if (
            last_updated_at.tzinfo is None
            or last_updated_at.utcoffset() is None
        ):
            raise ValueError("last_updated_at must be timezone-aware.")

        with self._pool.get_connection() as conn:
            result = conn.execute(
                """
                UPDATE control.ingestion_checkpoints
                SET 
                    last_updated_at = %s,
                    last_event_id = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE account_id = %s
                 AND (
                     last_updated_at IS NULL
                     OR (last_updated_at, last_event_id) < (%s, %s)
                 )
                RETURNING account_id;
                """,
                (
                    last_updated_at,
                    last_event_id,
                    account_id,
                    last_updated_at,
                    last_event_id,
                ),
            ).fetchone()

        return result is not None


    def get_checkpoint(self, account_id: str) -> dict[str, object] | None:
        if not account_id.strip():
            raise ValueError("account_id cannot be empty.")
        
        with self._pool.get_connection() as conn:
            result = conn.execute(
                """
                SELECT 
                    account_id,
                    last_updated_at,
                    last_event_id,
                    updated_at
                FROM control.ingestion_checkpoints
                WHERE account_id = %s;
                """,
                (account_id,),
            ).fetchone()

        if result is None:
            return None

        return {
            "account_id": result[0],
            "last_updated_at": result[1],
            "last_event_id": result[2],
            "updated_at": result[3],
        }