"""Background worker for Smart Communications delivery queue.

This worker is intentionally separate from the Streamlit process.

Requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY. Safe to run repeatedly.
"""
import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from supabase import create_client
import gympulse_communications as communications

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=50)
    args = parser.parse_args()
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        logging.error("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required.")
        return 1
    client = create_client(url, key)
    try:
        totals = communications.process_queue(client, limit=args.limit, dry_run=args.dry_run,
                                              logger=logging.info)
    except Exception as error:
        logging.error("Communication queue is unavailable. Run sql/smart_communications.sql and "
                      "sql/smart_communications_queue.sql in Supabase: %s", error)
        return 1
    return 1 if totals["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
