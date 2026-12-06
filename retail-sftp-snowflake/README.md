# Retail SFTP-to-Snowflake Data Pipeline

## Overview

A Python-based retail data ingestion pipeline that securely retrieves CSV sales files from an SFTP server, validates their contents, tracks processing status, and loads trusted records into Snowflake.

The project demonstrates practical data engineering concepts, including:

- SFTP-based file ingestion
- SHA-256 file fingerprinting
- Schema and business-rule validation
- Invalid-file quarantine
- SQLite-based ingestion tracking
- Snowflake staging and MERGE operations
- Transaction conflict detection
- Ingestion audit logging
- Idempotent file processing
- Apache Airflow orchestration
- Automated testing with Python `unittest`

The project uses fictional retail transaction data and locally hosted infrastructure for development and portfolio demonstration.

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
5. New files undergo schema, field, type, and business-rule validation.
6. Invalid files are moved to quarantine with an associated error report.
7. Valid records are loaded into a Snowflake staging table.
8. The loader checks existing transaction identifiers and detects conflicting records.
9. Snowflake MERGE inserts new transactions without silently overwriting conflicting existing data.
10. The ingestion audit table records the processing outcome.

## Key Features

| Feature | Description |
|---|---|
| SFTP ingestion | Downloads retail CSV files using Paramiko. |
| Containerized SFTP | Runs a local SFTP server through Docker Compose. |
| File fingerprinting | Uses SHA-256 to identify files by content. |
| Data validation | Checks CSV structure, required values, data types, and business rules. |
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
| Python | Pipeline implementation |
| Paramiko | SFTP connectivity |
| Docker Compose | Local infrastructure |
| Apache Airflow | Workflow orchestration |
| SQLite | Local file-processing registry |
| Snowflake | Data staging and storage |
| Snowflake Connector for Python | Snowflake connectivity |
| Pandas / Python CSV processing | Data processing where applicable |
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
│   └── known_hosts*             # Local SSH configuration; ignored by Git
│
├── data/
│   ├── outbound/                # Local files prepared for SFTP upload
│   ├── sftp/                    # SFTP server upload directory
│   ├── landing/                 # Downloaded files
│   ├── quarantine/              # Invalid files and reports
│   └── processed/               # Runtime artifacts
│
├── src/
│   ├── audit_logger.py
│   ├── file_fingerprint.py
│   ├── file_naming.py
│   ├── file_registry.py
│   ├── file_validator.py
│   ├── generate_sample.py
│   ├── ingestion.py
│   ├── quarantine.py
│   ├── run_ingestion.py
│   ├── sftp_download.py
│   ├── snowflake_connection.py
│   └── snowflake_loader.py
│
├── tests/
│   ├── test_audit_logger.py
│   ├── test_file_fingerprint.py
│   ├── test_file_naming.py
│   ├── test_file_registry.py
│   ├── test_file_validator.py
│   ├── test_ingestion.py
│   ├── test_quarantine.py
│   ├── test_run_ingestion.py
│   └── test_sftp_download.py
│
├── .env.example
├── .gitignore
├── docker-compose.yaml
├── Dockerfile
├── pyproject.toml
├── uv.lock
└── README.md
```

Runtime directories and local configuration files may be generated during execution and are excluded from version control.

## Getting Started

### 1. Prerequisites

Install:

- Python compatible with the project's `pyproject.toml`
- uv
- Docker Desktop with Docker Compose
- A Snowflake account with appropriate permissions

### 2. Clone the repository

```powershell
git clone https://github.com/benoirjr-ai/data-engineering-projects.git

cd data-engineering/retail-sftp-snowflake
```

### 3. Install dependencies

```powershell
uv sync
```

This installs dependencies using the project configuration and lockfile.

### 4. Configure environment variables

Create a local `.env` file based on `.env.example`.

Required configuration:

```dotenv
# SFTP
SFTP_PASSWORD=your_local_sftp_password

# Snowflake
SNOWFLAKE_ACCOUNT=your_account
SNOWFLAKE_USER=your_username
SNOWFLAKE_PASSWORD=your_password
SNOWFLAKE_WAREHOUSE=your_warehouse
SNOWFLAKE_DATABASE=RETAIL_DB
SNOWFLAKE_SCHEMA=RAW
SNOWFLAKE_ROLE=your_role
```

Replace the placeholder values with your own configuration.

The application uses `python-dotenv` to load local environment variables. Docker Compose also uses environment variables for service configuration.

**Never commit `.env` or actual credentials to GitHub.**

### 5. Start the infrastructure

Validate the Docker Compose configuration:

```powershell
docker compose config --quiet
```

Start the services:

```powershell
docker compose up -d
```

Check service status:

```powershell
docker compose ps
```

The local SFTP server is exposed on:

```text
127.0.0.1:2222
```

Airflow's web interface is exposed on:

```text
http://localhost:8080
```

### 6. Prepare and upload a CSV file

The project separates locally prepared files from the SFTP server's upload directory.

Use `data/outbound/` for local files that will be uploaded to SFTP.

Do not use `data/sftp/` as the source of an upload to the same remote directory. It is mounted directly into the SFTP container, and copying a file onto itself can truncate it.

Upload the CSV through an SFTP client using the configured credentials.

### 7. Generate sample data

To generate sample transactions:

```powershell
uv run python -m src.generate_sample
```

Review the generated file and its output location before uploading it.

### 8. Run the ingestion workflow

The runner supports the configured default filename:

```powershell
uv run python -m src.run_ingestion
```

A specific filename can also be supplied:

```powershell
uv run python -m src.run_ingestion sales_2026-11-01.csv
```

Review the output for:

- Processing status
- Number of rows loaded
- File fingerprint
- Audit attempt identifier

A successful result is reported as `PROCESSED`. Previously processed files are reported as `SKIPPED`.

### 9. Run automated tests

Execute the complete test suite:

```powershell
uv run python -m unittest discover -s tests -v
```

The project has successfully completed a test run with **50 passing tests**.

The suite covers file fingerprinting, registry behavior, validation, quarantine, SFTP operations, audit logging, and ingestion orchestration.

Unit tests use mocks where appropriate. Live integration verification is documented separately below.

## Airflow Orchestration

The project includes an Airflow DAG:

```text
retail_daily_ingestion
```

The DAG contains the ingestion task:

```text
ingest_daily_sales
```

Airflow manages the scheduled execution of the ingestion workflow.

Useful commands:

```powershell
docker compose exec airflow-scheduler airflow dags list
```

```powershell
docker compose exec airflow-scheduler airflow tasks list retail_daily_ingestion
```

Airflow's web interface:

```text
http://localhost:8080
```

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

The staging and target tables use explicit column mapping to ensure that CSV field order is correctly translated into the Snowflake table schema.

Required Snowflake objects and permissions must be configured before live ingestion.

## CSV Data Schema

The expected CSV header is:

```text
transaction_id,
sale_date,
product_id,
product_category,
store_id,
quantity,
unit_price,
discount_amount,
sales_amount
```

The expected business calculation is:

```text
sales_amount = quantity * unit_price - discount_amount
```

The validation layer checks the expected schema, required values, transaction identifiers, dates, numeric values, and sales calculation.

## Testing and Live Verification

The project has been tested through automated unit tests and live local infrastructure.

### Verified results

| Test | Result |
|---|---|
| Automated unit tests | 50 passed |
| Invalid CSV schema | Rejected |
| Empty CSV file | Rejected |
| Invalid file handling | Quarantined with error report |
| SFTP file download | Verified |
| Snowflake ingestion | Successful |
| Snowflake column mapping | All nine transaction columns verified |
| File idempotency | Second ingestion returned `SKIPPED` |
| Duplicate transaction check | Exactly one target record remained |

### Live Snowflake verification

A test transaction was successfully loaded into:

```text
RETAIL_DB.RAW.SALES_RAW
```

The resulting record was verified with the expected values for transaction ID, date, store, product, category, quantity, unit price, discount, and sales amount.

Reprocessing the same file returned `SKIPPED`, and the target table still contained exactly one matching transaction.

## Reliability and Design Considerations

- SHA-256 fingerprints identify files by content.
- The SQLite registry records processing status and supports file-level idempotency.
- Invalid input is quarantined rather than silently accepted.
- Snowflake staging separates incoming data from the target table.
- Explicit COPY column mapping prevents incorrect positional loading.
- Transaction conflict checks help protect existing records.
- Snowflake audit logging records processing outcomes.

The SQLite registry is local to the running environment. A production deployment with multiple workers would benefit from centralized state management.

## Security Considerations

- Credentials are supplied through environment variables.
- Local `.env` files are excluded from version control.
- SSH host configuration is machine-specific and excluded from the repository.
- The local SFTP service binds to loopback for development.
- Local registry databases, landing files, and quarantine artifacts are excluded from version control.
- Production deployments should use secure secret management, verified host keys, least-privilege access, and appropriate network restrictions.

## Future Improvements

Potential extensions include:

- CI/CD integration and automated quality checks.
- Centralized ingestion state for distributed deployments.
- Enhanced operational monitoring and alerting.
- More comprehensive Snowflake integration testing.
- Configurable multi-file ingestion.
- Production deployment and infrastructure automation.
- Improved ingestion metrics and operational reporting.

## Disclaimer

This is an educational data engineering portfolio project using fictional retail sales data.

It demonstrates local SFTP ingestion, Python-based validation, file tracking, Snowflake loading, and Airflow orchestration. Production credentials and sensitive infrastructure configuration are not included.
