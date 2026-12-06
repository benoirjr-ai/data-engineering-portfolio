CREATE TABLE control.ingested_events (

    account_id TEXT NOT NULL,

    event_id TEXT NOT NULL,

    transaction_id TEXT NOT NULL,

    source_updated_at TIMESTAMPTZ NOT NULL,

    payload_hash VARCHAR(64) NOT NULL,

    bronze_uri TEXT NOT NULL,

    first_ingested_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT pk_ingested_events PRIMARY KEY (account_id, event_id),

    CONSTRAINT chk_ingested_events_event CHECK (BTRIM(event_id) <> ''),

    CONSTRAINT chk_ingested_events_transaction CHECK (BTRIM(transaction_id) <> ''),

    CONSTRAINT chk_ingested_events_hash CHECK (payload_hash ~ '^[a-f0-9]{64}$'),

    CONSTRAINT chk_ingested_events_bronze_uri CHECK (BTRIM(bronze_uri) <> '')
);

CREATE INDEX idx_ingested_events_account_transaction
    ON control.ingested_events (account_id, transaction_id);