import pytest
from pydantic import ValidationError

from jobpipe.models import JobPosting

BASE = {"id": 1, "thread_id": 2, "month": "2026-12", "posted_at": 1764600000, "company": "Acme"}


def test_valid_posting():
    posting = JobPosting(**BASE)
    assert posting.posted_at.year == 2025


@pytest.mark.parametrize("bad", [
    {"company": "SEEKING WORK"},
    {"company": "A"},
    {"company": "Senior Python Backend Engineer"},
    {"company": "Location: REMOTE (anywhere)"},
    {"month": "December"},
    {"salary_min": 100000},
    {"salary_min": 200000, "salary_max": 100000, "currency": "USD"},
])
def test_invalid_postings_are_rejected(bad):
    with pytest.raises(ValidationError):
        JobPosting(**{**BASE, **bad})


@pytest.mark.parametrize("name", ["Engineering Square", "RemoteWorks.pro", "Oscilar.com"])
def test_real_companies_with_job_like_names_are_kept(name):
    assert JobPosting(**{**BASE, "company": name}).company == name
