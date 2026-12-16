"""Count the rows and distinct claims in the Spark Parquet output."""

import sys

import duckdb

PARQUET = sys.argv[1] if len(sys.argv) > 1 else "output/enriched_claims/*.parquet"

total, distinct = duckdb.sql(
    f"SELECT count(*), count(DISTINCT claim_id) FROM '{PARQUET}'"
).fetchone()

print(f"rows={total} distinct_claims={distinct}")

duplicates = duckdb.sql(
    f"""
    SELECT claim_id, count(*) AS copies
    FROM '{PARQUET}'
    GROUP BY claim_id
    HAVING count(*) > 1
    ORDER BY claim_id
    """
).fetchall()

for claim_id, copies in duplicates:
    print(f"duplicate: {claim_id} x{copies}")