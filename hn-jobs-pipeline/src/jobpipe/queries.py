import pandas as pd

POSTING_COLUMNS = (
    "id, month, company, role, seniority, location, remote, hybrid, onsite, job_type, salary_min, salary_max, currency"
)


def load_postings(conn):
    df = pd.read_sql_query(f"SELECT {POSTING_COLUMNS} FROM postings", conn)
    for column in ("remote", "hybrid", "onsite"):
        df[column] = df[column].astype(bool)
    return df


def load_skills(conn):
    return pd.read_sql_query("SELECT posting_id, skill FROM posting_skills", conn)


def add_skill_names(postings, skills):
    """Add a readable 'skills' column, e.g. "go, python"."""
    names = skills.sort_values("skill").groupby("posting_id")["skill"].agg(", ".join)
    return postings.assign(skills=postings["id"].map(names).fillna(""))


def load_last_run(conn):
    row = conn.execute(
        """
        SELECT finished_at, accepted, rejected, parse_rate
        FROM runs
        WHERE status = 'success' AND command IN ('run', 'transform')
        ORDER BY id DESC LIMIT 1
        """
    ).fetchone()
    return dict(row) if row else None


def filter_postings(df, months, job_types=(), work_modes=(), search="", seniority=()):
    result = df[df["month"].between(months[0], months[1])]
    if job_types:
        result = result[result["job_type"].isin(job_types)]
    if work_modes:
        result = result[result[list(work_modes)].any(axis=1)]
    if seniority:
        result = result[result["seniority"].isin(seniority)]
    for word in search.split():  # every word must appear, in any order
        text = result["role"].fillna("") + " " + result["company"]
        result = result[text.str.contains(word, case=False, regex=False)]
    return result


def with_any_skill(df, skills, chosen):
    if not chosen:
        return df
    return df[df["id"].isin(skills.loc[skills["skill"].isin(chosen), "posting_id"])]


def median_usd_salary(df):
    usd = df[df["currency"] == "USD"]
    midpoints = (usd["salary_min"] + usd["salary_max"]) / 2
    return midpoints.median(), len(usd)


def skill_share_by_month(postings, skills, chosen):
    totals = postings.groupby("month").size().rename("total").reset_index()
    tagged = skills[skills["skill"].isin(chosen)].merge(
        postings[["id", "month"]], left_on="posting_id", right_on="id"
    )
    counts = tagged.groupby(["month", "skill"]).size().rename("posts").reset_index()
    grid = totals.merge(pd.DataFrame({"skill": list(chosen)}), how="cross")
    result = grid.merge(counts, on=["month", "skill"], how="left").fillna({"posts": 0})
    result["share"] = result["posts"] / result["total"]
    return result


def top_skills(postings, skills, n=10):
    tagged =skills[skills["posting_id"].isin(postings["id"])]
    counts = tagged.groupby("skill").size().rename("posts").reset_index()
    counts["share"] = counts["posts"] / len(postings)
    return counts.sort_values("posts", ascending=False).head(n)


def work_mode_share_by_month(postings):
    shares = postings.groupby("month")[["remote", "hybrid", "onsite"]].mean().reset_index()
    return shares.melt(id_vars="month", var_name="mode", value_name="share")


def salary_by_skill(postings, skills, currency, min_posts=5):
    paid = postings[postings["currency"] == currency]
    tagged = skills.merge(paid[["id", "salary_min", "salary_max"]], left_on="posting_id", right_on="id")
    tagged["midpoint"] = (tagged["salary_min"] + tagged["salary_max"]) / 2
    summary = tagged.groupby("skill")["midpoint"].agg(median="median", posts="size").reset_index()
    return summary[summary["posts"] >= min_posts].sort_values("median", ascending=False)


def load_reject_summary(conn):
    return pd.read_sql_query(
        "SELECT reason, COUNT(*) AS posts FROM rejects GROUP BY reason ORDER BY posts DESC", conn
    )