import json
from collections import Counter
from jobpipe import config, db
from jobpipe.transform import transform_post

accepted = 0
skipped = 0
rejected = 0
reject_reasons = Counter()
postings = []

conn = db.connect(config.DB_PATH)
rows = conn.execute(
    "SELECT thread_id, payload FROM raw_posts ORDER BY id"
).fetchall()

for row in rows:
    thread_id = row["thread_id"]
    post = json.loads(row["payload"])

    posting, reason = transform_post(post, thread_id, "2026-12")

    if posting is not None:
        accepted += 1
        postings.append(posting)
    elif reason is None:
        skipped += 1
    else:
        rejected += 1
        reject_reasons[reason] += 1

live_total = accepted + rejected
rate = (accepted / live_total) if live_total else 0.0

print(f"Accepted: {accepted}")
print(f"Skipped (deleted/dead/empty): {skipped}")
print(f"Rejected: {rejected}")
print(f"Parse success rate: {accepted}/{live_total} ({rate:.1%})")
print("Reject reasons:", reject_reasons.most_common())