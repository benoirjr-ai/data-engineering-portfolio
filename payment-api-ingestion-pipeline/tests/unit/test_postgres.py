
import pytest
from pydantic import ValidationError

from payment_pipeline.config.base import Environment
from payment_pipeline.config.postgres import (
    PostgresSettings,
    get_postgres_prefix,
)
from payment_pipeline.config.exceptions import ConfigurationError


# Automatically isolate every test from inherited PostgreSQL environment variables.
@pytest.fixture(autouse=True)
def clear_postgres_environment(monkeypatch):
    fields = (
        "HOST",
        "PORT",
        "DATABASE",
        "USERNAME",
        "PASSWORD",
        "MIN_POOL_SIZE",
        "MAX_POOL_SIZE",
        "POOL_TIMEOUT_SECONDS",
    )

    for prefix in ("POSTGRES_DEV_", "POSTGRES_TEST_", "POSTGRES_PROD_"):
        for field in fields:
            monkeypatch.delenv(f"{prefix}{field}", raising=False)


# Reusable helper for tests requiring valid PostgreSQL testing settings.
def set_valid_postgres_environment(monkeypatch):
    monkeypatch.setenv("POSTGRES_TEST_HOST", "localhost")
    monkeypatch.setenv("POSTGRES_TEST_PORT", "5432")
    monkeypatch.setenv("POSTGRES_TEST_DATABASE", "payments")
    monkeypatch.setenv("POSTGRES_TEST_USERNAME", "test_user")
    monkeypatch.setenv("POSTGRES_TEST_PASSWORD", "test_secret")


@pytest.mark.parametrize(
    "env, expected",
    [
        (Environment.DEVELOPMENT, "POSTGRES_DEV_"),
        (Environment.TESTING, "POSTGRES_TEST_"),
        (Environment.PRODUCTION, "POSTGRES_PROD_"),
    ],
    ids=["dev_env", "test_env", "prod_env"],
)
def test_get_postgres_prefix_valid(env, expected):
    assert get_postgres_prefix(env) == expected


@pytest.mark.parametrize("invalid_env", ["staging", "testing", None, 123])
def test_get_postgres_prefix_invalid(invalid_env):
    with pytest.raises(ConfigurationError) as exc_info:
        get_postgres_prefix(invalid_env)

    assert "Unsupported environment" in exc_info.value.errors[0]


def test_postgres_settings_loads_testing_env(monkeypatch):
    # Set competing PROD variables to prove they are ignored.
    monkeypatch.setenv("POSTGRES_PROD_HOST", "prod-db.internal")
    monkeypatch.setenv("POSTGRES_PROD_PORT", "5432")
    monkeypatch.setenv("POSTGRES_PROD_DATABASE", "prod_payments")
    monkeypatch.setenv("POSTGRES_PROD_USERNAME", "prod_user")
    monkeypatch.setenv("POSTGRES_PROD_PASSWORD", "prod_secret")

    # Set target TEST variables.
    monkeypatch.setenv("POSTGRES_TEST_HOST", "test-db.local")
    monkeypatch.setenv("POSTGRES_TEST_PORT", "5433")
    monkeypatch.setenv("POSTGRES_TEST_DATABASE", "test_payments")
    monkeypatch.setenv("POSTGRES_TEST_USERNAME", "test_user")
    monkeypatch.setenv("POSTGRES_TEST_PASSWORD", "test_secret")

    settings = PostgresSettings(environment=Environment.TESTING)

    assert settings.environment == Environment.TESTING
    assert settings.host == "test-db.local"
    assert settings.port == 5433
    assert settings.database == "test_payments"
    assert settings.username == "test_user"
    assert settings.password.get_secret_value() == "test_secret"


def test_postgres_settings_fails_when_testing_config_is_incomplete(monkeypatch):
    monkeypatch.setenv("POSTGRES_TEST_HOST", "test-db.local")
    monkeypatch.setenv("POSTGRES_TEST_PORT", "5433")
    monkeypatch.setenv("POSTGRES_TEST_DATABASE", "test_payments")
    monkeypatch.setenv("POSTGRES_TEST_USERNAME", "test_user")

    with pytest.raises(ValidationError) as exc_info:
        PostgresSettings(environment=Environment.TESTING)

    missing_fields = {
        error["loc"][0]
        for error in exc_info.value.errors()
        if error["type"] == "missing"
    }
    assert "password" in missing_fields


def test_postgres_settings_does_not_fallback_to_development(monkeypatch):
    # Development settings are valid.
    monkeypatch.setenv("POSTGRES_DEV_HOST", "dev-db.local")
    monkeypatch.setenv("POSTGRES_DEV_PORT", "5432")
    monkeypatch.setenv("POSTGRES_DEV_DATABASE", "dev_payments")
    monkeypatch.setenv("POSTGRES_DEV_USERNAME", "dev_user")
    monkeypatch.setenv("POSTGRES_DEV_PASSWORD", "dev_secret")

    # Production settings are deliberately incomplete.
    monkeypatch.setenv("POSTGRES_PROD_HOST", "prod-db.internal")

    with pytest.raises(ValidationError) as exc_info:
        PostgresSettings(environment=Environment.PRODUCTION)

    missing_fields = {
        error["loc"][0]
        for error in exc_info.value.errors()
        if error["type"] == "missing"
    }
    assert {"port", "database", "username", "password"}.issubset(
        missing_fields
    )


def test_postgres_settings_rejects_blank_host(monkeypatch):
    set_valid_postgres_environment(monkeypatch)
    monkeypatch.setenv("POSTGRES_TEST_HOST", "   ")

    with pytest.raises(ValidationError) as exc_info:
        PostgresSettings(environment=Environment.TESTING)

    assert any(
        error["loc"] == ("host",)
        for error in exc_info.value.errors()
    )


@pytest.mark.parametrize("field", ["database", "username"])
def test_postgres_settings_rejects_blank_required_text(monkeypatch, field):
    set_valid_postgres_environment(monkeypatch)
    monkeypatch.setenv(f"POSTGRES_TEST_{field.upper()}", "   ")

    with pytest.raises(ValidationError) as exc_info:
        PostgresSettings(environment=Environment.TESTING)

    assert any(
        error["loc"] == (field,)
        for error in exc_info.value.errors()
    )


@pytest.mark.parametrize("invalid_port", ["0", "-1", "65536"])
def test_postgres_settings_rejects_invalid_port(monkeypatch, invalid_port):
    set_valid_postgres_environment(monkeypatch)
    monkeypatch.setenv("POSTGRES_TEST_PORT", invalid_port)

    with pytest.raises(ValidationError) as exc_info:
        PostgresSettings(environment=Environment.TESTING)

    assert any(
        error["loc"] == ("port",)
        for error in exc_info.value.errors()
    )


@pytest.mark.parametrize("valid_port", ["1", "65535"])
def test_postgres_settings_accepts_valid_port_boundaries(
    monkeypatch, valid_port
):
    set_valid_postgres_environment(monkeypatch)
    monkeypatch.setenv("POSTGRES_TEST_PORT", valid_port)

    settings = PostgresSettings(environment=Environment.TESTING)

    assert settings.port == int(valid_port)


def test_postgres_settings_rejects_invalid_environment():
    with pytest.raises(ConfigurationError) as exc_info:
        PostgresSettings(environment="testing")

    assert "Unsupported environment" in str(exc_info.value)


def test_postgres_pool_defaults(monkeypatch):
    set_valid_postgres_environment(monkeypatch)

    settings = PostgresSettings(environment=Environment.TESTING)

    assert settings.min_pool_size == 1
    assert settings.max_pool_size == 5
    assert settings.pool_timeout_seconds == 10.0


def test_postgres_custom_pool_settings(monkeypatch):
    set_valid_postgres_environment(monkeypatch)

    monkeypatch.setenv("POSTGRES_TEST_MIN_POOL_SIZE", "2")
    monkeypatch.setenv("POSTGRES_TEST_MAX_POOL_SIZE", "8")
    monkeypatch.setenv("POSTGRES_TEST_POOL_TIMEOUT_SECONDS", "15")

    settings = PostgresSettings(environment=Environment.TESTING)

    assert settings.min_pool_size == 2
    assert settings.max_pool_size == 8
    assert settings.pool_timeout_seconds == 15.0


def test_postgres_zero_min_pool_size_accepted(monkeypatch):
    set_valid_postgres_environment(monkeypatch)
    monkeypatch.setenv("POSTGRES_TEST_MIN_POOL_SIZE", "0")

    settings = PostgresSettings(environment=Environment.TESTING)

    assert settings.min_pool_size == 0


@pytest.mark.parametrize(
    "field, value, expected_error",
    [
        ("MAX_POOL_SIZE", "0", "max_pool_size"),
        ("POOL_TIMEOUT_SECONDS", "0", "pool_timeout_seconds"),
        ("POOL_TIMEOUT_SECONDS", "-5", "pool_timeout_seconds"),
    ],
)
def test_postgres_rejects_invalid_pool_settings(
    monkeypatch, field, value, expected_error
):
    set_valid_postgres_environment(monkeypatch)
    monkeypatch.setenv(f"POSTGRES_TEST_{field}", value)

    with pytest.raises(ValidationError) as exc_info:
        PostgresSettings(environment=Environment.TESTING)

    assert any(
        error["loc"] == (expected_error,)
        for error in exc_info.value.errors()
    )


def test_postgres_min_pool_size_cannot_exceed_max(monkeypatch):
    set_valid_postgres_environment(monkeypatch)
    monkeypatch.setenv("POSTGRES_TEST_MIN_POOL_SIZE", "6")
    monkeypatch.setenv("POSTGRES_TEST_MAX_POOL_SIZE", "5")

    with pytest.raises(ValidationError) as exc_info:
        PostgresSettings(environment=Environment.TESTING)

    assert any(
        error["loc"] == ()
        and "min_pool_size cannot exceed max_pool_size" in error["msg"]
        for error in exc_info.value.errors()
    )
