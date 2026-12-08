"""Unit tests for the SFTP ingestion runner."""

import unittest
from pathlib import Path
from unittest.mock import patch

from src import run_ingestion


class TestRunIngestion(unittest.TestCase):
    """Test the orchestration between SFTP and ingestion."""

    def setUp(self):
        """Keep these unit tests away from Snowflake."""
        for name in (
            "create_audit_record",
            "mark_audit_success",
            "mark_audit_failed",
            "mark_audit_skipped",
        ):
            patcher = patch.object(run_ingestion, name)
            mock = patcher.start()
            self.addCleanup(patcher.stop)

            if name == "create_audit_record":
                mock.return_value = "attempt-test"

    @patch("src.run_ingestion.process_file")
    @patch("src.run_ingestion.download_from_sftp")
    def test_downloaded_file_is_passed_to_ingestion(
        self,
        mock_download,
        mock_process,
    ):
        """The downloaded CSV should be passed to process_file."""
        downloaded_path = Path("data/landing/sales_2026-10-24.csv")

        mock_download.return_value = downloaded_path
        mock_process.return_value = {
            "status": "PROCESSED",
            "row_count": 5,
            "errors": [],
            "quarantined_path": None,
            "file_hash": "test-hash",
        }

        result = run_ingestion.main()

        mock_download.assert_called_once_with(
            "sales_2026-10-24.csv"
        )
        mock_process.assert_called_once_with(
            downloaded_path,
            loader=run_ingestion.load_csv_to_snowflake,
        )
        self.assertEqual(result["status"], "PROCESSED")
        self.assertEqual(result["row_count"], 5)

    @patch("src.run_ingestion.process_file")
    @patch("src.run_ingestion.download_from_sftp")
    def test_download_failure_stops_ingestion(
        self,
        mock_download,
        mock_process,
    ):
        """Ingestion must not start if the download fails."""
        mock_download.side_effect = OSError("SFTP unavailable")

        with self.assertRaisesRegex(OSError, "SFTP unavailable"):
            run_ingestion.main()

        mock_process.assert_not_called()


    def test_failed_ingestion_and_corrected_retry_update_audit(self):
        """A rejected file and its successful retry get separate audit outcomes."""

        invalid_result = {
            "status": "REJECTED",
            "row_count": 1,
            "errors": ["Missing required product_category column."],
            "quarantined_path": "data/quarantine/sales.csv",
            "file_hash": "original-hash",
        }

        corrected_result = {
            "status": "PROCESSED",
            "row_count": 1,
            "errors": [],
            "quarantined_path": None,
            "file_hash": "corrected-hash",
        }

        with (
            patch.object(
                run_ingestion,
                "create_audit_record",
                side_effect=["attempt-invalid", "attempt-corrected"],
            ) as mock_create_audit,
            patch.object(
                run_ingestion,
                "download_from_sftp",
                return_value=Path("data/landing/sales_2026-10-24.csv"),
            ),
            patch.object(
                run_ingestion,
                "process_file",
                side_effect=[invalid_result, corrected_result],
            ) as mock_process,
            patch.object(
                run_ingestion,
                "mark_audit_failed",
            ) as mock_mark_failed,
            patch.object(
                run_ingestion,
                "mark_audit_success",
            ) as mock_mark_success,
        ):

            # First attempt: invalid CSV.
            first_result = run_ingestion.main()

            self.assertEqual(first_result["status"], "REJECTED")

            mock_mark_failed.assert_called_once_with(
                "attempt-invalid",
                "Missing required product_category column.",
            )

            # Second attempt: corrected CSV.
            second_result = run_ingestion.main()

            self.assertEqual(second_result["status"], "PROCESSED")

            mock_mark_success.assert_called_once_with(
                "attempt-corrected",
                1,
            )

            # Each attempt must receive its own audit record.
            self.assertEqual(mock_create_audit.call_count, 2)

            # Both attempts must reach the ingestion workflow.
            self.assertEqual(mock_process.call_count, 2)



if __name__ == "__main__":
    unittest.main()