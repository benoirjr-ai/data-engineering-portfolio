from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PaymentEvent(BaseModel):
    event_id: str = Field(min_length=1)
    transaction_id: str = Field(min_length=1)
    status: str = Field(min_length=1)
    amount: Decimal = Field(ge=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(extra="allow")

    @field_validator(
        "event_id",
        "transaction_id",
        "status",
        "currency",
        mode="before",
    )
    @classmethod
    def validate_non_empty_strings(cls, value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Value cannot be empty or whitespace-only.")

        return value.strip()

    @field_validator("created_at", "updated_at")
    @classmethod
    def validate_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Timestamp must be timezone-aware.")

        return value


class PaymentEventsPage(BaseModel):

    data: list[PaymentEvent]

    next_page_token: str | None = None 