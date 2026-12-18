import logging
import re
from datetime import datetime, timezone

from jobpipe import config, db
from jobpipe.hn_client import HNClient

log = logging.getLogger(__name__)

HIRING_TITLE = re.compile(r"^Ask HN: Who is hiring\? \((?P<month>[A-Za-z]+ \d{4})\)")


def thread_month(title):
    match = HIRING_TITLE.match(title or "")
    if not match:
        return None
    return datetime.strptime(match["month"], "%B %Y").strftime("%Y-%m")


def find_hiring_threads(client, months):
    user = client.user(config.HIRING_ACCOUNT)
    threads = []
    for item_id in user.get("submitted", []):
        item = client.item(item_id)
        if item and thread_month(item.get("title", "")):
            threads.append(item)
            if len(threads) == months:
                break
    return threads


def extract(conn, client, months=1):
    threads = find_hiring_threads(client, months)
    posts_new = 0
    for thread in threads:
        posted_at = datetime.fromtimestamp(thread["time"], tz=timezone.utc).isoformat()
        month = thread_month(thread["title"])
        db.upsert_thread(conn, thread["id"], thread["title"], month, posted_at)

        known = db.known_post_ids(conn, thread["id"])
        all_ids = thread.get("kids", [])
        new_ids = [kid for kid in all_ids if kid not in known]
        log.info("%s: %d posts, %d new", month, len(all_ids), len(new_ids))

        for post_id in new_ids:
            post = client.item(post_id)
            if post is None:
                continue
            db.save_raw_post(conn, post, thread["id"])
            posts_new += 1
        conn.commit()

    return {"threads_seen": len(threads), "posts_new": posts_new}