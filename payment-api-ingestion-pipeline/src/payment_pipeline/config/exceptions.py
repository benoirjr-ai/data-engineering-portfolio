class ConfigurationError(Exception):
    """Raised when application configuration is invalid or missing."""

    def __init__(self, errors: list[str]):
        if not isinstance(errors, list):
            raise ValueError(
                "ConfigurationError must be initialized with a list of strings."
            )

        if not errors:
            raise ValueError(
                "Cannot initialize ConfigurationError with an empty error list."
            )

        if not all(isinstance(err, str) for err in errors):
            raise ValueError(
                "All elements in the configuration error list must be strings."
            )

        self.errors = errors.copy()
        formatted_errors = "\n".join(f"  • {err}" for err in errors)

        super().__init__(
            f"Pipeline failed to start due to configuration errors:\n"
            f"{formatted_errors}"
        )