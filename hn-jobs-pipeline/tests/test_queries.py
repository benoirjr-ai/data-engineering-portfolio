import pandas as pd

from jobpipe.queries import (
    add_skill_names, filter_postings, median_usd_salary, salary_by_skill, skill_share_by_month, with_any_skill
)

DF = pd.DataFrame({
    "month": ["2026-01", "2026-02", "2026-02"],
    "company": ["Acme", "Foo", "Bar"],
    "role": ["Senior Backend Engineer", None, "Designer"],
    "seniority": ["senior", None, None],
    "job_type": ["full-time", "contract", "full-time"],
    "remote": [True, False, False],
    "hybrid": [False, False, True],
    "onsite": [False, True, False],
    "salary_min": [150000, None, 100000],
    "salary_max": [190000, None, 120000],
    "currency": ["USD", None, "EUR"],
})


def test_month_and_search_filters():
    assert len(filter_postings(DF, ("2026-02", "2026-02"))) == 2
    assert list(filter_postings(DF, ("2026-01", "2026-02"), search="backend")["company"]) == ["Acme"]


def test_work_mode_filter_matches_any():
    result = filter_postings(DF, ("2026-01", "2026-02"), work_modes=["remote", "hybrid"])
    assert list(result["company"]) == ["Acme", "Bar"]


def test_median_salary_ignores_other_currencies():
    median, count = median_usd_salary(DF)
    assert (median, count) == (170000, 1)


def test_skill_share_fills_missing_months_with_zero():
    postings = pd.DataFrame({"id": [1, 2, 3], "month": ["2026-01", "2026-01", "2026-02"]})
    skills = pd.DataFrame({"posting_id": [1, 2], "skill": ["rust", "python"]})
    result = skill_share_by_month(postings, skills, ["rust"])
    assert list(result["share"]) == [0.5, 0.0]  # Jan: 1 of 2 posts; Feb: none, but still a row


def test_salary_by_skill_one_currency_and_min_posts():
    postings = pd.DataFrame({
        "id": [1, 2, 3],
        "salary_min": [100000, 200000, 50000],
        "salary_max": [120000, 220000, 60000],
        "currency": ["USD", "USD", "EUR"],
    })
    skills = pd.DataFrame({"posting_id": [1, 2, 3], "skill": ["python", "python", "python"]})
    result = salary_by_skill(postings, skills, "USD", min_posts=2)
    assert list(result["median"]) == [160000]   # midpoints 110k and 210k; the EUR post is ignored
    assert salary_by_skill(postings, skills, "USD", min_posts=3).empty  # only 2 USD posts: hidden


def test_search_matches_words_in_any_order():
    result = filter_postings(DF, ("2026-01", "2026-02"), search="engineer senior")
    assert list(result["company"]) == ["Acme"]


def test_seniority_filter():
    result = filter_postings(DF, ("2026-01", "2026-02"), seniority=["senior"])
    assert list(result["company"]) == ["Acme"]


def test_skill_filter_and_skills_column():
    postings = pd.DataFrame({"id": [1, 2]})
    skills = pd.DataFrame({"posting_id": [1, 1], "skill": ["python", "go"]})
    assert list(add_skill_names(postings, skills)["skills"]) == ["go, python", ""]
    assert list(with_any_skill(postings, skills, ["go", "rust"])["id"]) == [1]
    assert len(with_any_skill(postings, skills, [])) == 2
