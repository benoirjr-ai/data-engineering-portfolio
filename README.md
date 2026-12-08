# Data Engineering Portfolio

Finished, documented data engineering projects. Each folder has its own README with setup and run instructions.

| Project | What it does | Stack |
|---|---|---|
| [payment-api-ingestion-pipeline](payment-api-ingestion-pipeline/) | Incremental, idempotent ingestion of payment events into a Bronze layer, with a PostgreSQL control plane, dead-letter queue, local fake provider and 190 tests | Python, PostgreSQL, Docker, pytest |

| Project | What it does | Stack |
|---|---|---|
| [retail-sftp-snowflake](retail-sftp-snowflake/) | SFTP-to-Snowflake ingestion with SHA-256 file fingerprinting, validation and quarantine, idempotent MERGE loads, audit logging and Airflow orchestration (Snowflake path verified on a trial account) | Python, Snowflake, SFTP, Docker, Airflow |

Older practice exercises are in [data-engineering-projects](https://github.com/benoirjr-ai/data-engineering-projects).
