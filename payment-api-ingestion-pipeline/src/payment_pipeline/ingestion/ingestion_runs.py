from uuid import UUID

from payment_pipeline.control.postgres import PostgresConnectionPool

class IngestionRunRepository:

    def __init__(self, pool: PostgresConnectionPool):
        self._pool = pool


    def create_run(self, account_id: str) -> UUID:
        if not account_id.strip():
            raise ValueError("account_id cannont be empty")
        
        with self._pool.get_connection() as conn:
            result = conn.execute(
                """
                INSERT INTO control.ingestion_runs (account_id)
                VALUES (%s)
                RETURNING run_id;
                """,
                (account_id,),
            ).fetchone()

        if result is None:
            raise RuntimeError("Failed to create ingestion run.")

        return result[0]


    def mark_succeeded(self, run_id: UUID, records_fetched: int, records_persisted: int) -> None:
        with self._pool.get_connection() as conn:
            result = conn.execute(
                """
                UPDATE control.ingestion_runs
                SET 
                    status = 'SUCCEEDED',
                    completed_at = CURRENT_TIMESTAMP,
                    records_fetched = %s,
                    records_persisted = %s
                WHERE run_id = %s
                    AND status = 'RUNNING'
                RETURNING run_id;
                """,
                (records_fetched, records_persisted, run_id),
            ).fetchone()

            if result is None:
                raise ValueError(
                    f"Ingestion run {run_id} does not exist "
                    "or is not RUNNING"
                )


    
    def mark_failed(
        self,
        run_id: UUID,
        records_fetched: int,
        records_persisted: int,
        error_message: str,
    ) -> None:
        with self._pool.get_connection() as conn:
            result = conn.execute(
                """
                UPDATE control.ingestion_runs
                SET
                    status = 'FAILED',
                    completed_at = CURRENT_TIMESTAMP,
                    records_fetched = %s,
                    records_persisted = %s,
                    error_message = %s
                WHERE run_id = %s
                AND status = 'RUNNING'
                RETURNING run_id;
                """,
                (records_fetched, records_persisted, error_message, run_id,),
            ).fetchone()

            if result is None:
                raise ValueError(
                    f"Ingestion run {run_id} does not exist "
                    "or is not RUNNING."
                )



    def get_run(self, run_id: UUID) -> dict[str, object] | None:
        with self._pool.get_connection() as conn:
            result = conn.execute(
                """
                SELECT
                    run_id,
                    account_id,
                    status,
                    started_at,
                    completed_at,
                    records_fetched,
                    records_persisted,
                    error_message
                FROM control.ingestion_runs
                WHERE run_id = %s;
                """,
                (run_id,),
            ).fetchone()

        if result is None:
            return None

        return {
            "run_id": result[0],
            "account_id": result[1],
            "status": result[2],
            "started_at": result[3],
            "completed_at": result[4],
            "records_fetched": result[5],
            "records_persisted": result[6],
            "error_message": result[7],
        }
