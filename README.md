# Data Engineering Portfolio

Finished, documented data engineering projects. Each folder has its own README with setup and run instructions.

| Project | What it does | Stack |
|---|---|---|
| [payment-api-ingestion-pipeline](payment-api-ingestion-pipeline/) | Incremental, idempotent ingestion of payment events into a Bronze layer, with a PostgreSQL control plane, dead-letter queue, local fake provider and 190 tests | Python, PostgreSQL, Docker, pytest |
| [retail-sftp-snowflake](retail-sftp-snowflake/) | SFTP-to-Snowflake ingestion with SHA-256 file fingerprinting, validation and quarantine, idempotent MERGE loads, audit logging and Airflow orchestration (Snowflake path verified on a trial account) | Python, Snowflake, SFTP, Docker, Airflow |
| [insurance-fraud-platform](insurance-fraud-platform/) | Local streaming platform for synthetic insurance claims: Kafka ingestion with validation, deduplication and a dead-letter queue, Spark enrichment, a DuckDB warehouse, dbt models with tests and a Streamlit dashboard | Python, Kafka, Spark, DuckDB, dbt, Docker, Streamlit |
| [hn-jobs-pipeline](hn-jobs-pipeline/) | Daily incremental pipeline that turns Hacker News "Who is hiring?" posts into job market data (skills, salaries, remote share), with a raw layer, pydantic validation, a rejects table, parse-rate monitoring, CI and a [live Streamlit dashboard](https://hn-job-market-tracker.streamlit.app/) | Python, SQLite, httpx, BeautifulSoup, pydantic, GitHub Actions, Streamlit |

Older practice exercises are in [data-engineering-projects](https://github.com/benoirjr-ai/data-engineering-projects).
