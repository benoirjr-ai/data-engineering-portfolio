import json
import sqlite3

from pathlib import Path
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS threads (
    id          INTEGER PRIMARY KEY,
    title       TEXT NOT NULL,
    month       TEXT NOT NULL,
    posted_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS raw_posts 
(
    id          INTEGER PRIMARY KEY,
    thread_id   INTEGER NOT NULL
REFERENCES threads(id),
    payload     TEXT NOT NULL,
    fetched_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at   TEXT NOT NULL,
    finished_at  TEXT,
    status       TEXT NOT NULL,
    threads_seen INTEGER DEFAULT 0,
    posts_new    INTEGER DEFAULT 0,
    error        TEXT
);

CREATE TABLE IF NOT EXISTS postings (
    id             INTEGER PRIMARY KEY REFERENCES raw_posts(id),
    thread_id      INTEGER NOT NULL REFERENCES threads(id),
    month          TEXT NOT NULL,
    posted_at      TEXT NOT NULL,
    company        TEXT NOT NULL,
    role           TEXT,
    seniority      TEXT,
    location       TEXT,
    remote         INTEGER NOT NULL,
    hybrid         INTEGER NOT NULL,
    onsite         INTEGER NOT NULL,
    job_type       TEXT,
    salary_min     INTEGER,
    salary_max     INTEGER,
    currency       TEXT,
    transformed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS posting_skills (
    posting_id INTEGER NOT NULL REFERENCES postings(id),
    skill      TEXT NOT NULL,
    PRIMARY KEY (posting_id, skill)
);

CREATE TABLE IF NOT EXISTS rejects (
    id             INTEGER PRIMARY KEY REFERENCES raw_posts(id),
    thread_id      INTEGER NOT NULL REFERENCES threads(id),
    reason         TEXT NOT NULL,
    header         TEXT,
    transformed_at TEXT NOT NULL
);

"""


def connect(db_path: Path) -> sqlite3.Connection:

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.Connection(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    migrate(conn)
    return conn


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def upsert_thread(conn, thread_id, title, month, posted_at):
    conn.execute(
        """
        INSERT INTO threads (id, title, month, posted_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET title = excluded.title
        """,
        (thread_id, title, month, posted_at),
    )


def save_raw_post(conn, post, thread_id):
    conn.execute(
        "INSERT OR IGNORE INTO raw_posts" \
        "(id, thread_id, payload, fetched_at)" \
        "VALUES (?, ?, ?, ?)",
        (post["id"], thread_id, json.dumps(post), now_utc()),
    )

def known_post_ids(conn, thread_id):
    rows = conn.execute("SELECT id FROM raw_posts WHERE thread_id = ?", (thread_id,))
    return {row["id"] for row in rows}


def start_run(conn, command):
    cur = conn.execute(
        "INSERT INTO runs (started_at, status, command) VALUES (?, 'running', ?)", (now_utc(), command)
        )
    conn.commit()
    return cur.lastrowid


def finish_run(conn, run_id, status, threads_seen=None, posts_new=None, 
               accepted=None, rejected=None, parse_rate=None, error=None):
    conn.execute(
        """
        UPDATE runs SET finished_at = ?, status = ?, threads_seen = ?, posts_new = ?, 
        accepted = ?, rejected = ?, parse_rate = ?, error = ? 
        WHERE id = ?
        """,
        (now_utc(), status, threads_seen, posts_new, accepted, rejected, parse_rate, error, run_id),
    )
    conn.commit()


def clear_clean_tables(conn):
    conn.execute("DELETE FROM posting_skills")
    conn.execute("DELETE FROM postings")
    conn.execute("DELETE FROM rejects")


def save_posting(conn, posting):
    row = posting.model_dump(exclude={"skills"})
    row["posted_at"] = posting.posted_at.isoformat()
    row["transformed_at"] = now_utc()
    conn.execute(
        """
        INSERT INTO postings (id, thread_id, month, posted_at, company, role, seniority, location,
                              remote, hybrid, onsite, job_type, salary_min, salary_max, currency, transformed_at)
        VALUES (:id, :thread_id, :month, :posted_at, :company, :role, :seniority, :location,
                :remote, :hybrid, :onsite, :job_type, :salary_min, :salary_max, :currency, :transformed_at)
        """,
        row,
    )
    conn.executemany(
        "INSERT INTO posting_skills (posting_id, skill) VALUES (?, ?)",
        [(posting.id, skill) for skill in posting.skills],
    )


def save_reject(conn, post_id, thread_id, reason, header):
    conn.execute(
        "INSERT INTO rejects (id, thread_id, reason, header, transformed_at) VALUES (?, ?, ?, ?, ?)",
        (post_id, thread_id, reason, header, now_utc()),
    )



# Columns added after the first release, so older databases get them too.
NEW_COLUMNS = {
    "runs": {"command": "TEXT", "accepted": "INTEGER", "rejected": "INTEGER", "parse_rate": "REAL"},
    "postings": {"seniority": "TEXT"},
}


def migrate(conn):
    for table, columns in NEW_COLUMNS.items():
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        for name, sql_type in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")
