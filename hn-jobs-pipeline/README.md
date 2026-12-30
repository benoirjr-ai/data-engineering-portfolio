# Tech Job Market Tracker

A daily pipeline that turns Hacker News' monthly "Who is hiring?" threads into job market data:
which skills are in demand, what they pay, and how many jobs are remote. Recruiters explore the
results in a filterable dashboard and export them to CSV.

It was built to a brief from a fictional client, a 15-person tech recruiting agency whose
recruiters don't write SQL. One rule shaped most decisions: **if a value looks wrong, leave it
out rather than show it wrong.**

![Dashboard with filters, key numbers and skill trends](docs/dashboard.png)

**Live dashboard:** https://hn-job-market-tracker.streamlit.app/. Free Streamlit apps sleep when unused, so the first visit may
take about 30 seconds to wake it.

## Contents

- [What the data says](#what-the-data-says)
- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Commands and settings](#commands-and-settings)
- [Data model](#data-model)
- [What gets left out](#what-gets-left-out)
- [Daily run](#daily-run)
- [Deploying the dashboard](#deploying-the-dashboard)
- [What to do when it breaks](#what-to-do-when-it-breaks)
- [Tests](#tests)
- [Design decisions](#design-decisions)
- [Limitations](#limitations)

## What the data says

From 2,927 job posts, January to December 2026 (snapshot taken 23 December 2026):

- **Python is the most requested skill** (26% of posts), then TypeScript and React (24% each).
- **Rust demand is flat, not growing.** It stayed between 8% and 11% of posts from January to
  November. December is lower, but that is one month.
- **There is no clear return to the office.** Remote work was offered in 49% to 57% of posts every month.
- **The median US dollar salary is $186,500**, using the midpoint of each range (629 posts).
  Posts mentioning LLMs have the highest median of the common skills, at $200,000 (109 posts).

## How it works

```
Hacker News API
      |
      v
   extract  -->  raw_posts          every post, exactly as received
      |
      v
  transform -->  postings, posting_skills     clean, validated rows
      |     -->  rejects                      posts set aside, with the reason
      v
  dashboard      filters, charts, CSV export
```

1. **Extract** finds the monthly threads and downloads only the posts it doesn't have yet.
2. **Transform** rebuilds the clean tables from the raw posts every time. When the parser
   improves, old posts improve too, with nothing to download again.
3. **Every run is recorded** in the `runs` table with its counts, parse rate and any error.

**Stack:** Python, SQLite, httpx, BeautifulSoup, pydantic, pandas, Streamlit, Altair, GitHub Actions.

## Quick start

You need [uv](https://docs.astral.sh/uv/) and Git. uv installs the right Python version (3.15 or later) for you.

```bash
git clone https://github.com/benoirjr-ai/data-engineering-portfolio.git
cd data-engineering-portfolio/hn-jobs-pipeline
uv sync
```

Download the latest database, then rebuild the clean tables with your copy of the code:

```bash
curl -L --create-dirs -o data/jobs.db https://github.com/benoirjr-ai/data-engineering-portfolio/releases/download/hn-jobs-data/jobs.db
uv run jobpipe transform
```

On Windows PowerShell, type `curl.exe` instead of `curl`, which can be a shortcut for a different command.

Open the dashboard:

```bash
uv run streamlit run dashboard/app.py
```

To collect everything yourself instead of downloading the database, run
`uv run jobpipe run --months 12`. The first run takes about an hour because requests are
deliberately spaced out. Later runs only fetch new posts.

## Commands and settings

Run these from the `hn-jobs-pipeline` folder.

| Command | What it does |
|---|---|
| `uv run jobpipe run --months 12` | Extract, then transform. This is what the daily job runs. |
| `uv run jobpipe extract --months 1` | Only download new posts from the latest thread |
| `uv run jobpipe transform` | Only rebuild the clean tables; no internet needed |

Defaults work without any setup. To change one, set an environment variable:

| Variable | Default | Meaning |
|---|---|---|
| `DB_PATH` | `data/jobs.db` | Where the database is stored |
| `REQUEST_DELAY` | `0.5` | Seconds to wait before each request |
| `MAX_RETRIES` | `3` | Attempts per request before giving up |
| `TIMEOUT` | `15` | Seconds to wait for a response |
| `MIN_PARSE_RATE` | `0.85` | The run fails below this share of accepted posts |
| `MAX_THREAD_AGE_DAYS` | `40` | The run fails if the newest thread is older than this |

`HN_API_BASE` and `USER_AGENT` can also be changed; see `src/jobpipe/config.py`. The dashboard also
reads `DATA_URL`; see [Deploying the dashboard](#deploying-the-dashboard).

## Data model

| Table | One row per | Notes |
|---|---|---|
| `threads` | Monthly thread | |
| `raw_posts` | Post | Original JSON, never changed after it is saved |
| `postings` | Accepted job post | Company, role, seniority, location, work mode, job type, salary range |
| `posting_skills` | Skill in a post | 20 tracked skills, listed in `SKILLS` in `transform.py` |
| `rejects` | Post set aside | Reason and first line, with email addresses masked |
| `runs` | Pipeline run | Status, counts, parse rate, error |

`postings` never stores the post's full text or the author's username. `raw_posts` keeps the
original API response, which includes both.

## What gets left out

| Value | Rule |
|---|---|
| Whole post | Rejected if the first line has no `\|` separators, or if the company looks like a job title, is not a name ("SEEKING WORK") or is not 2 to 80 characters long |
| Salary | Kept only for clear yearly base ranges in USD, EUR or GBP. Hourly, monthly, total compensation, single figures and other currencies are blank. |
| Seniority | Kept only when the title names one level. "Senior/Staff Engineer" is blank. |
| Role | Links and long sentences are not accepted as job titles |

In the same snapshot, 87.6% of live posts were accepted. Of those, 80% have a location, 73% a
role, 25% a seniority level and 24% a salary.

The parse rate shows how many posts were accepted. It does not measure whether every field is correct.

## Daily run

[GitHub Actions](../.github/workflows/hn-jobs-daily.yml) runs the pipeline every day at 13:17 UTC:

1. Download `jobs.db` from the [`hn-jobs-data` release](https://github.com/benoirjr-ai/data-engineering-portfolio/releases/tag/hn-jobs-data).
2. Run the pipeline for the last 12 threads.
3. Upload the updated database, only if everything succeeded.

A failed run never replaces the last good database. If the pipeline itself failed, its database is
saved in the same release as `jobs-failed.db`.

GitHub emails failure notices for scheduled runs to the person who last edited the schedule, as
long as Actions notifications are on in their GitHub settings. Whoever takes over this project
should check that those emails reach them.

## Deploying the dashboard

The dashboard can be hosted for free on [Streamlit Community Cloud](https://share.streamlit.io).
Create an app from this repository with these settings:

| Setting | Value |
|---|---|
| Branch | `main` |
| Main file path | `hn-jobs-pipeline/dashboard/app.py` |
| Python version (Advanced settings) | 3.15 |
| Secrets (Advanced settings) | `DATA_URL = "https://github.com/benoirjr-ai/data-engineering-portfolio/releases/download/hn-jobs-data/jobs.db"` |

Dependencies are installed from `dashboard/requirements.txt`. When `DATA_URL` is set, the dashboard
downloads that database and refreshes it at most once an hour. Without it, the dashboard reads `DB_PATH`.

## What to do when it breaks

Open the **Actions** tab on GitHub, choose **hn-jobs-pipeline daily run**, open the failed run and
read the last error.

| What you see | What it means | What to do |
|---|---|---|
| `ConnectError`, `ReadTimeout` or `status 503` | Hacker News was slow or down | Click **Re-run jobs**. Posts missed today are collected next time. |
| `No 'Who is hiring?' threads found` or `Newest hiring thread is … days old` | The thread title may have changed | Compare the title on Hacker News with `HIRING_TITLE` in `extract.py` |
| `Parse rate … is below the 85% target` | Posts are being written in a new way | Check the reject reasons (below), then update the rules in `transform.py` |
| Failure in **Download the latest database** | GitHub could not provide the file | Re-run the job. The saved database has not been touched. |
| No runs for several days | GitHub pauses schedules in public repositories after 60 days without activity | In the **Actions** tab, open the workflow and click **Enable workflow** |
| Dashboard says "No data yet" | There is no database in `data/`, or it was started from another folder | Follow the [quick start](#quick-start) from the `hn-jobs-pipeline` folder |

To see why posts were rejected, open **About the data** at the bottom of the dashboard, or run:

```bash
uv run python -c "import sqlite3; [print(r) for r in sqlite3.connect('data/jobs.db').execute('SELECT reason, COUNT(*) FROM rejects GROUP BY reason ORDER BY 2 DESC')]"
```

To investigate a failed daily run, download `jobs-failed.db` from the release and save it as `data/jobs.db` first.

**Changing a parsing rule safely:** add a test with the real example to `tests/test_transform.py`,
change the rule, run the tests, then run `uv run jobpipe transform`.

## Tests

```bash
uv run pytest
```

The tests use a fake API, so they need no internet. They also run on GitHub for every push that
changes this project.

## Design decisions

- **SQLite and GitHub Actions, not a warehouse and Airflow.** At about 4,000 posts a year, one
  file and one scheduled job are free and simple enough for a junior Python developer to maintain.
- **Raw data is kept separately**, so a parser mistake can always be fixed without data loss.
- **Rules, not machine learning.** Rules are predictable, testable and easy to correct.

[docs/decisions.md](docs/decisions.md) explains why only `|` is accepted as a separator and why
the database is stored in a GitHub release.

## Limitations

- Hacker News leans towards startups and remote-friendly companies, so this is not the whole job market.
- Each post is saved once. Later edits or deletions on Hacker News are not picked up.
- A post listing several jobs is stored as one row, with the first role and first clear salary found.
- Companies that post every month are counted once per month.
- The hosted dashboard is deployed through Streamlit Community Cloud and reads the released database
  through the `DATA_URL` secret, so it is only as fresh as the last successful daily run.
