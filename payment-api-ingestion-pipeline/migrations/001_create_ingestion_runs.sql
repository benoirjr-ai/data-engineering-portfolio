CREATE SCHEMA IF NOT EXISTS control;

CREATE TABLE Control.ingestion_runs (
    run_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    status TEXT NOT NULL DEFAULT 'RUNNING',

    started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    completed_at TIMESTAMPTZ,

    records_fetched BIGINT NOT NULL DEFAULT 0,

    records_persisted BIGINT NOT NULL DEFAULT 0,

    error_message TEXT,

    CONSTRAINT chk_ingestion_runs_status
        CHECK (status IN ('RUNNING', 'SUCCEEDED', 'FAILED')),

    CONSTRAINT chk_ingestion_runs_completion CHECK (
        (status = 'RUNNING' AND completed_at IS NULL) OR
        (status IN ('SUCCEEDED', 'FAILED') AND completed_at IS NOT NULL)
    ),

    CONSTRAINT chk_ingestion_runs_counts CHECK (
        records_fetched >= 0 AND
        records_persisted >= 0 AND
        records_persisted <= records_fetched
    ),

    CONSTRAINT chk_ingestion_runs_timestamps CHECK (
        completed_at IS NULL OR completed_at >= started_at
    )
);