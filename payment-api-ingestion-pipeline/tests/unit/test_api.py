
import pytest
from pydantic import ValidationError

from payment_pipeline.config.api import APISettings
from payment_pipeline.config.base import Environment
from payment_pipeline.config.exceptions import ConfigurationError


@pytest.fixture
def clear_api_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Clear all PAYMENT_API_* environment variables before each test."""

    prefixes = (
        "PAYMENT_API_DEV_",
        "PAYMENT_API_TEST_",
        "PAYMENT_API_PROD_",
    )

    keys = (
        "BASE_URL",
        "TOKEN",
        "CONNECT_TIMEOUT_SECONDS",
        "READ_TIMEOUT_SECONDS",
        "MAX_RETRIES",
        "BACKOFF_FACTOR",
    )

    for prefix in prefixes:
        for key in keys:
            monkeypatch.delenv(f"{prefix}{key}", raising=False)


def assert_field_error(
    exc_info: pytest.ExceptionInfo[ValidationError],
    field: str,
) -> None:
    """Assert that a Pydantic validation error belongs to a field."""

    assert any(
        error["loc"] == (field,)
        for error in exc_info.value.errors()
    )


# 1. Valid testing configuration
def test_valid_testing_configuration(
    monkeypatch: pytest.MonkeyPatch,
    clear_api_env: None,
) -> None:
    monkeypatch.setenv(
        "PAYMENT_API_TEST_BASE_URL",
        "http://localhost:8000/v1",
    )
    monkeypatch.setenv(
        "PAYMENT_API_TEST_TOKEN",
        "test-secret-token",
    )

    settings = APISettings(environment=Environment.TESTING)

    assert settings.environment == Environment.TESTING
    assert str(settings.base_url) == "http://localhost:8000/v1"
    assert settings.token.get_secret_value() == "test-secret-token"
    assert settings.connect_timeout_seconds == 5.0
    assert settings.read_timeout_seconds == 30.0
    assert settings.max_retries == 3
    assert settings.backoff_factor == 0.5


# 2. Missing token
def test_missing_token_raises_validation_error(
    monkeypatch: pytest.MonkeyPatch,
    clear_api_env: None,
) -> None:
    monkeypatch.setenv(
        "PAYMENT_API_TEST_BASE_URL",
        "http://localhost:8000/v1",
    )

    with pytest.raises(ValidationError) as exc_info:
        APISettings(environment=Environment.TESTING)

    assert_field_error(exc_info, "token")


# 3. Empty or whitespace-only token
@pytest.mark.parametrize("bad_token", ["", "   ", "\t\n"])
def test_empty_or_whitespace_token_rejected(
    monkeypatch: pytest.MonkeyPatch,
    clear_api_env: None,
    bad_token: str,
) -> None:
    monkeypatch.setenv(
        "PAYMENT_API_TEST_BASE_URL",
        "http://localhost:8000/v1",
    )
    monkeypatch.setenv(
        "PAYMENT_API_TEST_TOKEN",
        bad_token,
    )

    with pytest.raises(ValidationError) as exc_info:
        APISettings(environment=Environment.TESTING)

    assert_field_error(exc_info, "token")


# 4. Invalid URL
def test_invalid_url_rejected(
    monkeypatch: pytest.MonkeyPatch,
    clear_api_env: None,
) -> None:
    monkeypatch.setenv(
        "PAYMENT_API_TEST_BASE_URL",
        "not-a-valid-url",
    )
    monkeypatch.setenv(
        "PAYMENT_API_TEST_TOKEN",
        "test-secret-token",
    )

    with pytest.raises(ValidationError) as exc_info:
        APISettings(environment=Environment.TESTING)

    assert_field_error(exc_info, "base_url")


# 5. Zero connection timeout
def test_zero_connection_timeout_rejected(
    monkeypatch: pytest.MonkeyPatch,
    clear_api_env: None,
) -> None:
    monkeypatch.setenv(
        "PAYMENT_API_TEST_BASE_URL",
        "http://localhost:8000/v1",
    )
    monkeypatch.setenv(
        "PAYMENT_API_TEST_TOKEN",
        "test-secret-token",
    )
    monkeypatch.setenv(
        "PAYMENT_API_TEST_CONNECT_TIMEOUT_SECONDS",
        "0",
    )

    with pytest.raises(ValidationError) as exc_info:
        APISettings(environment=Environment.TESTING)

    assert_field_error(exc_info, "connect_timeout_seconds")


# 6. Negative read timeout
def test_negative_read_timeout_rejected(
    monkeypatch: pytest.MonkeyPatch,
    clear_api_env: None,
) -> None:
    monkeypatch.setenv(
        "PAYMENT_API_TEST_BASE_URL",
        "http://localhost:8000/v1",
    )
    monkeypatch.setenv(
        "PAYMENT_API_TEST_TOKEN",
        "test-secret-token",
    )
    monkeypatch.setenv(
        "PAYMENT_API_TEST_READ_TIMEOUT_SECONDS",
        "-5.0",
    )

    with pytest.raises(ValidationError) as exc_info:
        APISettings(environment=Environment.TESTING)

    assert_field_error(exc_info, "read_timeout_seconds")


# 7. Negative retry count
def test_negative_retry_count_rejected(
    monkeypatch: pytest.MonkeyPatch,
    clear_api_env: None,
) -> None:
    monkeypatch.setenv(
        "PAYMENT_API_TEST_BASE_URL",
        "http://localhost:8000/v1",
    )
    monkeypatch.setenv(
        "PAYMENT_API_TEST_TOKEN",
        "test-secret-token",
    )
    monkeypatch.setenv(
        "PAYMENT_API_TEST_MAX_RETRIES",
        "-1",
    )

    with pytest.raises(ValidationError) as exc_info:
        APISettings(environment=Environment.TESTING)

    assert_field_error(exc_info, "max_retries")


# 8. Retry count above 10
def test_retry_count_above_10_rejected(
    monkeypatch: pytest.MonkeyPatch,
    clear_api_env: None,
) -> None:
    monkeypatch.setenv(
        "PAYMENT_API_TEST_BASE_URL",
        "http://localhost:8000/v1",
    )
    monkeypatch.setenv(
        "PAYMENT_API_TEST_TOKEN",
        "test-secret-token",
    )
    monkeypatch.setenv(
        "PAYMENT_API_TEST_MAX_RETRIES",
        "11",
    )

    with pytest.raises(ValidationError) as exc_info:
        APISettings(environment=Environment.TESTING)

    assert_field_error(exc_info, "max_retries")


# 9. Production HTTP rejected
def test_production_http_rejected(
    monkeypatch: pytest.MonkeyPatch,
    clear_api_env: None,
) -> None:
    monkeypatch.setenv(
        "PAYMENT_API_PROD_BASE_URL",
        "http://api.example.com/v1",
    )
    monkeypatch.setenv(
        "PAYMENT_API_PROD_TOKEN",
        "prod-secret-token",
    )

    with pytest.raises(ValidationError) as exc_info:
        APISettings(environment=Environment.PRODUCTION)

    assert any(
        error["loc"] == ()
        and "Production API must use HTTPS." in error["msg"]
        for error in exc_info.value.errors()
    )


# 10. Production HTTPS accepted
def test_production_https_accepted(
    monkeypatch: pytest.MonkeyPatch,
    clear_api_env: None,
) -> None:
    monkeypatch.setenv(
        "PAYMENT_API_PROD_BASE_URL",
        "https://api.example.com/v1",
    )
    monkeypatch.setenv(
        "PAYMENT_API_PROD_TOKEN",
        "prod-secret-token",
    )

    settings = APISettings(environment=Environment.PRODUCTION)

    assert settings.environment == Environment.PRODUCTION
    assert str(settings.base_url) == "https://api.example.com/v1"
    assert settings.token.get_secret_value() == "prod-secret-token"


# 11. Token masked in representation
def test_token_masked_in_representation(
    monkeypatch: pytest.MonkeyPatch,
    clear_api_env: None,
) -> None:
    secret = "super-sensitive-api-key-12345"

    monkeypatch.setenv(
        "PAYMENT_API_TEST_BASE_URL",
        "http://localhost:8000/v1",
    )
    monkeypatch.setenv(
        "PAYMENT_API_TEST_TOKEN",
        secret,
    )

    settings = APISettings(environment=Environment.TESTING)

    assert secret not in str(settings)
    assert secret not in repr(settings)
    assert "**********" in repr(settings)


# 12. Unsupported environment
def test_unsupported_environment_rejected(
    clear_api_env: None,
) -> None:
    with pytest.raises(ConfigurationError):
        APISettings(environment="staging")
