"""Autopilot: send today's member messages for every gym whose send hour has come (gympulse_autopilot.py).

Runs every hour from 9am to 5pm Lagos time (.github/workflows/autopilot.yml). A gym's list goes once a day, at the
hour the owner chose: when they approved it ("Approve first"), or by itself ("Send and tell me").

  python scripts/run_autopilot.py            # send
  python scripts/run_autopilot.py --dry-run  # list what would be sent
"""
import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
logging.getLogger("streamlit").setLevel(logging.ERROR)
import gympulse_monitoring as gmon   # noqa: E402
gmon.init("scheduled job")

import gympulse_admin as gadm        # noqa: E402
import gympulse_autopilot as gap     # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--hour", type=int, default=None, help="Pretend it is this hour in Lagos (for testing)")
    args = ap.parse_args()
    sc = gadm.service_client()
    if sc is None:
        print("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
        return 1
    statuses = None
    try:
        import gympulse_whatsapp as gwa
        statuses = gwa.template_statuses() if gwa.ready() else None
    except Exception:
        pass
    g, n = gap.run(sc, dry_run=args.dry_run, hour=args.hour, statuses=statuses)
    print(f"Done: {g} gym(s), {n} message(s) {'would go' if args.dry_run else 'sent'}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
