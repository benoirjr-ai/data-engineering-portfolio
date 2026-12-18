import argparse
import logging

from jobpipe import config, db
from jobpipe.extract import extract
from jobpipe.hn_client import HNClient


def main():
    parser = argparse.ArgumentParser(prog="jobpipe")
    sub = parser.add_subparsers(dest="command", required=True)
    p_extract = sub.add_parser("extract", help="fetch new posts into the raw layer")
    p_extract.add_argument("--months", type=int, default=1)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    conn = db.connect(config.DB_PATH)
    client = HNClient()
    run_id = db.start_run(conn)
    try:
        counts = extract(conn, client, months=args.months)
        db.finish_run(conn, run_id, "success", **counts)
        logging.info("Done: %s", counts)
    except Exception as exc:
        db.finish_run(conn, run_id, "failed", error=repr(exc))
        raise
    finally:
        client.close()
        conn.close()


if __name__ == "__main__":
    main()