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
"""


def connect(db_path: Path) -> sqlite3.Connection:

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.Connection(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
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


def start_run(conn):
    cur = conn.execute("INSERT INTO runs (started_at, status) VALUES (?, 'running')", (now_utc(),))
    conn.commit()
    return cur.lastrowid


def finish_run(conn, run_id, status, threads_seen=0, posts_new=0, error=None):
    conn.execute(
        "UPDATE runs SET finished_at = ?, status = ?, threads_seen = ?, posts_new = ?, error = ? WHERE id = ?",
        (now_utc(), status, threads_seen, posts_new, error, run_id),
    )
    conn.commit()