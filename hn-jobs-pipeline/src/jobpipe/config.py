import os 
from pathlib import Path

HN_API_BASE = os.getenv(
    "HN_API_BASE",
    "https://hacker-news.firebaseio.com/v0"
)
HIRING_ACCOUNT = "whoishiring"

REQUEST_DELAY = float(os.getenv("REQUEST_DELAY", "0.5"))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))
DB_PATH = Path(os.getenv("DB_PATH", "data/jobs.db"))

USER_AGENT = os.getenv("USER_AGENT", "hn-jobs-pipeline/0.1 (portfolio project)")
TIMEOUT = float(os.getenv("TIMEOUT", "15"))

# A new thread appears every month, so an older one means we stopped finding them.
MAX_THREAD_AGE_DAYS = int(os.getenv("MAX_THREAD_AGE_DAYS", "40"))

MIN_PARSE_RATE = float(os.getenv("MIN_PARSE_RATE", "0.85"))