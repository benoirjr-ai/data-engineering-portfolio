from datetime import datetime, timezone

import httpx
import pytest

from jobpipe import db
from jobpipe.extract import check_threads, extract, find_hiring_threads
from jobpipe.hn_client import HNClient

from jobpipe.extract import thread_month


FAKE_HN = {
    "user/whoishiring": {"submitted": [300, 200]},
    "item/300": {"id": 300, "title": "Ask HN: Who wants to be hired? (December 2026)", "time": 1764590400},
    "item/200": {"id": 200, "title": "Ask HN: Who is hiring? (December 2026)",
                 "time": 1764590400, "kids": [201, 202]},
    "item/201": {"id": 201, "text": "Acme | Engineer | Remote", "time": 1764600000},
    "item/202": {"id": 202, "text": "Foo | Designer | NYC", "time": 1764600001},
}


def test_thread_month_reads_hiring_titles():
    assert thread_month("Ask HN: Who is hiring? (December 2026)") == "2026-12"
    assert thread_month("Ask HN: Who is hiring? (January 2027)") == "2027-01"


def test_thread_month_ignores_other_threads():
    assert thread_month("Ask HN: Who wants to be hired? (December 2026)") is None
    assert thread_month("") is None
    assert thread_month(None) is None


def make_fake_client(calls):
    def handler(request):
        key = request.url.path.removeprefix("/v0/").removesuffix(".json")
        calls.append(key)
        return httpx.Response(200, json=FAKE_HN.get(key))
    return HNClient(base_url="https://fake.test/v0", delay=0, transport=httpx.MockTransport(handler))


def test_extract_is_incremental(tmp_path):
    conn = db.connect(tmp_path / "test.db")

    client = make_fake_client([])
    first = extract(conn, client, find_hiring_threads(client, 1))
    assert first == {"threads_seen": 1, "posts_new": 2}

    calls = []
    client = make_fake_client(calls)
    second = extract(conn, client, find_hiring_threads(client, 1))
    assert second == {"threads_seen": 1, "posts_new": 0}
    assert "item/201" not in calls
    assert conn.execute("SELECT COUNT(*) FROM raw_posts").fetchone()[0] == 2


def test_missing_or_old_threads_fail():
    thread = {"time": datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp()}
    check_threads([thread], now=datetime(2027, 1, 4, tzinfo=timezone.utc))
    with pytest.raises(RuntimeError, match="No 'Who is hiring"):
        check_threads([])
    with pytest.raises(RuntimeError, match="days old"):
        check_threads([thread], now=datetime(2027, 2, 1, tzinfo=timezone.utc))


def test_invalid_json_is_retried(monkeypatch):
    monkeypatch.setattr("jobpipe.hn_client.time.sleep", lambda seconds: None)
    responses = [httpx.Response(200, text="<html>oops"), httpx.Response(200, json={"id": 1})]
    transport = httpx.MockTransport(lambda request: responses.pop(0))
    assert HNClient(base_url="https://fake.test", transport=transport).item(1) == {"id": 1}
