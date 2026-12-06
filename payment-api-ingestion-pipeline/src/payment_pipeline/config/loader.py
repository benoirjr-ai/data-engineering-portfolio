
import os

from pydantic import BaseModel, ValidationError

from payment_pipeline.config.api import APISettings
from payment_pipeline.config.base import Environment
from payment_pipeline.config.exceptions import ConfigurationError
from payment_pipeline.config.postgres import PostgresSettings
from payment_pipeline.config.snowflake import SnowflakeSettings


class AppConfig(BaseModel):
    """Validated application configuration."""

    environment: Environment
    api: APISettings
    postgres: PostgresSettings
    snowflake: SnowflakeSettings


def resolve_environment(
    environment: Environment | None = None,
) -> Environment:
    """Resolve the application environment."""

    if environment is not None:
        if not isinstance(environment, Environment):
            raise ConfigurationError(
                [f"Invalid environment instance: {environment!r}"]
            )
        return environment

    raw_env = os.getenv("APP_ENV")

    if not raw_env or not raw_env.strip():
        raise ConfigurationError(
            ["Missing environment: provide `environment` or set `APP_ENV`."]
        )

    try:
        return Environment(raw_env.strip().lower())
    except ValueError as exc:
        valid_values = ", ".join(e.value for e in Environment)

        raise ConfigurationError(
            [f"Invalid APP_ENV '{raw_env}'. Must be one of: {valid_values}."]
        ) from exc


def format_validation_errors(
    component: str,
    exc: ValidationError,
) -> list[str]:
    """Format validation errors without exposing input values."""

    errors: list[str] = []

    for error in exc.errors():
        field = ".".join(str(part) for part in error["loc"])
        message = error["msg"]

        errors.append(f"{component}.{field}: {message}")

    return errors


def load_config(
    environment: Environment | None = None,
) -> AppConfig:
    """Load and validate the complete application configuration."""

    resolved_environment = resolve_environment(environment)

    errors: list[str] = []

    api: APISettings | None = None
    postgres: PostgresSettings | None = None
    snowflake: SnowflakeSettings | None = None

    # Validate PostgreSQL configuration.
    try:
        postgres = PostgresSettings(
            environment=resolved_environment
        )
    except ValidationError as exc:
        errors.extend(
            format_validation_errors("PostgreSQL", exc)
        )

    # Validate Snowflake configuration.
    try:
        snowflake = SnowflakeSettings(
            environment=resolved_environment
        )
    except ValidationError as exc:
        errors.extend(
            format_validation_errors("Snowflake", exc)
        )

    # Validate Payment API configuration.
    try:
        api = APISettings(
            environment=resolved_environment
        )
    except ValidationError as exc:
        errors.extend(
            format_validation_errors("Payment API", exc)
        )

    # Never return partially populated configuration.
    if errors:
        raise ConfigurationError(errors)

    # Defensive invariant: all components must exist.
    if api is None or postgres is None or snowflake is None:
        raise RuntimeError(
            "Configuration loading failed unexpectedly: "
            "one or more settings components are missing."
        )

    return AppConfig(
        environment=resolved_environment,
        api=api,
        postgres=postgres,
        snowflake=snowflake,
    )
