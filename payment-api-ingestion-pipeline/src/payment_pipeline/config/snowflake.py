from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from payment_pipeline.config.base import Environment
from payment_pipeline.config.exceptions import ConfigurationError

ENV_PREFIXES = {
    Environment.DEVELOPMENT: "DEV",
    Environment.TESTING: "TEST",
    Environment.PRODUCTION: "PROD",
}


def get_snowflake_prefix(env: Environment) -> str:
    """Return the environment-specific Snowflake variable prefix."""
    if not isinstance(env, Environment) or env not in ENV_PREFIXES:
        valid_envs = ", ".join(e.value for e in Environment)
        raise ConfigurationError(
            [
                f"Unsupported environment '{env}'. "
                f"Expected one of: {valid_envs}."
            ]
        )

    return f"SNOWFLAKE_{ENV_PREFIXES[env]}_"


class SnowflakeSettings(BaseSettings):
    """Load Snowflake settings from the selected environment."""

    model_config = SettingsConfigDict(env_file=None, env_prefix_target="all",)

    environment: Environment
    account: str
    user: str
    password: SecretStr
    warehouse: str
    database: str
    schema_name: str = Field(validation_alias="SCHEMA")
    role: str

    def __init__(self, environment: Environment):
        prefix = get_snowflake_prefix(environment)

        super().__init__(
            environment=environment,
            _env_prefix=prefix,
        )

    @field_validator("account", "user", "warehouse", "database", "schema_name", "role")
    @classmethod
    def validate_non_empty_text(cls, value: str) -> str:
        stripped = value.strip()

        if not stripped:
            raise ValueError("must not be empty or whitespace-only")

        return stripped

    @field_validator("password")
    @classmethod
    def validate_non_empty_password(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("must not be empty or whitespace-only")

        return value