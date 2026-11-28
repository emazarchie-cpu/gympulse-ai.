"""The 7am brief to gym owners: today's numbers and a link to the messages GymPulse AI has written.

Runs every morning from .github/workflows/morning-brief.yml. Only owners who switched it on (Dashboard or
Settings -> Preferences) get it: by email, and by WhatsApp once the gp_owner_morning template is approved.

  python scripts/send_morning_brief.py            # send
  python scripts/send_morning_brief.py --dry-run  # list what would be sent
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
import gympulse_brief as gbrief      # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    sc = gadm.service_client()
    if sc is None:
        print("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
        return 1
    s, k, f = gbrief.send_all(sc, dry_run=args.dry_run)
    print(f"Done: {s} {'would send' if args.dry_run else 'sent'}, {k} skipped, {f} failed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
