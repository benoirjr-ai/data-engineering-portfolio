"""Tests for the Snowflake loader's SQL, using a mocked connection."""

import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src import snowflake_loader
from src.schema import EXPECTED_COLUMNS


class SnowflakeColumnMappingTests(unittest.TestCase):

    def test_copy_maps_each_csv_position_to_the_matching_column(self):
        """CSV column N must be loaded into the Snowflake column of the same name."""

        with tempfile.TemporaryDirectory() as temp_dir:
            csv_path = Path(temp_dir) / "sales_2026-01-01.csv"
            csv_path.write_text(
                ",".join(EXPECTED_COLUMNS) + "\n",
                encoding="utf-8",
            )

            cursor = MagicMock()
            cursor.__enter__.return_value = cursor
            cursor.fetchall.side_effect = [
                [("file.csv", "UPLOADED")],       # PUT
                [("file.csv", "LOADED", 1, 1)],   # COPY INTO
                [(1,)],                           # MERGE
            ]
            cursor.fetchone.return_value = (0,)   # no conflicts

            connection = MagicMock()
            connection.cursor.return_value = cursor

            with patch.object(
                snowflake_loader,
                "get_snowflake_connection",
                return_value=connection,
            ):
                snowflake_loader.load_csv_to_snowflake(csv_path)

        copy_sql = next(
            call.args[0]
            for call in cursor.execute.call_args_list
            if "COPY INTO" in call.args[0]
        )

        target_columns = [
            column.strip()
            for column in re.search(
                r"COPY INTO \S+ \((.*?)\)\s*FROM", copy_sql, re.S
            ).group(1).split(",")
        ]
        csv_positions = [int(n) for n in re.findall(r"\$(\d+)::", copy_sql)]

        for column, position in zip(target_columns, csv_positions):
            self.assertEqual(
                EXPECTED_COLUMNS[position - 1].upper(),
                column,
                f"{column} is loaded from CSV column ${position}, but the "
                f"schema says column {position} is "
                f"{EXPECTED_COLUMNS[position - 1]}.",
            )


if __name__ == "__main__":
    unittest.main()