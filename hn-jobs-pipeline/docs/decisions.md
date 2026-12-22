# Architectural Decisions

## 1. Header separator: `|` only (Dec 2026)

Dash separators would add ~3 correct posts but ~2 with a wrong company name.
Client prefers accuracy over completeness, so we stay strict. Revisit if reject rate grows.

## 2. Store SQLite database as a GitHub Release asset, not in Git (Dec 2026)

- **Status:** Accepted
- **Context:** GitHub Actions runners are ephemeral—each run starts from a clean machine and discards local files afterward. The daily `hn-jobs-pipeline` workflow needs to persist `data/jobs.db` between incremental runs (and make it downloadable later for the dashboard) without forcing a full backfill every day.
- **Decision:** Store `jobs.db` as an asset attached to the `hn-jobs-data` GitHub Release (downloaded at the start of a run and re-uploaded with `--clobber` on success), rather than committing it to the repository.
- **Alternatives considered:**
  - **Committing `jobs.db` to Git:** Rejected because daily binary commits bloat the portfolio repository's history permanently.
  - **GitHub Actions cache:** Rejected because cache entries can be evicted and are not durable storage.
  - **GitHub Actions artifacts:** Rejected because artifacts expire rather than serving as a stable latest snapshot.
- **Consequences & trade-offs:**
  - **Pros:** Keeps Git history clean; failed runs skip upload so a broken database never overwrites the last known-good release asset; gives the Streamlit dashboard a direct download target.
  - **Cons / operational risk:** Because daily runs do not commit to the repo, they do not count as repository activity. GitHub pauses scheduled workflows in public repositories after 60 days of inactivity (after an email warning). Recovery is one click on **Enable workflow** in the **Actions** tab, and pushing commits to any project in the portfolio repo resets the 60-day timer.