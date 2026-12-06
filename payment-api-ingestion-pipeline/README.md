# Payment API Ingestion Pipeline

A Python pipeline that incrementally ingests payment events from a paginated
provider API into a raw **Bronze** layer, using PostgreSQL as the control plane.

It is built around one goal: **safe reruns**. Crashes, retries, overlapping reads
and provider re-sends can never lose or duplicate data, and an event whose
contents change unexpectedly is quarantined instead of silently overwritten.

## Contents

- [How it works](#how-it-works)
- [Guarantees](#guarantees)
- [Data model](#data-model)
- [Storage layout](#storage-layout)
- [Project layout](#project-layout)
- [Configuration](#configuration)
- [Setup](#setup)
- [Run it](#run-it)
- [Tests](#tests)
- [Design decisions](#design-decisions)
- [Troubleshooting](#troubleshooting)
- [Status and limitations](#status-and-limitations)

## How it works

```
Provider API --> PaymentAPIClient --> IngestionPipeline --> IngestionService --> Bronze (raw files)
                                              |                    |
                                              |                    +--> DLQ (changed payloads)
                                              v
                                    IngestionCoordinator
                                              |
                       runs / checkpoints / ingested_events (PostgreSQL)
```

One run, for one account:

1. **Start a run.** A row is created in `control.ingestion_runs` with status `RUNNING`,
   and the account's checkpoint row is ensured.
2. **Choose the window.** The checkpoint `(last_updated_at, last_event_id)` minus a
   24-hour overlap becomes `updated_since`. No checkpoint means a full load.
   It is computed once, before reading starts.
3. **Stream events.** The API client paginates, sends the same `updated_since` on
   every page, validates each event, and retries 429 and 5xx responses with
   exponential backoff (honouring `Retry-After`). 401 and other 4xx responses are
   not retried.
4. **Persist each event.** The raw payload goes to Bronze (deterministic JSON,
   SHA-256 hash, atomic write that never overwrites). The event is then registered
   in `control.ingested_events` and the checkpoint advances.
5. **Finish.** The run becomes `SUCCEEDED`, or `FAILED` with counters and the error.

The 24-hour overlap deliberately re-reads data. That is safe only because every
repeat is recognised as a duplicate (see below).

## Guarantees

| Situation | Behaviour |
|---|---|
| Crash mid-run | Checkpoint stays at the last registered event; the next run resumes safely |
| Crash between Bronze write and registration | The identical payload is reused on rerun, then registered; nothing lost or duplicated |
| Provider re-sends or windows overlap | Same identity and same hash: counted as a duplicate, not stored twice |
| Same event, different payload | `PAYLOAD_CHANGED`: written to the DLQ, run marked `FAILED`, original left untouched |
| Many events share one timestamp | The checkpoint compares `(updated_at, event_id)`, so ties cannot cause skips |
| Provider repeats a page token | The client fails instead of looping forever |

The model is **at-least-once delivery plus idempotent writes**, which gives an
effectively-once result.

## Data model

All control-plane state lives in the `control` schema (see `migrations/`).

| Table | Purpose | Key points |
|---|---|---|
| `ingestion_runs` | One row per execution | `status` is `RUNNING`, `SUCCEEDED` or `FAILED`; constraints enforce that completed runs have `completed_at` and that `records_persisted <= records_fetched` |
| `ingestion_checkpoints` | High-water mark per account | Primary key `account_id`; `last_updated_at` and `last_event_id` are both set or both null; only moves forward |
| `ingested_events` | Registry of every event seen | Primary key `(account_id, event_id)`; stores `payload_hash` (SHA-256 hex) and `bronze_uri` |

## Storage layout

Both roots are configurable and git-ignored (`data/bronze/`, `data/dlq/`).

```
data/bronze/payments/id-<account>/id-<event>.json          raw event, one file per event
data/dlq/payments/id-<account>/id-<event>/<hash>.json      one record per conflicting payload
```

A DLQ record contains the run id, detection time, reason (`PAYLOAD_CHANGED`),
both payload hashes, and the full incoming payload.

## Project layout

```
main.py                          entry point (thin launcher)
docker-compose.yaml              PostgreSQL 16 for local development
migrations/                      SQL for the control-plane tables (001 to 004)
tools/fake_provider.py           local fake of the provider API for demos
src/payment_pipeline/
  cli.py                         argument parsing, wiring, exit codes
  config/                        typed, per-environment settings (API, PostgreSQL, Snowflake)
  control/                       PostgreSQL connection pool
  ingestion/
    api_client.py                HTTP, auth, retries, pagination
    api_models.py                Pydantic validation of provider events
    extraction_window.py         checkpoint -> updated_since
    coordinator.py               rules for runs, checkpoints and event registration
    ingestion_service.py         per-event persistence flow
    ingestion_runs.py            run repository (SQL)
    ingestion_checkpoints.py     checkpoint repository (SQL)
    ingested_events.py           event registry repository (SQL)
    pipeline.py                  orchestrates one full run
  storage/                       Bronze storage and dead-letter queue
  observability/ validation/ warehouse/    empty packages reserved for future work
airflow/  dbt/                   empty scaffolding for future work
tests/unit/                      mock-based tests
tests/integration/               tests against real PostgreSQL and the filesystem
```

## Configuration

Settings are read from **environment variables only**. A `.env` file is not read
automatically; load it with `uv run --env-file .env ...` or export the variables
yourself. `.env` is git-ignored; `.env.example` shows every variable.

`APP_ENV` selects the environment (`development`, `testing` or `production`),
which picks the variable prefix (`DEV`, `TEST` or `PROD`).

| Variable (development) | Purpose |
|---|---|
| `APP_ENV` | `development`, `testing` or `production` |
| `PAYMENT_API_DEV_BASE_URL` | Provider base URL (HTTPS is required in production) |
| `PAYMENT_API_DEV_TOKEN` | Bearer token |
| `PAYMENT_API_DEV_CONNECT_TIMEOUT_SECONDS`, `..._READ_TIMEOUT_SECONDS` | HTTP timeouts |
| `PAYMENT_API_DEV_MAX_RETRIES`, `..._BACKOFF_FACTOR` | Retry policy |
| `POSTGRES_DEV_HOST`, `_PORT`, `_DATABASE`, `_USERNAME`, `_PASSWORD` | PostgreSQL connection |
| `POSTGRES_DEV_MIN_POOL_SIZE`, `_MAX_POOL_SIZE`, `_POOL_TIMEOUT_SECONDS` | Connection pool |
| `SNOWFLAKE_DEV_*` | Validated at startup, but not used yet (loading is not built). Keep the placeholders from `.env.example`. |

## Setup

Requires Python 3.13, [uv](https://docs.astral.sh/uv/) and Docker.

```bash
uv sync
cp .env.example .env            # PowerShell: Copy-Item .env.example .env
# edit .env: set POSTGRES_DEV_PASSWORD and the provider URL
docker compose up -d            # starts PostgreSQL (reads .env for the password)
```

Apply the migrations in order (`001` to `004`).

PowerShell:

```powershell
Get-ChildItem migrations\*.sql | Sort-Object Name | ForEach-Object {
  Get-Content $_ -Raw | docker exec -i payment-postgres psql -U postgres -d payments -v ON_ERROR_STOP=1
}
```

bash:

```bash
for f in migrations/*.sql; do
  docker exec -i payment-postgres psql -U postgres -d payments -v ON_ERROR_STOP=1 < "$f"
done
```

Use your own `POSTGRES_DEV_USERNAME` and `POSTGRES_DEV_DATABASE` if they differ
from `postgres` and `payments`.

For local development, point the API at the fake provider in `.env`:

```
PAYMENT_API_DEV_BASE_URL=http://127.0.0.1:8000
```

## Run it

```bash
# terminal 1: fake provider with 250 events
uv run python tools/fake_provider.py --count 250

# terminal 2: ingest one account
uv run --env-file .env python main.py --account merchant_demo
```

Options: `--account` (required), `--bronze-dir` (default `data/bronze`),
`--dlq-dir` (default `data/dlq`).

Exit codes: `0` success, `1` ingestion failed, `2` configuration error. Code `1`
does not mean "safe to retry": a changed payload also exits with `1` and will fail
again until it is investigated.

### The fake provider

`tools/fake_provider.py` implements the contract the client expects:
`GET /v1/events` with `page_size`, `page_token` and `updated_since`, a bearer token,
results sorted by `(updated_at, event_id)`, an inclusive `updated_since` filter, and
second-precision timestamps. Two consecutive events share each timestamp to exercise
the checkpoint tie-breaker. Its page token is an offset into the filtered list, so
the same `updated_since` must be sent on every page.

### Demo scenarios

| Scenario | Provider command | Expected result |
|---|---|---|
| Initial load | `--count 250` | `fetched=250 persisted=250 duplicates=0` |
| Rerun (overlap) | same | `fetched=250 persisted=0 duplicates=250` |
| New events arrive | `--count 300` | `fetched=300 persisted=50 duplicates=250` |
| Payload changed | `--count 300 --mutate evt_00010` | run `FAILED` (10 fetched, 0 persisted), DLQ record written, checkpoint unchanged, exit code `1` |

### Inspect the database

```bash
docker exec payment-postgres psql -U postgres -d payments -c "SELECT status, records_fetched, records_persisted, error_message FROM control.ingestion_runs WHERE account_id = 'merchant_demo' ORDER BY started_at;"
docker exec payment-postgres psql -U postgres -d payments -c "SELECT last_updated_at, last_event_id FROM control.ingestion_checkpoints WHERE account_id = 'merchant_demo';"
docker exec payment-postgres psql -U postgres -d payments -c "SELECT COUNT(*) FROM control.ingested_events WHERE account_id = 'merchant_demo';"
```

## Tests

```bash
uv run --env-file .env pytest -q
```

- **Unit tests** (no database or network): API client retries and pagination,
  validation, Bronze storage, configuration, the extraction window, the coordinator,
  the ingestion service, the orchestrator and the CLI.
- **Integration tests** (real PostgreSQL and filesystem; Docker must be running):
  repositories and constraints, coordinator flows, and the full pipeline against a
  fake provider: initial load, overlap rerun, and crash-then-recover.

Without the PostgreSQL variables loaded, the integration tests fail at setup with
configuration validation errors; the unit tests still pass.

## Design decisions

- **PostgreSQL as the control plane.** The workload is small, transactional state.
  The database itself enforces idempotency (primary key on `(account_id, event_id)`)
  and the checkpoint advances in one atomic, forward-only statement. Raw payloads
  stay in Bronze; PostgreSQL stores their hashes and locations.
- **Identity plus payload hash.** An event ID alone cannot distinguish "the same
  event again" from "the event changed". The hash can.
- **Compound checkpoint.** The provider's timestamps are second-precise, so many
  events can tie. `(updated_at, event_id)` prevents skips.
- **Overlap window.** Late or re-sent events can appear behind the checkpoint. The
  window re-reads a day of data, flooring the start to the second so the boundary
  only ever moves earlier. The window length is a judgment call that should be
  tuned from measured lateness.
- **Fail closed.** A changed payload stops the run. For payment data, integrity is
  preferred over availability.
- **No parallelism yet.** Parallel workers would need locking to keep checkpoint
  ordering safe.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `Configuration error: Missing environment ... APP_ENV` | Variables are not loaded. Use `uv run --env-file .env ...` |
| Integration tests error with `5 validation errors for Postgres...` | PostgreSQL variables are not loaded. Run `uv run --env-file .env pytest -q` |
| `Failed to resolve 'api.example.com'` | `PAYMENT_API_DEV_BASE_URL` still holds the placeholder. Set it to the fake provider URL |
| A variable in `.env` has no effect | A variable already set in your shell wins over `uv --env-file`. Check `Get-ChildItem Env:` |
| `docker exec` says the container is missing | Run `docker ps` to see the actual container name |

## Status and limitations

Built and tested: API client, validation, Bronze storage, DLQ, control plane,
incremental extraction with overlap, orchestration, CLI, local fake provider.

Not built yet:

- Loading to Snowflake, dbt models and Airflow scheduling. Only configuration and
  empty folders exist.
- Protection against two concurrent runs for one account. Data integrity should
  hold, because writes are idempotent and the checkpoint only moves forward, but two
  runs would duplicate work and API calls. A per-account PostgreSQL advisory lock
  is the planned fix.
- Recovery of runs left `RUNNING` after a hard kill. Failures that raise exceptions
  are marked `FAILED`; a killed process is not.
- Metrics and structured logging.
- Throughput testing. Runs so far use a few hundred events, and each event is
  committed individually.