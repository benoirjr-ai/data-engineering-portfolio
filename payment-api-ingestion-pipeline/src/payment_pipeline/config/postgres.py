from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from payment_pipeline.config.base import Environment
from payment_pipeline.config.exceptions import ConfigurationError

ENV_PREFIXES = {
    Environment.DEVELOPMENT: "DEV",
    Environment.TESTING: "TEST",
    Environment.PRODUCTION: "PROD",
}


def get_postgres_prefix(env: Environment) -> str:
    """Return the environment-specific PostgreSQL variable prefix."""
    if not isinstance(env, Environment) or env not in ENV_PREFIXES:
        valid_envs = ", ".join(e.value for e in Environment)
        raise ConfigurationError(
            [
                f"Unsupported environment '{env}'. "
                f"Expected one of: {valid_envs}."
            ]
        )

    return f"POSTGRES_{ENV_PREFIXES[env]}_"


class PostgresSettings(BaseSettings):
    """Load PostgreSQL settings from the selected environment."""

    model_config = SettingsConfigDict(env_file=None)

    environment: Environment
    host: str
    port: int = Field(ge=1, le=65535)
    database: str
    username: str
    password: SecretStr

    min_pool_size: int = Field(default=1, ge=0)
    max_pool_size: int = Field(default=5, ge=1)
    pool_timeout_seconds: float = Field(default=10.0, gt=0)

    def __init__(self, environment: Environment):
        prefix = get_postgres_prefix(environment)

        super().__init__(
            environment=environment,
            _env_prefix=prefix,
        )

    @field_validator("host", "database", "username")
    @classmethod
    def validate_non_empty_text(cls, value: str) -> str:
        stripped = value.strip()

        if not stripped:
            raise ValueError("must not be empty or whitespace-only")

        return stripped

    @model_validator(mode="after")
    def validate_pool_sizes(self) -> "PostgresSettings":
        if self.min_pool_size > self.max_pool_size:
            raise ValueError(
                "min_pool_size cannot exceed max_pool_size"
            )

        return self