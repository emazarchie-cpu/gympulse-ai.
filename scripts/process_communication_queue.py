"""Background worker for Smart Communications delivery queue.

Run once for scheduled fallback processing, or use --continuous on a Render
Background Worker for near-real-time delivery. Each worker claims one job at a
time; the database compare-and-set claim allows multiple workers safely.
"""
import argparse
import concurrent.futures
import logging
import os
import re
import signal
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from supabase import create_client
import gympulse_communications as communications

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def _clean_supabase_url(value):
    """Normalize copied Supabase project URLs to the project root."""
    url = (value or "").strip().strip('"').strip("'").rstrip("/")
    return re.sub(r"/(rest|auth|storage)/v\d+.*$", "", url)


def _client():
    url = _clean_supabase_url(os.environ.get("SUPABASE_URL"))
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required.")
    return create_client(url, key)


def _continuous_worker(worker_id, stop, poll_seconds):
    client = _client()
    last_recovery = 0.0
    startup_stagger = min(0.25 * (worker_id - 1), 3.0)
    if stop.wait(startup_stagger):
        return
    logging.info("Communication worker %s started; poll interval %.1fs", worker_id, poll_seconds)
    while not stop.is_set():
        try:
            now = time.monotonic()
            recover = now - last_recovery >= 60
            totals = communications.process_queue(
                client, limit=1, logger=logging.info, recover_stale=recover
            )
            if recover:
                last_recovery = now
            if not any(totals.values()):
                stop.wait(poll_seconds)
        except Exception:
            logging.exception("Communication worker %s encountered an error", worker_id)
            stop.wait(max(2.0, poll_seconds))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--continuous", action="store_true",
                        help="Poll continuously for due messages (for a Render Background Worker).")
    parser.add_argument("--poll-seconds", type=float, default=1.0)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--budget-seconds", type=int, default=900,
                        help="Scheduled runs keep sending until the queue is empty or this time is used.")
    args = parser.parse_args()

    if args.continuous:
        if args.dry_run:
            parser.error("--dry-run cannot be combined with --continuous")
        stop = threading.Event()

        def request_stop(signum, frame):
            logging.info("Received signal %s; stopping communication workers.", signum)
            stop.set()

        signal.signal(signal.SIGTERM, request_stop)
        signal.signal(signal.SIGINT, request_stop)
        worker_count = max(1, min(args.workers, 16))
        poll_seconds = max(0.5, min(args.poll_seconds, 30.0))
        with concurrent.futures.ThreadPoolExecutor(max_workers=worker_count) as pool:
            futures = [pool.submit(_continuous_worker, i + 1, stop, poll_seconds)
                       for i in range(worker_count)]
            try:
                while not stop.wait(1):
                    if any(f.done() for f in futures):
                        for future in futures:
                            if future.done() and future.exception():
                                logging.error("A communication worker stopped: %s", future.exception())
                        stop.set()
            finally:
                stop.set()
        return 0

    try:
        client = _client()
        if args.dry_run:
            totals = communications.process_queue(client, limit=args.limit, dry_run=True,
                                                  logger=logging.info)
        else:
            # Email goes out 100 to a request; a 2,000-member newsletter takes a few minutes.
            totals = communications.drain(client, budget_seconds=max(60, args.budget_seconds),
                                          logger=logging.info)
    except Exception as error:
        logging.error("Communication queue is unavailable. Run sql/smart_communications.sql and "
                      "sql/smart_communications_queue.sql in Supabase: %s", error)
        return 1
    return 1 if totals["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
