
"""Run the SFTP-to-Snowflake CSV ingestion workflow."""

import argparse
from datetime import date
from pathlib import Path

from src.audit_logger import (
    create_audit_record,
    mark_audit_failed,
    mark_audit_success,
    mark_audit_skipped,
)
from src.ingestion import process_file
from src.sftp_download import download_from_sftp
from src.snowflake_loader import load_csv_to_snowflake


def main(remote_filename: str = "sales_2026-10-24.csv"):
    """Download, validate, load, and audit one CSV file."""

    # Derive the processing date from the filename.
    try:
        processing_date = date.fromisoformat(
            Path(remote_filename).stem.removeprefix("sales_")
        )
    except ValueError as error:
        raise ValueError(
            f"Invalid sales filename date: {remote_filename}"
        ) from error

    # Step 1: Create an audit record before ingestion starts.
    attempt_id = create_audit_record(
        remote_filename,
        processing_date,
    )

    try:
        # Step 2: Download the requested file from SFTP.
        csv_path = download_from_sftp(remote_filename)

        # Step 3: Validate and load the file.
        result = process_file(
            csv_path,
            loader=load_csv_to_snowflake,
        )

        # Step 4: Record the outcome.
        if result["status"] == "PROCESSED":
            mark_audit_success(
                attempt_id,
                result["row_count"],
            )

        elif result["status"] in ("FAILED", "REJECTED"):
            error_message = "; ".join(
                str(error) for error in result["errors"]
            ) or f"Ingestion ended with status {result['status']}"

            mark_audit_failed(attempt_id, error_message)

        elif result["status"] == "SKIPPED":
            # This is not a new load. Record the attempt as skipped.
            mark_audit_skipped(attempt_id)

        else:
            mark_audit_failed(
                attempt_id,
                f"Unexpected ingestion status: {result['status']}",
            )

        # Step 5: Report the ingestion outcome.
        print("\nIngestion result:")
        print(f"Status: {result['status']}")
        print(f"Rows: {result['row_count']}")
        print(f"File hash: {result['file_hash']}")
        print(f"Audit attempt: {attempt_id}")

        if result["errors"]:
            print("Errors:")
            for error in result["errors"]:
                print(error)

        return result

    except Exception as error:
        # Record unexpected failures, including SFTP download failures.
        try:
            mark_audit_failed(attempt_id, str(error))
        except Exception as audit_error:
            print(f"Could not update audit record: {audit_error}")

        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Download and ingest a retail sales CSV from SFTP."
    )
    parser.add_argument(
        "filename",
        nargs="?",
        default="sales_2026-10-24.csv",
        help="CSV filename on the SFTP server.",
    )
    args = parser.parse_args()

    main(args.filename)
