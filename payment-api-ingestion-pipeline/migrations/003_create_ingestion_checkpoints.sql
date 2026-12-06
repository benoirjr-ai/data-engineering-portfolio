CREATE TABLE control.ingestion_checkpoints (

    account_id TEXT PRIMARY KEY,

    last_updated_at TIMESTAMPTZ,

    last_event_id TEXT,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_checkpoints_cursor CHECK (
        (last_updated_at IS NULL AND last_event_id IS NULL) OR
        (last_updated_at IS NOT NULL AND last_event_id IS NOT NULL)
    )
);