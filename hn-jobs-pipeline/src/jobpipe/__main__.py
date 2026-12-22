import argparse
import logging

from jobpipe import config, db
from jobpipe.extract import extract
from jobpipe.hn_client import HNClient
from jobpipe.transform import transform_all

log = logging.getLogger("jobpipe")


def run_extract(conn, args):
    client = HNClient()
    try:
        return extract(conn, client, months=args.months)
    finally:
        client.close()


def run_transform(conn, args):
    counts = transform_all(conn)
    attempted = counts["accepted"] + counts["rejected"]
    parse_rate = round(counts["accepted"] / attempted, 3) if attempted else None
    if parse_rate is not None and parse_rate < config.MIN_PARSE_RATE:
        log.warning("Parse rate %.1f%% is below the %.0f%% target",
                    parse_rate * 100, config.MIN_PARSE_RATE * 100)
    return {"accepted": counts["accepted"], "rejected": counts["rejected"],
            "parse_rate": parse_rate}


def run_all(conn, args):
    return {**run_extract(conn, args), **run_transform(conn, args)}

COMMANDS = {"extract": run_extract, "transform": run_transform, "run": run_all}


def main():
    parser = argparse.ArgumentParser(prog="jobpipe", description="HN job market pipeline")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("extract", "run"):
        sub.add_parser(name).add_argument("--months", type=int, default=1)
    sub.add_parser("transform")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    conn = db.connect(config.DB_PATH)
    run_id = db.start_run(conn, args.command)
    try:
        counts = COMMANDS[args.command](conn, args)
        db.finish_run(conn, run_id, "success", **counts)
        log.info("%s Done: %s", args.command, counts)
    except Exception as exc:
        db.finish_run(conn, run_id, "failed", error=repr(exc))
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()