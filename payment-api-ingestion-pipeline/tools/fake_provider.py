"""Local fake of the payment provider API, for demos and manual testing.

Speaks the contract PaymentAPIClient expects:

    GET /v1/events?page_size=N[&page_token=T][&updated_since=ISO8601Z]
    Authorization: Bearer <any non-empty token>

Provider rules it imitates:
  * filters on updated_at, INCLUSIVE (updated_at >= updated_since)
  * second precision timestamps, e.g. 2025-01-10T10:00:00Z
  * sorted by (updated_at, event_id) ascending
  * every two consecutive events share a timestamp (exercises tie-breaking)

Usage:
    uv run python tools/fake_provider.py --count 250
    uv run python tools/fake_provider.py --count 300          # new events appear
    uv run python tools/fake_provider.py --count 300 --mutate evt_00010
        # same event id and timestamp, different payload -> PAYLOAD_CHANGED
"""

import argparse
import json
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BASE_TIME = datetime(2025, 1, 10, 10, 0, 0, tzinfo=timezone.utc)
STATUSES = ["succeeded", "pending", "failed"]


def to_iso(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def build_events(count: int, mutate_event_id: str | None = None):
    """Return a list of (updated_at, payload), sorted by (updated_at, id)."""
    events = []

    for i in range(1, count + 1):
        event_id = f"evt_{i:05d}"
        updated_at = BASE_TIME + timedelta(minutes=(i - 1) // 2)
        amount = f"{10 + i % 7}.00"

        if event_id == mutate_event_id:
            amount = "999.00"

        events.append((
            updated_at,
            {
                "event_id": event_id,
                "transaction_id": f"txn_{i:05d}",
                "status": STATUSES[i % 3],
                "amount": amount,
                "currency": "USD",
                "created_at": to_iso(updated_at - timedelta(minutes=5)),
                "updated_at": to_iso(updated_at),
                "customer_id": f"cus_{i % 20:03d}",
            },
        ))

    events.sort(key=lambda item: (item[0], item[1]["event_id"]))

    return events


def parse_since(raw: str | None) -> datetime | None:
    if raw is None:
        return None

    parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))

    if parsed.tzinfo is None:
        raise ValueError("updated_since must be timezone-aware")

    return parsed.astimezone(timezone.utc).replace(microsecond=0)


def parse_token(raw: str | None) -> int:
    if raw is None:
        return 0

    if not raw.startswith("offset_"):
        raise ValueError("bad page_token")

    offset = int(raw.removeprefix("offset_"))

    if offset < 0:
        raise ValueError("bad page_token")

    return offset


class Handler(BaseHTTPRequestHandler):
    events: list = []

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path != "/v1/events":
            return self._send(404, {"error": "not found"})

        auth = self.headers.get("Authorization", "")

        if not auth.startswith("Bearer ") or not auth[7:].strip():
            return self._send(401, {"error": "missing bearer token"})

        query = parse_qs(parsed.query)

        try:
            page_size = int(query.get("page_size", ["100"])[0])

            if not 1 <= page_size <= 1000:
                raise ValueError("page_size out of range")

            since = parse_since(query.get("updated_since", [None])[0])
            offset = parse_token(query.get("page_token", [None])[0])
        except ValueError as exc:
            return self._send(400, {"error": str(exc)})

        # The page token is an offset into the FILTERED list, so the same
        # updated_since must be sent on every page of one extraction.
        matching = [
            payload for updated_at, payload in self.events
            if since is None or updated_at >= since
        ]

        page = matching[offset:offset + page_size]
        next_offset = offset + page_size

        self._send(200, {
            "data": page,
            "next_page_token": (
                f"offset_{next_offset}" if next_offset < len(matching) else None
            ),
        })

    def _send(self, status: int, body: dict):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt, *args):
        print(f"[fake-provider] {self.address_string()} {fmt % args}")


def main():
    parser = argparse.ArgumentParser(description="Local fake payment provider")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--count", type=int, default=250)
    parser.add_argument("--mutate", default=None, metavar="EVENT_ID",
                        help="Change this event's amount (same id/timestamp).")
    args = parser.parse_args()

    Handler.events = build_events(args.count, args.mutate)

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"[fake-provider] {args.count} events on "
          f"http://{args.host}:{args.port}  (mutate={args.mutate})")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[fake-provider] stopped")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()