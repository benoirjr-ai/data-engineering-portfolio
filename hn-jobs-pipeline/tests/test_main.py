import argparse
from types import SimpleNamespace

import pytest

from jobpipe import db
from jobpipe.__main__ import positive_int, run_transform


def test_months_must_be_positive():
    assert positive_int("12") == 12
    with pytest.raises(argparse.ArgumentTypeError):
        positive_int("0")


def test_low_parse_rate_fails_but_keeps_rejects(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    db.upsert_thread(conn, 1, "Ask HN: Who is hiring? (December 2026)", "2026-12", db.now_utc())
    db.save_raw_post(conn, {"id": 10, "time": 1764600000, "text": "Just saying hi"}, 1)
    conn.commit()

    with pytest.raises(RuntimeError, match="Parse rate"):
        run_transform(conn, SimpleNamespace())
    assert conn.execute("SELECT COUNT(*) FROM rejects").fetchone()[0] == 1


def test_old_database_gets_new_columns(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    conn.execute("ALTER TABLE postings DROP COLUMN seniority")
    db.migrate(conn)
    assert "seniority" in {row["name"] for row in conn.execute("PRAGMA table_info(postings)")}
