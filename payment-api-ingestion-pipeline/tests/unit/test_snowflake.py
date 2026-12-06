
import pytest

from pydantic import SecretStr, ValidationError

from payment_pipeline.config.base import Environment
from payment_pipeline.config.exceptions import ConfigurationError
from payment_pipeline.config.snowflake import (
    SnowflakeSettings,
    get_snowflake_prefix,
)


@pytest.fixture(autouse=True)
def clean_snowflake_env(monkeypatch):
    """Ensure Snowflake environment variables start clean."""

    prefixes = (
        "SNOWFLAKE_DEV_",
        "SNOWFLAKE_TEST_",
        "SNOWFLAKE_PROD_",
    )

    fields = (
        "ACCOUNT",
        "USER",
        "PASSWORD",
        "WAREHOUSE",
        "DATABASE",
        "SCHEMA",
        "ROLE",
    )

    for prefix in prefixes:
        for field in fields:
            monkeypatch.delenv(f"{prefix}{field}", raising=False)

    # monkeypatch automatically restores the original environment
    # after each test.


def set_valid_testing_config(monkeypatch):
    """Set all required Snowflake testing environment variables."""

    config = {
        "ACCOUNT": "test_account",
        "USER": "test_user",
        "PASSWORD": "secret_pass",
        "WAREHOUSE": "test_WH",
        "DATABASE": "test_DB",
        "SCHEMA": "test_schema",
        "ROLE": "test_role",
    }

    for field, value in config.items():
        monkeypatch.setenv(f"SNOWFLAKE_TEST_{field}", value)


# --------------------------------------------------
# Prefix tests
# --------------------------------------------------

@pytest.mark.parametrize(
    "env, expected",
    [
        (Environment.DEVELOPMENT, "SNOWFLAKE_DEV_"),
        (Environment.TESTING, "SNOWFLAKE_TEST_"),
        (Environment.PRODUCTION, "SNOWFLAKE_PROD_"),
    ],
)
def test_get_snowflake_prefix_valid(env, expected):
    assert get_snowflake_prefix(env) == expected


@pytest.mark.parametrize("invalid_env", ["staging", "testing", None, 123])
def test_get_snowflake_prefix_invalid(invalid_env):
    with pytest.raises(ConfigurationError):
        get_snowflake_prefix(invalid_env)


# --------------------------------------------------
# Snowflake settings tests
# --------------------------------------------------

def test_snowflake_settings_valid_testing_config(monkeypatch):
    set_valid_testing_config(monkeypatch)

    settings = SnowflakeSettings(environment=Environment.TESTING)

    assert settings.account == "test_account"
    assert settings.user == "test_user"
    assert isinstance(settings.password, SecretStr)
    assert settings.password.get_secret_value() == "secret_pass"
    assert settings.warehouse == "test_WH"
    assert settings.database == "test_DB"
    assert settings.schema_name == "test_schema"
    assert settings.role == "test_role"


def test_snowflake_settings_missing_password(monkeypatch):
    set_valid_testing_config(monkeypatch)
    monkeypatch.delenv("SNOWFLAKE_TEST_PASSWORD")

    with pytest.raises(ValidationError) as exc_info:
        SnowflakeSettings(environment=Environment.TESTING)

    assert any(
        error["loc"] == ("password",)
        for error in exc_info.value.errors()
    )


def test_snowflake_settings_missing_warehouse(monkeypatch):
    set_valid_testing_config(monkeypatch)
    monkeypatch.delenv("SNOWFLAKE_TEST_WAREHOUSE")

    with pytest.raises(ValidationError) as exc_info:
        SnowflakeSettings(environment=Environment.TESTING)

    assert any(
        error["loc"] == ("warehouse",)
        for error in exc_info.value.errors()
    )


@pytest.mark.parametrize(
    "field",
    ["ACCOUNT", "USER", "WAREHOUSE", "DATABASE", "SCHEMA", "ROLE"],
)
@pytest.mark.parametrize("blank_value", ["", "   "])
def test_snowflake_settings_rejects_blank_required_text(
    monkeypatch,
    field,
    blank_value,
):
    set_valid_testing_config(monkeypatch)
    monkeypatch.setenv(f"SNOWFLAKE_TEST_{field}", blank_value)

    with pytest.raises(ValidationError) as exc_info:
        SnowflakeSettings(environment=Environment.TESTING)

    expected_locations = {
        "ACCOUNT": ("account",),
        "USER": ("user",),
        "WAREHOUSE": ("warehouse",),
        "DATABASE": ("database",),
        "SCHEMA": ("SCHEMA",),
        "ROLE": ("role",),
    }

    expected_location = expected_locations[field]

    assert any(
        error["loc"] == expected_location
        for error in exc_info.value.errors()
    )


@pytest.mark.parametrize("blank_password", ["", "   "])
def test_snowflake_settings_rejects_blank_password(
    monkeypatch,
    blank_password,
):
    set_valid_testing_config(monkeypatch)
    monkeypatch.setenv("SNOWFLAKE_TEST_PASSWORD", blank_password)

    with pytest.raises(ValidationError) as exc_info:
        SnowflakeSettings(environment=Environment.TESTING)

    assert any(
        error["loc"] == ("password",)
        for error in exc_info.value.errors()
    )


def test_snowflake_settings_production_no_fallback(monkeypatch):
    # Populate development variables only.
    set_valid_testing_config(monkeypatch)

    # Remove testing variables and populate development variables.
    for field in (
        "ACCOUNT",
        "USER",
        "PASSWORD",
        "WAREHOUSE",
        "DATABASE",
        "SCHEMA",
        "ROLE",
    ):
        value = f"dev_{field.lower()}"
        monkeypatch.setenv(f"SNOWFLAKE_DEV_{field}", value)
        monkeypatch.delenv(f"SNOWFLAKE_TEST_{field}")

    with pytest.raises(ValidationError):
        SnowflakeSettings(environment=Environment.PRODUCTION)


def test_snowflake_settings_password_representation(monkeypatch):
    set_valid_testing_config(monkeypatch)
    monkeypatch.setenv(
        "SNOWFLAKE_TEST_PASSWORD",
        "super_secret_123",
    )

    settings = SnowflakeSettings(environment=Environment.TESTING)

    assert isinstance(settings.password, SecretStr)

    repr_str = repr(settings)
    str_str = str(settings)

    # The actual secret must never appear in the model representation.
    assert "super_secret_123" not in repr_str
    assert "super_secret_123" not in str_str

    # The password must be masked in both representations.
    assert "**********" in repr_str
    assert "**********" in str_str
