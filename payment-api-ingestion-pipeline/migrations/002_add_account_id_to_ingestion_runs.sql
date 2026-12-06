-- Add account_id as nullable first.
ALTER TABLE control.ingestion_runs
ADD COLUMN account_id TEXT;

-- Backfill existing development records.
UPDATE control.ingestion_runs
SET account_id = 'local-dev'
WHERE account_id IS NULL;

-- Require account_id for future runs.
ALTER TABLE control.ingestion_runs
ALTER COLUMN account_id SET NOT NULL;

-- Support account-specific run history queries.
CREATE INDEX idx_ingestion_runs_account_id
ON control.ingestion_runs (account_id);