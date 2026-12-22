import re
import json
from bs4 import BeautifulSoup

from pydantic import ValidationError

from jobpipe import db
from jobpipe.models import JobPosting


def html_to_text(html):
    soup = BeautifulSoup(html or "", "html.parser")
    for link in soup.find_all("a"):
        link.replace_with(link.get("href", ""))
    for p in soup.find_all("p"):
        p.insert_before("\n")
    return soup.get_text().strip()



def is_live(post):
    return not post.get("deleted") and not post.get("dead") and\
    bool(post.get("text"))


def header_parts(text):
    first_line = text.split("\n")[0]
    if "|" not in first_line:
        return None
    parts = [part.strip() for part in first_line.split("|")]
    return [part for part in parts if part]


URL = re.compile(r"https?://[^\s)]+")


def clean_company(raw):
    name = URL.sub("", raw)
    name = name.replace("()", "")
    return name.strip(" :-,")


REMOTE = re.compile(r"\bremote\b", re.IGNORECASE)
HYBRID = re.compile(r"\bhybrid\b", re.IGNORECASE)
ONSITE = re.compile(r"\bon-?site\b|\bin[- ]office\b|\bin[- ]person\b",
                    re.IGNORECASE)
JOB_TYPES = {
    "full-time": re.compile(r"\bfull[- ]?time\b", re.IGNORECASE),
    "part-time": re.compile(r"\bpart[- ]?time\b", re.IGNORECASE),
    "contract": re.compile(r"\bcontract\b|\bcontractor\b|\bfreelance\b",
                           re.IGNORECASE),
    "internship": re.compile(r"\bintern(ship)?s?\b", re.IGNORECASE),

}
TAGS = [REMOTE, HYBRID, ONSITE, *JOB_TYPES.values()]


ROLE_WORDS = re.compile(
    r"engineer|developer|scientist|designer|manager|analyst|architect|researcher|\blead\b"
    r"|\broles?\b|devops|\bsre\b|head of|director|founding|programmer|recruiter|marketing|sales|product",
    re.IGNORECASE,
)
MONEY = re.compile(r"[$€£₹]|\d\s?k\b|\bLPA\b|\bequity\b|\bsalary\b", re.IGNORECASE)
PLACES = re.compile(
    r"\b(USA?|U\.S\.|UK|EU|Europe|Canada|Germany|France|India|Worldwide|Anywhere|Global|NYC|SF|Bay Area"
    r"|London|Berlin|Paris|Amsterdam|Toronto|Seattle|Boston|Austin|Chicago|Denver|San Francisco"
    r"|New York|Los Angeles|Singapore|Tokyo|Sydney)\b",
    re.IGNORECASE,
)
STATE = re.compile(r",\s?[A-Z]{2}\b")


def looks_like_location(part):
    if MONEY.search(part) or len(part) > 80:
        return False
    return bool(PLACES.search(part) or STATE.search(part))



def parse_header(parts):
    header = " | ".join(parts)
    result = {
        "company": clean_company(parts[0]),
        "role": None,
        "location": None,
        "remote": bool(REMOTE.search(header)),
        "hybrid": bool(HYBRID.search(header)),
        "onsite": bool(ONSITE.search(header)),
        "job_type": next((name for name, pattern in JOB_TYPES.items()\
                          if pattern.search(header)), None),
    }
    for part in parts[1:]:
        if result["role"] is None and ROLE_WORDS.search(part):
            result["role"] = part.strip("[] ")
        elif any(pattern.search(part) for pattern in TAGS) or URL.search(part):
            continue
        elif result["location"] is None and looks_like_location(part):
            result["location"] = part

    return result


SALARY = re.compile(
    r"(?P<currency>[$€£])\s?(?P<low>\d{2,3}(?:,\d{3})?)\s?(?P<low_k>[kK])?"
    r"\s*(?:-|\u2013|\u2014|to)\s*"
    r"[$€£]?\s?(?P<high>\d{2,3}(?:,\d{3})?)\s?(?P<high_k>[kK])?"
    r"(?!\s*(?:/|per)\s*(?:hr|hour|h\b))"
)

CURRENCIES = {"$": "USD", "€": "EUR", "£": "GBP"}
OTHER_DOLLARS = re.compile(r"CA|AU|NZ|SG|HK")


def to_number(digits, has_k):
    value = int(digits.replace(",", ""))
    return value * 1000 if has_k else value


def parse_salary(text):
    match = SALARY.search(text)
    if not match:
        return None
    nearby = text[max(0, match.start() - 2):match.start()] +\
    text[match.end():match.end() + 5]
    if OTHER_DOLLARS.search(nearby):
        return None
    high = to_number(match["high"], match["high_k"])
    low = to_number(match["low"], match["low_k"] or match["high_k"])
    if not (20_000 <= low <= high <= 1_000_000):
        return None
    return {"salary_min": low, "salary_max": high, "currency": CURRENCIES[match["currency"]]}



SKILLS = {
    "python": r"\bpython\b",
    "javascript": r"\bjavascript\b",
    "typescript": r"\btypescript\b",
    "go": r"\b[Gg]olang\b|[,(/]\s?Go\b|\bGo[,)/]",
    "rust": r"\brust\b",
    "java": r"\bjava\b",
    "ruby": r"\bruby\b|\brails\b",
    "react": r"\breact\b",
    "node": r"\bnode(\.js)?\b",
    "postgres": r"\bpostgres(ql)?\b",
    "sql": r"\bsql\b",
    "aws": r"\baws\b",
    "gcp": r"\bgcp\b|google cloud",
    "kubernetes": r"\bkubernetes\b|\bk8s\b",
    "docker": r"\bdocker\b",
    "terraform": r"\bterraform\b",
    "kafka": r"\bkafka\b",
    "spark": r"\bspark\b",
    "pytorch": r"\bpytorch\b",
    "llm": r"\bllms?\b",
}
SKILL_PATTERNS = {
    name: re.compile(pattern, 0 if name == "go" else re.IGNORECASE)
    for name, pattern in SKILLS.items()
}


def find_skills(text):
    return sorted(name for name, pattern in SKILL_PATTERNS.items() if pattern.search(text))


def transform_post(post, thread_id, month):
    if not is_live(post):
        return None, None
    text = html_to_text(post["text"])
    parts = header_parts(text)
    if parts is None:
        return None, "no header line"
    field = parse_header(parts)
    salary = parse_salary(text) or {}
    try:
        posting = JobPosting(
            id=post["id"], thread_id=thread_id, month=month, posted_at=post["time"],
            skills=find_skills(text), **field, **salary,
        )
    except ValidationError as exc:
        return None, exc.errors()[0]["msg"]
    return posting, None


EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def reject_header(post):
    first_line = html_to_text(post.get("text")).split("\n")[0]
    return EMAIL.sub("[email removed]", first_line)[:200]


def transform_all(conn):
    months = {row["id"]: row["month"] for row in conn.execute("SELECT id, month FROM threads")}
    counts = {"accepted": 0, "rejected": 0, "skipped": 0}
    with conn:
        db.clear_clean_tables(conn)
        for row in conn.execute("SELECT payload, thread_id FROM raw_posts").fetchall():
            post = json.loads(row["payload"])
            posting, reason = transform_post(post, row["thread_id"], months[row["thread_id"]])
            if posting:
                db.save_posting(conn, posting)
                counts["accepted"] += 1
            elif reason:
                db.save_reject(conn, post["id"], row["thread_id"], reason, reject_header(post))
                counts["rejected"] += 1
            else:
                counts["skipped"] += 1
    return counts