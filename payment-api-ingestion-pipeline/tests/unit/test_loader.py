import pytest
from pydantic import ValidationError

from payment_pipeline.config.base import Environment
from payment_pipeline.config.api import APISettings
from payment_pipeline.config.loader import AppConfig
from payment_pipeline.config.postgres import PostgresSettings
from payment_pipeline.config.snowflake import SnowflakeSettings


def test_app_config_accepts_valid_settings(monkeypatch):
    # Arrange: provide valid PostgreSQL configuration
    postgres_values = {
        "POSTGRES_TEST_HOST": "localhost",
        "POSTGRES_TEST_PORT": "5432",
        "POSTGRES_TEST_DATABASE": "payments",
        "POSTGRES_TEST_USERNAME": "test_user",
        "POSTGRES_TEST_PASSWORD": "test_password",
    }

    # Arrange: provide valid Snowflake configuration
    snowflake_values = {
        "SNOWFLAKE_TEST_ACCOUNT": "test_account",
        "SNOWFLAKE_TEST_USER": "test_user",
        "SNOWFLAKE_TEST_PASSWORD": "test_password",
        "SNOWFLAKE_TEST_WAREHOUSE": "test_warehouse",
        "SNOWFLAKE_TEST_DATABASE": "test_database",
        "SNOWFLAKE_TEST_SCHEMA": "test_schema",
        "SNOWFLAKE_TEST_ROLE": "test_role",
    }

    # Arrange: provide valid API configuration
    api_values = {
        "PAYMENT_API_TEST_BASE_URL": "https://api.example.com",
        "PAYMENT_API_TEST_TOKEN": "test_token",
    }

    for key, value in {**api_values, **postgres_values, **snowflake_values}.items():
        monkeypatch.setenv(key, value)

    # Act
    postgres = PostgresSettings(environment=Environment.TESTING)
    snowflake = SnowflakeSettings(environment=Environment.TESTING)
    api = APISettings(environment=Environment.TESTING)

    config = AppConfig(
        environment=Environment.TESTING,
        api=api,
        postgres=postgres,
        snowflake=snowflake,
    )

    # Assert
    assert config.environment == Environment.TESTING
    assert isinstance(config.api, APISettings)
    assert isinstance(config.postgres, PostgresSettings)
    assert isinstance(config.snowflake, SnowflakeSettings)


@pytest.mark.parametrize(
    "missing_field",
    ["environment", "postgres", "snowflake"],
)
def test_app_config_rejects_missing_required_fields(missing_field):
    values = {
        "environment": Environment.TESTING,
        "postgres": None,
        "snowflake": None,
    }

    values.pop(missing_field)

    with pytest.raises(ValidationError):
        AppConfig(**values)


def test_app_config_rejects_invalid_environment():
    with pytest.raises(ValidationError):
        AppConfig(
            environment="staging",
            postgres=None,
            snowflake=None,
        )