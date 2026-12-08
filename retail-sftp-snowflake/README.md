# Retail SFTP-to-Snowflake Data Pipeline

## Overview

A Python-based retail data ingestion pipeline that securely retrieves CSV sales files from an SFTP server, validates their contents, tracks processing status, and loads trusted records into Snowflake.

The project demonstrates practical data engineering concepts, including:

- SFTP-based file ingestion with host-key verification
- SHA-256 file fingerprinting
- Schema, column-order and business-rule validation
- Invalid-file quarantine
- SQLite-based ingestion tracking
- Snowflake staging and MERGE operations
- Transaction conflict detection
- Ingestion audit logging
- Idempotent file processing
- Apache Airflow orchestration
- Automated testing with Python `unittest`

The project uses fictional retail transaction data and locally hosted infrastructure for development and portfolio demonstration.

> **Snowflake note.** The Snowflake loading path was verified against a live Snowflake trial account during development. That trial has since expired, so the live path is not currently demonstrable. The automated tests use mocks and need no Snowflake account.

## Architecture

Apache Airflow orchestrates the scheduled ingestion workflow.

```mermaid
flowchart TD
    A[Retail Sales CSV] --> B[SFTP Server - Docker]
    B --> C[Python SFTP Downloader]
    C --> D[SHA-256 Fingerprinting]
    D --> E[SQLite File Registry]
    E --> F[CSV Schema and Data Validation]

    F -->|Invalid| G[Quarantine and Error Report]
    F -->|Valid| H[Snowflake Staging Table]

    H --> I[Transaction Conflict Detection]
    I --> J[Snowflake MERGE]
    J --> K[SALES_RAW]

    L[Apache Airflow] -. Orchestrates .-> C
    M[Audit Logger] --> N[INGESTION_AUDIT]
    C -. Audit status .-> M
    F -. Audit status .-> M
    J -. Audit status .-> M
```

### Processing workflow

1. Airflow triggers the scheduled ingestion workflow.
2. Python connects to the SFTP server and downloads the requested CSV file.
3. The pipeline calculates a SHA-256 fingerprint to identify the file by content.
4. The SQLite registry checks whether the file has already been successfully processed.
5. New files undergo schema, column-order, field, type, and business-rule validation.
6. Invalid files are moved to quarantine with an associated error report.
7. Valid records are loaded into a Snowflake staging table.
8. The loader checks existing transaction identifiers and detects conflicting records.
9. Snowflake MERGE inserts new transactions without silently overwriting conflicting existing data.
10. The ingestion audit table records the processing outcome.

## Key Features

| Feature | Description |
|---|---|
| SFTP ingestion | Downloads retail CSV files using Paramiko. |
| Host-key verification | Rejects unknown SSH servers; trusted keys come from a local `known_hosts` file. |
| Containerized SFTP | Runs a local SFTP server through Docker Compose. |
| File fingerprinting | Uses SHA-256 to identify files by content. |
| Data validation | Checks CSV structure, column order, required values, data types, and business rules. |
| Quarantine handling | Separates invalid files and generates error reports. |
| Ingestion registry | Uses SQLite to track file-processing status. |
| Snowflake integration | Loads validated data through staging before merging into the target table. |
| Conflict detection | Identifies conflicting transaction records. |
| Idempotency | Skips previously processed files and prevents duplicate transaction insertion during normal ingestion. |
| Audit logging | Records ingestion attempts and their outcomes in Snowflake. |
| Workflow orchestration | Uses Apache Airflow to schedule and manage ingestion. |
| Automated testing | Uses Python's built-in unittest framework. |

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Pipeline implementation (standard `csv` module for parsing) |
| Paramiko | SFTP connectivity |
| Docker Compose | Local infrastructure |
| Apache Airflow | Workflow orchestration |
| SQLite | Local file-processing registry |
| Snowflake | Data staging and storage |
| Snowflake Connector for Python | Snowflake connectivity |
| python-dotenv | Environment configuration |
| uv | Dependency and environment management |
| unittest | Automated testing |

## Project Structure

```text
retail-sftp-snowflake/
│
├── airflow/
│   └── dags/
│       └── retail_daily_ingestion.py
│
├── config/
│   └── known_hosts              # Local SSH host keys; created by you, ignored by Git
├── sql/
│   └── setup.sql                # Creates the Snowflake objects (untested; see file header)
│
│
├── data/
│   ├── sftp/                    # SFTP server upload directory (sample files included)
│   ├── test/                    # CSV fixtures for valid and invalid cases
│   ├── landing/                 # Downloaded files (generated, ignored by Git)
│   ├── quarantine/              # Invalid files and reports (generated, ignored by Git)
│   └── processed/               # Runtime artifacts (generated, ignored by Git)
│
├── src/
│   ├── audit_logger.py
│   ├── check_snowflake_table.py # Manual check of the Snowflake target table
│   ├── file_fingerprint.py
│   ├── file_naming.py
│   ├── file_registry.py
│   ├── file_validator.py
│   ├── generate_sample.py
│   ├── ingestion.py
│   ├── quarantine.py
│   ├── run_ingestion.py
│   ├── schema.py                # Expected CSV columns and their order
│   ├── sftp_download.py
│   ├── snowflake_connection.py
│   ├── snowflake_loader.py
│   └── validation_models.py
│
├── tests/
│   ├── test_file_fingerprint.py
│   ├── test_file_naming.py
│   ├── test_file_registry.py
│   ├── test_file_validator.py
│   ├── test_ingestion.py
│   ├── test_quarantine.py
│   ├── test_run_ingestion.py
│   ├── test_sftp_download.py
│   ├── test_snowflake_loader.py
│   ├── test_validate_headers.py
│   ├── test_validate_row.py
│   └── test_validation_models.py
│
├── .env.example
├── .gitignore
├── docker-compose.yaml
├── Dockerfile
├── pyproject.toml
├── uv.lock
└── README.md
```

## Getting Started

### 1. Prerequisites

Install:

- Python 3.13 or newer
- uv
- Docker Desktop with Docker Compose
- OpenSSH client (for `ssh-keyscan`; included with current Windows, macOS and Linux)
- A Snowflake account with appropriate permissions (needed only for live ingestion; the unit tests do not need it)

### 2. Clone the repository

```powershell
git clone https://github.com/benoirjr-ai/data-engineering-portfolio.git
cd data-engineering-portfolio/retail-sftp-snowflake
```

### 3. Install dependencies

```powershell
uv sync
```

### 4. Run the unit tests

The tests use mocks, so they need no Snowflake account, SFTP server, `.env` file or `known_hosts` file:

```powershell
uv run python -m unittest discover -s tests -v
```

The suite has **52 tests**. It covers file fingerprinting, registry behavior, validation (including column order), quarantine, SFTP operations, the Snowflake column mapping, and ingestion orchestration.

### 5. Configure environment variables

Create a local `.env` file based on `.env.example`:

```dotenv
# SFTP
SFTP_PASSWORD=your_local_sftp_password

# Airflow PostgreSQL
AIRFLOW_DB_PASSWORD=your_airflow_database_password

# Airflow security
AIRFLOW_JWT_SECRET=replace_with_a_random_secret
AIRFLOW_API_SECRET_KEY=replace_with_another_random_secret

# Snowflake
SNOWFLAKE_ACCOUNT=your_account
SNOWFLAKE_USER=your_username
SNOWFLAKE_PASSWORD=your_password
SNOWFLAKE_WAREHOUSE=your_warehouse
SNOWFLAKE_DATABASE=RETAIL_DB
SNOWFLAKE_SCHEMA=RAW
SNOWFLAKE_ROLE=your_role

# Absolute path of this project on your computer (use forward slashes)
HOST_PROJECT_DIR=C:/path/to/retail-sftp-snowflake
```

Replace the placeholder values with your own configuration. The application uses `python-dotenv` to load them, and Docker Compose reads the same file.

**Never commit `.env` or actual credentials to GitHub.**

### 6. Start the infrastructure

```powershell
docker compose config --quiet
docker compose up -d
docker compose ps
```

The local SFTP server is exposed on `127.0.0.1:2222`, and Airflow's web interface on `http://localhost:8080`.

### 7. Trust the SFTP server's host key

The downloader refuses to connect to an unknown SSH server. Create `config/known_hosts` from the running SFTP container's key. The file needs one line for the host name you use from your machine and one for the container name used inside Docker:

```powershell
New-Item -ItemType Directory -Force config | Out-Null
$scan = ssh-keyscan -p 2222 -t ed25519 127.0.0.1 2>$null | Where-Object { $_ -notmatch '^#' }
$key  = ($scan -split ' ', 2)[1]
@("[127.0.0.1]:2222 $key", "sftp $key") | Out-File -Encoding ascii config/known_hosts
```

### 8. Choose the file to ingest

Sample files are already included in `data/sftp/`, which is the folder the SFTP server serves, so you can skip straight to the next step.

To create a fresh sample instead:

```powershell
uv run python -m src.generate_sample
```

This writes `data/raw/sales_2026-10-24.csv`. Copy it into `data/sftp/` to make it available to the SFTP server.

### 9. Run the ingestion workflow

The runner uses a default filename:

```powershell
uv run python -m src.run_ingestion
```

A specific filename can also be supplied:

```powershell
uv run python -m src.run_ingestion sales_2026-11-01.csv
```

Review the output for the processing status, the number of rows loaded, the file fingerprint, and the audit attempt identifier. A successful load is reported as `PROCESSED`, a previously processed file as `SKIPPED`, and an invalid file as `REJECTED`.

## Airflow Orchestration

The project includes an Airflow DAG, `retail_daily_ingestion`, with one task, `ingest_daily_sales`. The task runs the ingestion in a Docker container, so build the image first:

```powershell
docker build -t retail-sftp-snowflake:local .
```

Airflow 3 generates a random password for its `admin` user when the API server starts. Find it with:

```powershell
docker compose logs airflow-apiserver | Select-String -Pattern "password"
```

Then open `http://localhost:8080`. Useful commands:

```powershell
docker compose exec airflow-scheduler airflow dags list
docker compose exec airflow-scheduler airflow tasks list retail_daily_ingestion
```

The DAG mounts files from your machine into the ingestion container, using the `HOST_PROJECT_DIR` setting from your `.env`.

## Snowflake Objects

The pipeline uses the following Snowflake objects:

| Object | Name |
|---|---|
| Database | `RETAIL_DB` |
| Schema | `RAW` |
| Target table | `SALES_RAW` |
| Staging table | `SALES_STAGING` |
| File format | `RETAIL_CSV_FORMAT` |
| Named stage | `RETAIL_LOAD_STAGE` |
| Warehouse | `RETAIL_WH` |
| Audit table | `INGESTION_AUDIT` |

The staging and target tables use explicit column mapping, so the CSV column order is translated correctly into the Snowflake table schema. Create all of these objects with [`sql/setup.sql`](sql/setup.sql) before the first live run. The script was written from the code and has not been tested against a live account, because the Snowflake trial used during development has expired.

## CSV Data Schema

The CSV header must contain exactly these columns, **in this order**:

```text
transaction_id, sale_date, product_id, product_category, store_id,
quantity, unit_price, discount_amount, sales_amount
```

Files with missing, extra, duplicated or reordered columns are rejected. Order matters because the loader reads columns by position.

The expected business calculation is:

```text
sales_amount = quantity * unit_price - discount_amount
```

The validation layer also checks required values, transaction identifiers, dates and numeric values.

## Testing and Verification

### Automated tests

All 52 unit tests pass without any external service. A dedicated test checks that the loader's Snowflake column mapping matches the order defined in `schema.py`, which guards against loading values into the wrong columns.

### Live verification (Snowflake trial, since expired)

| Check | Result |
|---|---|
| Invalid CSV schema | Rejected |
| Empty CSV file | Rejected |
| Invalid file handling | Quarantined with error report |
| SFTP file download | Verified |
| Snowflake ingestion | Successful |
| File idempotency | Second ingestion returned `SKIPPED` |
| Duplicate transaction check | Exactly one target record remained |

These results were observed against a live Snowflake trial account and are recorded here for transparency. They cannot currently be reproduced without a Snowflake account.

## Reliability and Design Considerations

- SHA-256 fingerprints identify files by content.
- The SQLite registry records processing status and supports file-level idempotency.
- Invalid input is quarantined rather than silently accepted.
- Column order is validated, because the loader maps columns by position.
- Snowflake staging separates incoming data from the target table.
- Explicit COPY column mapping prevents incorrect positional loading.
- Transaction conflict checks help protect existing records, and the merge runs in a transaction that is rolled back on error.
- Snowflake audit logging records processing outcomes.

The SQLite registry is local to the running environment. A production deployment with multiple workers would benefit from centralized state management.

## Security Considerations

- Credentials are supplied through environment variables.
- Local `.env` files are excluded from version control.
- The SFTP client verifies host keys and rejects unknown servers.
- SSH host configuration is machine-specific and excluded from the repository.
- The local SFTP service and the Airflow API server bind to loopback for development.
- Local registry databases, landing files, and quarantine artifacts are excluded from version control.
- The Airflow containers mount the Docker socket so the DAG can start the ingestion container. This is acceptable for local development but would not be used in production.
- Production deployments should use secure secret management, verified host keys, least-privilege access, and appropriate network restrictions.

## Future Improvements

- CI/CD integration and automated quality checks.
- Centralized ingestion state for distributed deployments.
- Enhanced operational monitoring and alerting.
- Snowflake integration tests that run against a real account.
- Configurable multi-file ingestion.
- Production deployment and infrastructure automation.

## Disclaimer

This is an educational data engineering portfolio project using fictional retail sales data.

It demonstrates local SFTP ingestion, Python-based validation, file tracking, Snowflake loading, and Airflow orchestration. Production credentials and sensitive infrastructure configuration are not included.