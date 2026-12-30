import re
from datetime import datetime

from pydantic import BaseModel, Field, field_validator, model_validator

NOT_COMPANIES = {"seeking work", "seeking freelancer"}
# Some posts start with the job instead of the company.
JOB_TEXT = re.compile(
    r"\b(engineers?|developers?|designers?|analysts?|scientists?|managers?|editor|hiring|wanted"
    r"|looking for|full[- ]?time|part[- ]?time|remote|on-?site)\b",
    re.IGNORECASE,
)


class JobPosting(BaseModel):
    id: int
    thread_id: int
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    posted_at: datetime
    company: str = Field(min_length=2, max_length=80)
    role: str | None = None
    seniority: str | None = None
    location: str | None = None
    remote: bool = False
    hybrid: bool = False
    onsite: bool = False
    job_type: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    currency: str | None = None 
    skills: list[str] = []

    @field_validator("company")
    @classmethod
    def company_must_be_a_name(cls, value):
        if value.lower() in NOT_COMPANIES:
            raise ValueError(f"'{value}' is not a company name")
        if JOB_TEXT.search(value):
            raise ValueError("company looks like a job title")
        return value

    @model_validator(mode="after")
    def salary_must_be_complete(self):
        values = [self.salary_min, self.salary_max, self.currency]
        if any(v is not None for v in values) and None in values:
            raise ValueError("salary must have min, max and currency together")
        if self.salary_min is not None and self.salary_min > self.salary_max:
            raise ValueError("salary_min is larger than salary_max")
        return self