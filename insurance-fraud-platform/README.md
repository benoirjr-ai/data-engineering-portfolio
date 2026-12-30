# Insurance Fraud Detection Data Platform

A local, end-to-end streaming data platform for insurance claims. Synthetic claims flow through Kafka, are validated and deduplicated, enriched with Spark, stored as Parquet, loaded into DuckDB, modelled with dbt and explored in a Streamlit dashboard.

The risk score is an **analytical demonstration**, not a fraud decision system. The data is synthetic.

## Pipeline

```text
Claim generator (Faker)
        |
        v
  Kafka: insurance.claims
        |
        v
Consumer: validation + duplicate check
        |
   +----+---------------------+
   |                          |
 valid                invalid / duplicate
   |                          |
   v                          v
insurance.claims.validated   insurance.claims.dlq
   |
   v
Spark Structured Streaming (Docker)  ->  Parquet (output/enriched_claims)
   |
   v
DuckDB warehouse  ->  dbt models + tests  ->  CLI report / Streamlit dashboard
```

## What this project demonstrates

- **Reliable consumption.** Offsets are committed manually, only after a claim has been delivered to its output topic (validated or DLQ). A failed delivery is not committed and is retried.
- **Poison-message handling.** Undecodable bytes, non-JSON payloads and wrongly typed fields go to the dead-letter queue instead of crashing the consumer.
- **Verified delivery.** In a controlled run of 1,000 claims: validated +917, DLQ +83, total 1,000, consumer lag 0.
- **Streaming enrichment.** Spark adds claim-amount band, incident age, reporting delay and risk indicators. A run read all 1,813 retained validated messages and wrote 1,813 Parquet rows with 1,813 distinct claim IDs.
- **Data-quality gates in dbt.** 42 dbt checks, including a regression test that fails if the scoring rules stop separating customers (all customers in one risk level). dbt then skips every downstream model.

## Tech stack

Python 3.13, Apache Kafka (KRaft, single node), confluent-kafka, Apache Spark 3.5.8 (PySpark Structured Streaming, run in Docker), Parquet, DuckDB, dbt (dbt-duckdb), Streamlit, Docker Compose, uv, pytest.

## Project structure

```text
insurance-fraud-platform/
├── producer/
│   ├── claim_generator.py     synthetic claim generation
│   ├── producer.py            publishes claims to Kafka
│   ├── create_topics.py       creates the three topics (idempotent)
│   ├── consumer.py            validate, deduplicate, route, commit offsets
│   ├── dlq_consumer.py        prints rejected claims from the DLQ (inspection tool)
│   ├── validator.py           claim validation rules
│   ├── duplicate_checker.py   in-memory duplicate detection
│   └── logging_config.py
├── spark/
│   ├── docker_kafka_stream.py streaming job: Kafka -> enrichment -> Parquet
│   ├── claims_analytics.py    batch analytics over the Parquet output
│   ├── validate_parquet.py    checks the Parquet output
│   ├── read_parquet.py        inspection utility
│   └── test_spark.py          local Spark smoke test (needs Java installed)
├── warehouse/
│   ├── load_claims.py         Parquet -> DuckDB
│   ├── dashboard_report.py    CLI analytics report
│   ├── queries.sql
│   └── run_queries.py
├── insurance_analytics/       dbt project (staging, marts, tests, profiles.yml)
├── dashboard/app.py           Streamlit dashboard
├── tools/
│   ├── topic_offsets.py       start/end/retained offsets per topic
│   ├── count_parquet.py       rows vs distinct claims in the Parquet output
│   └── score_distribution.py  distribution of the risk-score inputs
├── tests/
│   ├── unit/                  fast tests, no Kafka needed
│   └── integration/           need the Docker stack and topics
├── docs/                      architecture diagram
├── docker-compose.yml
├── pyproject.toml
└── uv.lock
```

## Running the project

Commands are for **PowerShell**. Run them from the project root unless noted.

**Prerequisites:** Docker Desktop, Python 3.13+, uv, Git. Java is *not* required, because Spark runs inside Docker.

### 1. Install and start Kafka

```powershell
uv sync
docker compose up -d
uv run python -m producer.create_topics
```

`create_topics` creates `insurance.claims`, `insurance.claims.validated` and `insurance.claims.dlq`, and is safe to run again.

### 2. Run the consumer, then the producer

Terminal 1:

```powershell
uv run python -m producer.consumer
```

Terminal 2:

```powershell
uv run python -m producer.producer --claims 100 --interval 0
```

### 3. Check offsets and lag

```powershell
uv run python tools/topic_offsets.py
docker exec insurance_kafka kafka-consumer-groups --bootstrap-server kafka:29092 --describe --group insurance-claims-consumer
```

`LAG` should be 0 once the consumer has caught up. Kafka keeps messages for 24 hours (`KAFKA_LOG_RETENTION_HOURS`), so the *end* offset only grows while the *retained* count (end minus start) can shrink.

### 4. Run the Spark streaming job

```powershell
docker run --rm `
  --network fraud-detection-pipeline_default `
  -e PYTHONPATH=/opt/spark-apps `
  -v "${PWD}:/opt/spark-apps" `
  spark:3.5.8-scala2.12-java11-ubuntu `
  /opt/spark/bin/spark-submit `
  --master "local[2]" `
  --packages org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.8 `
  /opt/spark-apps/spark/docker_kafka_stream.py
```

This is a streaming job and does not stop by itself. Wait until the log says `Spark streaming query started successfully.`, give it a minute to catch up, then press Ctrl+C. It writes Parquet to `output/enriched_claims/` and keeps its checkpoint in `checkpoints/`, so a restart resumes instead of re-reading everything. Both folders are git-ignored.

Check the result:

```powershell
uv run python tools/count_parquet.py
```

`rows` should equal `distinct_claims`, and should match the `retained` count of `insurance.claims.validated` from `topic_offsets.py`.

### 5. Load the warehouse and run dbt

```powershell
uv run python -m warehouse.load_claims
cd insurance_analytics
uv run dbt debug
uv run dbt build
cd ..
```

`insurance_analytics/profiles.yml` points dbt at `warehouse/insurance_analytics.duckdb`.

### 6. Report and dashboard

```powershell
uv run python -m warehouse.dashboard_report
uv run streamlit run dashboard/app.py
```

## Verified results

From a local run of this pipeline on synthetic data:

| Stage | Result |
|---|---|
| Consumer routing (1,000 claims) | 917 validated + 83 DLQ = 1,000, lag 0 |
| Spark output | 1,813 rows, 1,813 distinct claims (= retained validated messages) |
| Warehouse | 40 customers, 1,813 claims, 23,364,985.56 total claim value |
| Risk levels | 4 HIGH, 8 MEDIUM, 28 LOW |
| dbt | 42 tests and models, 0 errors |
| pytest (default run) | 32 unit tests passed |

## Risk scoring

The score runs from 0 to 10 and is built from **rates** rather than raw counts, so a customer is not flagged just for having many claims:

| Rule | Points |
|---|---|
| high-value claims / claims >= 0.50 | +3 |
| risk indicators / claims >= 1.35 | +3 |
| claims in the last 7 days / claims >= 0.25 | +2 |
| claim count >= 50 | +2 |

Levels: LOW 0-2, MEDIUM 3-5, HIGH 6-10.

An earlier version used absolute thresholds (for example `claim_count >= 5`). Those were tuned for about 4 claims per customer. With about 45 claims per customer, all 40 customers scored HIGH while the dbt tests still passed. The rules were rewritten around rates after looking at the actual distributions (`tools/score_distribution.py`), and a dbt test now fails if the levels collapse.

The thresholds are calibrated to this synthetic data. The generator draws claims uniformly at random, so there are no real fraud patterns in it. A real dataset would need re-calibration, ideally with percentile-based cutoffs.

## Testing

```powershell
uv run pytest                  # unit tests only (default)
uv run pytest -m integration   # integration tests: need Docker stack and topics
```

Integration tests are marked automatically and excluded from the default run, so `uv run pytest` works without Kafka. Unit tests mock Kafka, so they run in well under a second.

Unit tests cover validation rules, duplicate detection, routing to validated/DLQ, failed-delivery retry, poison messages, topic creation and manual offset commits.

## Known limitations

- **At-least-once delivery.** The consumer commits offsets after delivery. A crash between delivering a claim and committing its offset can deliver that claim twice.
- **Duplicate detection is in memory.** It is lost on restart and grows without bound. A durable version would keep claim IDs in a store such as Redis or a database table with a retention policy.
- **Single-node Kafka**, 24-hour retention, no authentication. This is a local development setup.
- **Generator customers change on every run.** The 20-customer pool is created with new IDs each time the generator starts, so repeated runs accumulate customers.
- **Spark runs only in Docker.** `spark/test_spark.py` is a local smoke test and requires Java.
- **Settings are hardcoded** (broker addresses, topic names, paths) rather than read from environment variables.

## Possible AWS mapping

| Local | AWS |
|---|---|
| Kafka | Amazon MSK |
| Parquet files | Amazon S3 |
| PySpark | AWS Glue / EMR |
| DuckDB | Athena / Redshift |
| dbt | dbt on AWS |
| Docker | ECS / EKS |

This is a mapping idea, not something deployed or tested.