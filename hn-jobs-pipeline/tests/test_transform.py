import pytest

from jobpipe import db

from jobpipe.transform import html_to_text, transform_all
from jobpipe.transform import (
     is_live,
     header_parts,
     clean_company,
     parse_salary,
     parse_seniority,
     find_skills
)

SAMPLE = ('Evenstamp (<a href="https:&#x2F;&#x2F;evenstamp.com" rel="nofollow">https:&#x2F;&#x2F;evenstamp.com</a>)'
          ' | [Systems &#x2F; Security Engineer] | REMOTE<p>We&#x27;re hiring &amp; growing.'
          '<p>Apply: <a href="https:&#x2F;&#x2F;x.com&#x2F;jobs&#x2F;123">https:&#x2F;&#x2F;x.com&#x2F;jo...</a>')


def test_header_is_first_line():
    first_line = html_to_text(SAMPLE).split("\n")[0]
    assert first_line == "Evenstamp (https://evenstamp.com) | [Systems / Security Engineer] | REMOTE"


def test_entities_are_decoded_and_links_are_full():
    text = html_to_text(SAMPLE)
    assert "We're hiring & growing." in text
    assert "https://x.com/jobs/123" in text
    assert "..." not in text


def test_empty_post():
    assert html_to_text(None) == ""


def test_is_live_skips_deleted_and_dead():
    assert is_live({"text": "Acme | Engineer"})
    assert not is_live({"deleted": True})
    assert not is_live({"dead": True, "text": "[dead]"})
    assert not is_live({"text": ""})


def test_header_parts_splits_and_drops_empties():
    text = "Revieve | Senior Infrastructure Engineer | REMOTE | Full-time |\nWe build..."
    assert header_parts(text) == ["Revieve", "Senior Infrastructure Engineer", "REMOTE", "Full-time"]


def test_header_parts_none_without_pipes():
    assert header_parts("We're hiring at Foo Labs! DM me") is None


def test_clean_company_removes_urls():
    assert clean_company("Evenstamp (https://evenstamp.com)") == "Evenstamp"
    assert clean_company("Don't Use This Code: https://dutc.io") == "Don't Use This Code"
    assert clean_company("Revieve") == "Revieve"


from jobpipe.transform import parse_header


def test_parse_header_remote_job():
    result = parse_header(["Revieve", "Senior Infrastructure Engineer", "REMOTE", "Full-time"])
    assert result["company"] == "Revieve"
    assert result["role"] == "Senior Infrastructure Engineer"
    assert result["remote"] is True
    assert result["job_type"] == "full-time"
    assert result["location"] is None


def test_parse_header_location_before_role():
    result = parse_header(["Prior Labs", "Berlin / Freiburg / NYC", "ONSITE", "Full-time", "Multiple Roles"])
    assert result["location"] == "Berlin / Freiburg / NYC"
    assert result["role"] == "Multiple Roles"
    assert result["onsite"] is True


def test_salary_is_not_a_location():
    result = parse_header(["Braid Technologies", "DevOps Engineer", "$110k–$135k + equity", "Austin, TX"])
    assert result["location"] == "Austin, TX"


def test_salary_k_range():
    assert parse_salary("Acme | $160k-$190k | Remote") == {"salary_min": 160000, "salary_max": 190000, "currency": "USD"}


def test_salary_full_numbers_and_shared_k():
    assert parse_salary("$162,000 - $216,000")["salary_min"] == 162000
    assert parse_salary("$100-120k")["salary_min"] == 100000


def test_salary_rejects_doubtful_values():
    assert parse_salary("$80-100/hr contract") is None
    assert parse_salary("$180k–$250k CAD") is None
    assert parse_salary("We raised $10M-$20M") is None
    assert parse_salary("Competitive salary") is None


def test_skills():
    assert find_skills("We use Python, Go, React and Postgres.") == ["go", "postgres", "python", "react"]
    assert find_skills("Go to our site! JavaScript only.") == ["javascript"]


def test_salary_with_en_dash():
    assert parse_salary("$80K\u2013$120K + equity")["salary_max"] == 120000
    assert parse_salary("\u20ac100\u2013140k")["currency"] == "EUR"


def test_transform_all_sorts_posts_and_is_repeatable(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    db.upsert_thread(conn, 1, "Ask HN: Who is hiring? (December 2026)", "2026-12", db.now_utc())
    posts = [
        {"id": 10, "time": 1764600000, "text": "Acme | Senior Python Engineer | Remote | $150k-$180k"},
        {"id": 11, "time": 1764600000, "text": "Just saying hi to everyone"},
        {"id": 12, "time": 1764600000, "deleted": True},
    ]
    for post in posts:
        db.save_raw_post(conn, post, 1)
    conn.commit()

    expected = {"accepted": 1, "rejected": 1, "skipped": 1}
    assert transform_all(conn) == expected
    assert transform_all(conn) == expected  # a second run gives the same result, no duplicates

    row = conn.execute("SELECT company, salary_min, remote FROM postings").fetchone()
    assert (row["company"], row["salary_min"], row["remote"]) == ("Acme", 150000, 1)
    skills = [r["skill"] for r in conn.execute("SELECT skill FROM posting_skills")]
    assert skills == ["python"]


@pytest.mark.parametrize("part", ["Remote (US)", "NYC area (hybrid)"])
def test_location_is_kept_next_to_work_mode(part):
    assert parse_header(["Acme", "Engineer", part])["location"] == part


def test_urls_and_sentences_are_not_roles():
    parts = ["Acme", "https://acme.com/open-roles", "Backend Engineer https://acme.com/jobs"]
    assert parse_header(parts)["role"] == "Backend Engineer"
    assert parse_header(["Acme", "We hire engineers " * 10])["role"] is None


def test_not_remote_is_not_remote():
    assert parse_header(["Acme", "ONSITE (in person, not remote)"])["remote"] is False


@pytest.mark.parametrize("text", [
    "C$120k-140k", "CAD $120k-$150k", "AUD$120k-150k", "CA$145K-215K",
    "$280K-$330K TC", "$225K-$335K USD/year OTE", "Total comp: $150k-$250k", "$150-$180K total annual comp",
    "$20k-$30k/month",
])
def test_unclear_salaries_are_left_out(text):
    assert parse_salary(text) is None


@pytest.mark.parametrize("text", [
    "$150k-$200k | CA", "US$150k-$200k", "$75-150/hour, or $150k-$200k",
    "$150k-$200k base + bonus, OTE $300k", "$150k-$200k + OTE $300k",
])
def test_clear_salaries_are_kept(text):
    assert parse_salary(text) == {"salary_min": 150000, "salary_max": 200000, "currency": "USD"}


def test_go_needs_context():
    assert find_skills("Python and Go.") == ["go", "python"]
    assert find_skills("Go and Rust") == ["go", "rust"]
    assert find_skills("Ready, Go to our site. Go-to-market") == []


@pytest.mark.parametrize("role, expected", [
    ("Senior Backend Engineer", "senior"), ("Sr. Engineer", "senior"), ("Principal Engineer", "staff"),
    ("Head of Product", "lead"), ("Software Engineer", None), (None, None),
    ("Senior/Staff Engineer", None), ("Chief of Staff", None), ("Member of Technical Staff", None),
])
def test_seniority_needs_one_clear_level(role, expected):
    assert parse_seniority(role) == expected
