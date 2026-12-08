-- Snowflake setup for the retail SFTP-to-Snowflake pipeline.
--
-- Creates every object the Python code refers to (see src/snowflake_loader.py
-- and src/audit_logger.py). Run it once, in a Snowflake worksheet, with a role
-- that can create databases, warehouses and roles (for example ACCOUNTADMIN).
--
-- NOTE: written from the code, not tested against a live account. The
-- Snowflake trial used during development has expired.

-- 1. Compute, database and schema ------------------------------------------

CREATE WAREHOUSE IF NOT EXISTS RETAIL_WH
    WITH WAREHOUSE_SIZE = 'XSMALL'
    AUTO_SUSPEND = 60
    AUTO_RESUME = TRUE
    INITIALLY_SUSPENDED = TRUE;

CREATE DATABASE IF NOT EXISTS RETAIL_DB;
CREATE SCHEMA IF NOT EXISTS RETAIL_DB.RAW;

-- 2. File format and stage --------------------------------------------------

-- SKIP_HEADER = 1: the loader counts data rows only, and the header row
-- would otherwise fail the $2::DATE cast.
CREATE FILE FORMAT IF NOT EXISTS RETAIL_DB.RAW.RETAIL_CSV_FORMAT
    TYPE = CSV
    FIELD_DELIMITER = ','
    SKIP_HEADER = 1
    FIELD_OPTIONALLY_ENCLOSED_BY = '"'
    SKIP_BYTE_ORDER_MARK = TRUE
    ENCODING = 'UTF8';

-- Files are uploaded with PUT into a sub-path named after the file's hash.
CREATE STAGE IF NOT EXISTS RETAIL_DB.RAW.RETAIL_LOAD_STAGE;

-- 3. Tables -----------------------------------------------------------------

-- Target table. Snowflake does not enforce primary keys; uniqueness of
-- TRANSACTION_ID is protected by the loader's conflict check and MERGE.
CREATE TABLE IF NOT EXISTS RETAIL_DB.RAW.SALES_RAW (
    TRANSACTION_ID    VARCHAR(50)   NOT NULL,
    SALE_DATE         DATE          NOT NULL,
    STORE_ID          VARCHAR(50)   NOT NULL,
    PRODUCT_ID        VARCHAR(50)   NOT NULL,
    PRODUCT_CATEGORY  VARCHAR(100)  NOT NULL,
    QUANTITY          NUMBER(12,0)  NOT NULL,
    UNIT_PRICE        NUMBER(12,2)  NOT NULL,
    DISCOUNT_AMOUNT   NUMBER(12,2)  NOT NULL,
    SALES_AMOUNT      NUMBER(12,2)  NOT NULL,
    PRIMARY KEY (TRANSACTION_ID)
);

-- Staging table: emptied (TRUNCATE) and refilled for every load.
CREATE TABLE IF NOT EXISTS RETAIL_DB.RAW.SALES_STAGING (
    TRANSACTION_ID    VARCHAR(50),
    SALE_DATE         DATE,
    STORE_ID          VARCHAR(50),
    PRODUCT_ID        VARCHAR(50),
    PRODUCT_CATEGORY  VARCHAR(100),
    QUANTITY          NUMBER(12,0),
    UNIT_PRICE        NUMBER(12,2),
    DISCOUNT_AMOUNT   NUMBER(12,2),
    SALES_AMOUNT      NUMBER(12,2)
);

-- Audit table, written by src/audit_logger.py. STARTED_AT is filled in by
-- its default, because the code only inserts the four columns before it.
CREATE TABLE IF NOT EXISTS RETAIL_DB.RAW.INGESTION_AUDIT (
    ATTEMPT_ID       VARCHAR(36)    NOT NULL,
    SOURCE_FILE      VARCHAR(255)   NOT NULL,
    PROCESSING_DATE  DATE           NOT NULL,
    STATUS           VARCHAR(20)    NOT NULL,   -- RUNNING, SUCCESS, FAILED, SKIPPED
    ROWS_LOADED      NUMBER(12,0),
    ERROR_MESSAGE    VARCHAR(2000),
    STARTED_AT       TIMESTAMP_LTZ  DEFAULT CURRENT_TIMESTAMP(),
    COMPLETED_AT     TIMESTAMP_LTZ,
    PRIMARY KEY (ATTEMPT_ID)
);

-- 4. Least-privilege role for the pipeline ----------------------------------

CREATE ROLE IF NOT EXISTS RETAIL_INGEST_ROLE;

GRANT USAGE ON WAREHOUSE RETAIL_WH TO ROLE RETAIL_INGEST_ROLE;
GRANT USAGE ON DATABASE  RETAIL_DB TO ROLE RETAIL_INGEST_ROLE;
GRANT USAGE ON SCHEMA    RETAIL_DB.RAW TO ROLE RETAIL_INGEST_ROLE;

-- The MERGE only inserts, so the target table needs no UPDATE or DELETE.
GRANT SELECT, INSERT
    ON TABLE RETAIL_DB.RAW.SALES_RAW TO ROLE RETAIL_INGEST_ROLE;

GRANT SELECT, INSERT, TRUNCATE
    ON TABLE RETAIL_DB.RAW.SALES_STAGING TO ROLE RETAIL_INGEST_ROLE;

GRANT SELECT, INSERT, UPDATE
    ON TABLE RETAIL_DB.RAW.INGESTION_AUDIT TO ROLE RETAIL_INGEST_ROLE;

GRANT USAGE ON FILE FORMAT RETAIL_DB.RAW.RETAIL_CSV_FORMAT
    TO ROLE RETAIL_INGEST_ROLE;

GRANT READ, WRITE ON STAGE RETAIL_DB.RAW.RETAIL_LOAD_STAGE
    TO ROLE RETAIL_INGEST_ROLE;

-- 5. Give the role to your Snowflake user (replace the name, then run) -------
-- GRANT ROLE RETAIL_INGEST_ROLE TO USER <YOUR_SNOWFLAKE_USER>;

-- In .env, set:
--   SNOWFLAKE_ROLE=RETAIL_INGEST_ROLE
--   SNOWFLAKE_WAREHOUSE=RETAIL_WH
--   SNOWFLAKE_DATABASE=RETAIL_DB
--   SNOWFLAKE_SCHEMA=RAW