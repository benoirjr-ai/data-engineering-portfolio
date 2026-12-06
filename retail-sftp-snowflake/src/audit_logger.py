
"""Write ingestion attempt records to the Snowflake audit table."""

from datetime import date
from pathlib import Path
from uuid import uuid4

from src.snowflake_connection import get_snowflake_connection


AUDIT_TABLE = "RETAIL_DB.RAW.INGESTION_AUDIT"


def create_audit_record(
    source_file: str,
    processing_date: date,
) -> str:
    """Create a RUNNING audit record and return its attempt ID."""

    attempt_id = str(uuid4())
    connection = get_snowflake_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                INSERT INTO {AUDIT_TABLE} (
                    ATTEMPT_ID,
                    SOURCE_FILE,
                    PROCESSING_DATE,
                    STATUS
                )
                VALUES (%s, %s, %s, %s)
                """,
                (
                    attempt_id,
                    Path(source_file).name,
                    processing_date,
                    "RUNNING",
                ),
            )

            connection.commit()
            return attempt_id

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def mark_audit_success(attempt_id: str, rows_loaded: int) -> None:
    """Mark an ingestion attempt as successful."""

    connection = get_snowflake_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                UPDATE {AUDIT_TABLE}
                SET
                    STATUS = %s,
                    ROWS_LOADED = %s,
                    COMPLETED_AT = CURRENT_TIMESTAMP(),
                    ERROR_MESSAGE = NULL
                WHERE ATTEMPT_ID = %s
                  AND STATUS = 'RUNNING'
                """,
                ("SUCCESS", rows_loaded, attempt_id),
            )

            if cursor.rowcount != 1:
                raise RuntimeError(
                    f"Expected one RUNNING audit record for {attempt_id}; "
                    f"updated {cursor.rowcount} rows."
                )

            connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def mark_audit_failed(attempt_id: str, error_message: str) -> None:
    """Mark an ingestion attempt as failed."""

    connection = get_snowflake_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                UPDATE {AUDIT_TABLE}
                SET
                    STATUS = %s,
                    COMPLETED_AT = CURRENT_TIMESTAMP(),
                    ERROR_MESSAGE = %s
                WHERE ATTEMPT_ID = %s
                  AND STATUS = 'RUNNING'
                """,
                ("FAILED", error_message[:2000], attempt_id),
            )

            if cursor.rowcount != 1:
                raise RuntimeError(
                    f"Expected one RUNNING audit record for {attempt_id}; "
                    f"updated {cursor.rowcount} rows."
                )

            connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def mark_audit_skipped(attempt_id: str) -> None:
    """Mark an ingestion attempt as skipped."""

    connection = get_snowflake_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                UPDATE {AUDIT_TABLE}
                SET
                    STATUS = %s,
                    COMPLETED_AT = CURRENT_TIMESTAMP(),
                    ERROR_MESSAGE = NULL
                WHERE ATTEMPT_ID = %s
                  AND STATUS = 'RUNNING'
                """,
                ("SKIPPED", attempt_id),
            )

            if cursor.rowcount != 1:
                raise RuntimeError(
                    f"Expected one RUNNING audit record for {attempt_id}; "
                    f"updated {cursor.rowcount} rows."
                )

            connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()
