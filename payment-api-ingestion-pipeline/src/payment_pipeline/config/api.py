from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from payment_pipeline.config.base import Environment
from payment_pipeline.config.exceptions import ConfigurationError


ENV_PREFIXES = {
    Environment.DEVELOPMENT: "DEV",
    Environment.TESTING: "TEST",
    Environment.PRODUCTION: "PROD",
}


def get_api_prefix(env: Environment) -> str:
    """Return the environment-specific Payment API variable prefix."""

    if not isinstance(env, Environment) or env not in ENV_PREFIXES:
        valid_envs = ", ".join(e.value for e in Environment)
        raise ConfigurationError(
            [
                f"Unsupported environment '{env}'. "
                f"Expected one of: {valid_envs}"
            ]
        )

    return f"PAYMENT_API_{ENV_PREFIXES[env]}_"


class APISettings(BaseSettings):
    """Load and Validate Payment API connection settings."""

    model_config = SettingsConfigDict(env_file=None)

    environment: Environment
    base_url: AnyHttpUrl
    token: SecretStr

    connect_timeout_seconds: float = Field(default=5.0, gt=0)
    read_timeout_seconds: float = Field(default=30.0, gt=0)
    max_retries: int = Field(default=3, ge=0, le=10)
    backoff_factor: float = Field(default=0.5, ge=0)
    page_size: int = Field(default=100, ge=1, le=1000)
    max_backoff_seconds: float = Field(default=30.0, ge=1, le=300.0)

    def __init__(self, environment: Environment):
        prefix = get_api_prefix(environment)

        super().__init__(
            environment=environment,
            _env_prefix=prefix,
        )

    @field_validator("token")
    @classmethod
    def validate_token(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("must not be empty or whitespace-only.")

        return value

    @model_validator(mode="after")
    def validate_settings_consistency(self) -> "APISettings":
        if (
            self.environment == Environment.PRODUCTION
            and self.base_url.scheme != "https"
        ):
            raise ValueError("Production API must use HTTPS.")

        if self.max_retries > 0 and self.max_backoff_seconds < self.backoff_factor:
            raise ValueError(
                f"max_backoff_seconds ({self.max_backoff_seconds}s) cannot be less than "
                f"backoff_factor ({self.backoff_factor}s) when retries are enabled."
            )
        return self