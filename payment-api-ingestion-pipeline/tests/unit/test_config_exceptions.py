import pytest
from payment_pipeline.config.exceptions import ConfigurationError

def test_successful_initialization_with_one_error():
    """Successful initialization with one error."""
    errors = ["Missing API key"]
    exc = ConfigurationError(errors)
    
    assert exc.errors == errors
    assert "Pipeline failed to start due to configuration errors:" in str(exc)
    assert "  • Missing API key" in str(exc)


def test_successful_initialization_with_multiple_errors():
    """Successful initialization with multiple errors."""
    errors = ["Missing API key", "Invalid Postgres port", "Snowflake timeout not set"]
    exc = ConfigurationError(errors)
    
    assert exc.errors == errors
    assert len(exc.errors) == 3
    assert "  • Missing API key" in str(exc)
    assert "  • Invalid Postgres port" in str(exc)
    assert "  • Snowflake timeout not set" in str(exc)


def test_empty_list_raises_value_error():
    """Empty list raises ValueError."""
    with pytest.raises(ValueError, match="Cannot initialize ConfigurationError with an empty error list"):
        ConfigurationError([])


def test_string_instead_of_list_raises_value_error():
    """String instead of list raises ValueError."""
    with pytest.raises(ValueError, match="ConfigurationError must be initialized with a list of strings"):
        ConfigurationError("Single error string")


def test_non_string_element_raises_value_error():
    """Non-string element raises ValueError."""
    with pytest.raises(ValueError, match="All elements in the configuration error list must be strings"):
        ConfigurationError(["Valid error", 404, "Another valid error"])

def test_modified_error_list():
    """List modified after configurationError initialization"""
    errors = ["Missing API key", "Invalid Postgres port"]
    
    exc = ConfigurationError(errors)

    errors.append("Snowflake timeout not set")
    

    
    assert len(errors) == 3
    assert len(exc.errors) == 2
    assert "  • Missing API key" in str(exc)
    assert "  • Invalid Postgres port" in str(exc)
    assert "  • Snowflake timeout not set" not in str(exc)
    