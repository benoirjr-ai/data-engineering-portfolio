import os
import sys
import tempfile
from pathlib import Path

import altair as alt
import httpx
import streamlit as st

# Streamlit Community Cloud does not install the jobpipe package, so point Python at its source.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from jobpipe import config, db, queries  # noqa: E402
from jobpipe.transform import SENIORITY  # noqa: E402

st.set_page_config(page_title="HN Job Market Tracker", layout="wide")


def download_database(url):
    response = httpx.get(url, follow_redirects=True, timeout=60)
    response.raise_for_status()
    path = Path(tempfile.gettempdir()) / "jobs.db"
    path.write_bytes(response.content)
    return path


@st.cache_data(ttl=3600)
def load_data():
    url = os.getenv("DATA_URL")
    conn = db.connect(download_database(url) if url else config.DB_PATH)
    try:
        return (
            queries.load_postings(conn),
            queries.load_skills(conn),
            queries.load_last_run(conn),
            queries.load_reject_summary(conn),
        )
    finally:
        conn.close()


postings, skills, last_run, reject_summary = load_data()

st.title("Tech Job Market Tracker")
st.caption("Job posts from Hacker News' monthly \"who is hiring?\" threads, updated daily.")

if postings.empty:
    st.warning("No data yet. Run 'uv run jobpipe run --months 12' first.")
    st.stop()


# Sidebar filters
months = sorted(postings["month"].unique())
st.sidebar.header("Filters")
month_range = st.sidebar.select_slider("Months", options=months, value=(months[0], months[-1]))
seniority = st.sidebar.multiselect(
    "Seniority", [level for level in SENIORITY if level in set(postings["seniority"].dropna())],
    help="Only posts whose job title names one clear level.",
)
skill_filter = st.sidebar.multiselect("Skills", sorted(skills["skill"].unique()),
                                      help="Posts that mention any of these skills.")
job_types = st.sidebar.multiselect("Job type", sorted(postings["job_type"].dropna().unique()))
work_modes = st.sidebar.multiselect("Work mode", ["remote", "hybrid", "onsite"])
search = st.sidebar.text_input("Search role or company", placeholder="e.g. senior backend")

before_skills = queries.filter_postings(postings, month_range, job_types, work_modes, search, seniority)
filtered = queries.with_any_skill(before_skills, skills, skill_filter)

# KPI tiles
median_salary, salary_count = queries.median_usd_salary(filtered)
col1, col2, col3, col4 = st.columns(4)
col1.metric("Job posts", f"{len(filtered):,}")
col2.metric("Offer remote", f"{filtered['remote'].mean():.0%}" if len(filtered) else "-")
col3.metric(
    "Median salary (USD)",
    f"${median_salary:,.0f}" if salary_count >= 5 else "-",
    help=f"Midpoint of the posted range. Based on {salary_count} posts with a USD salary range.",
)
col4.metric("Data updated", last_run["finished_at"][:10] if last_run else "never")

BLUE = "#257de0"
MODE_COLORS = {"remote": "#257de0", "hybrid": "#f47230", "onsite": "#00b894"}

if filtered.empty:
    st.info("No posts match these filters.")
    st.stop()

# 1. Skill trends
st.subheader("Is demand for a skill growing?")
all_skills = queries.top_skills(postings, skills, n=50)["skill"].tolist()
chosen = st.multiselect("Skills to compare", all_skills,
                        default=all_skills[:3], max_selections=6)
if chosen:
    # Skip the skill filter here: among Rust posts, Rust is always 100%.
    trend = queries.skill_share_by_month(before_skills, skills, chosen)
    trend_chart = (
        alt.Chart(trend)
        .mark_line(point=alt.OverlayMarkDef(size=60, color=BLUE),
                   strokeWidth=2, color=BLUE)
        .encode(
            x=alt.X("month:O", title=None, axis=alt.Axis(labelAngle=-45)),
            y=alt.Y("share:Q", title="% of posts", axis=alt.Axis(format="%")),
            tooltip=[
                alt.Tooltip("skill:N", title="Skill"),
                alt.Tooltip("month:O", title="Month"),
                alt.Tooltip("share:Q", title="Share of posts", format=".1%"),
                alt.Tooltip("posts:Q", title="Posts"),
                alt.Tooltip("total:Q", title="All posts that month"),
            ],
        )
        .properties(width=220, height=160)
        .facet(facet=alt.Facet("skill:N", title=None), columns=3)
    )
    st.altair_chart(trend_chart, width="content")
    st.caption("Share of job posts mentioning each skill, so busy and quiet months compare fairly. "
               "The Skills filter does not apply to this chart.")


# 2. Top skills
left, right = st.columns(2)
with left:
    st.subheader("Top skills")
    top = queries.top_skills(filtered, skills, n=10)
    bars = (
        alt.Chart(top)
        .mark_bar(color=BLUE, cornerRadiusEnd=4)
        .encode(
            x=alt.X("share:Q", title="% of posts", axis=alt.Axis(format="%")),
            y=alt.Y("skill:N", sort="-x", title=None),
            tooltip=[
                alt.Tooltip("skill:N", title="Skill"),
                alt.Tooltip("share:Q", title="Share of posts", format=".1%"),
                alt.Tooltip("posts:Q", title="Posts"),
            ],
        )
        .properties(height=320)
    )
    st.altair_chart(bars, width="stretch")

# 3. Work mode trend
with right:
    st.subheader("Remote, hybrid or onsite?")
    modes = queries.work_mode_share_by_month(filtered)
    mode_chart = (
        alt.Chart(modes)
        .mark_line(point=alt.OverlayMarkDef(size=60), strokeWidth=2)
        .encode(
            x=alt.X("month:O", title=None, axis=alt.Axis(labelAngle=-45)),
            y=alt.Y("share:Q", title="% of posts", axis=alt.Axis(format="%")),
            color=alt.Color(
                "mode:N",
                title="Work mode",
                scale=alt.Scale(domain=list(MODE_COLORS), range=list(MODE_COLORS.values())),
                legend=alt.Legend(orient="top"),
            ),
            tooltip=[
                alt.Tooltip("mode:N", title="Work mode"),
                alt.Tooltip("month:O", title="Month"),
                alt.Tooltip("share:Q", title="Share of posts", format=".1%"),
            ],
        )
        .properties(height=320)
    )
    st.altair_chart(mode_chart, width="stretch")
    st.caption("A post can offer more than one mode (e.g. hybrid or remote), so lines can add up to more than 100%.")

# 4. Salary by skill
st.subheader("What does each skill pay?")
currencies = filtered["currency"].dropna().value_counts().index.tolist()
if not currencies:
    st.info("No posts with a salary range match these filters.")
else:
    currency = st.radio("Currency", currencies, horizontal=True)
    pay = queries.salary_by_skill(filtered, skills, currency)
    if pay.empty:
        st.info(f"No skill has 5 or more posts with a {currency} salary for these filters.")
    else:
        pay_chart = (
            alt.Chart(pay)
            .mark_bar(color=BLUE, cornerRadiusEnd=4)
            .encode(
                x=alt.X("median:Q", title=f"Median salary ({currency})", axis=alt.Axis(format=",.0f")),
                y=alt.Y("skill:N", sort="-x", title=None),
                tooltip=[
                    alt.Tooltip("skill:N", title="Skill"),
                    alt.Tooltip("median:Q", title=f"Median ({currency})", format=",.0f"),
                    alt.Tooltip("posts:Q", title="Posts with a salary"),
                ],
            )
            .properties(height=max(120, 28 * len(pay)))
        )
        st.altair_chart(pay_chart, width="stretch")
    st.caption(
        "Midpoint of each posted annual range, then the median per skill. "
        "Only skills with 5+ salaried posts are shown, and currencies are never mixed."
    )

# 5. Job browser
st.subheader("Browse jobs")
table = queries.add_skill_names(filtered, skills).sort_values("month", ascending=False).assign(
    link="https://news.ycombinator.com/item?id=" + filtered["id"].astype(str)
)[["month", "company", "role", "seniority", "skills", "location", "remote", "hybrid", "onsite",
   "job_type", "salary_min", "salary_max", "currency", "link"]]
st.dataframe(
    table,
    hide_index=True,
    column_config={"link": st.column_config.LinkColumn("HN post", display_text="Open")},
)
st.download_button(
    "Download CSV",
    table.to_csv(index=False),
    file_name="hn_jobs.csv",
    mime="text/csv",
)

# 6. About the data
with st.expander("About the data"):
    if last_run:
        st.markdown(
            f"- **Last update:** {last_run['finished_at'][:16].replace('T', ' ')} UTC\n"
            f"- **Parse success rate:** {last_run['parse_rate']:.1%} "
            f"({last_run['accepted']:,} posts parsed, {last_run['rejected']:,} set aside)"
        )
    st.markdown(
        "- **Source:** Hacker News \"Who is hiring?\" threads, via the official HN API.\n"
        "- **Salaries:** only clear annual base ranges in USD, EUR or GBP. Hourly, total compensation, single values and other currencies are left out.\n"
        "- **Limitations:** HN leans towards startups and remote-friendly tech companies. "
        "The current month is still filling up, so its numbers can move."
    )
    st.markdown("**Posts set aside, by reason**")
    st.dataframe(reject_summary, hide_index=True)