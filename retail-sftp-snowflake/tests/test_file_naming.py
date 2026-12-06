
"""Tests for daily sales filename generation."""

import unittest
from datetime import date

from src.file_naming import daily_sales_filename


class TestDailySalesFilename(unittest.TestCase):
    def test_generates_filename_for_processing_date(self):
        result = daily_sales_filename(date(2026, 10, 28))

        self.assertEqual(result, "sales_2026-10-28.csv")

    def test_generates_filename_for_another_date(self):
        result = daily_sales_filename(date(2026, 1, 5))

        self.assertEqual(result, "sales_2026-01-05.csv")


if __name__ == "__main__":
    unittest.main()
