"""Daily check for changed legal documents. Reminds the founder once; never emails gym owners
(owners are emailed only when the founder presses "Send legal notice" in Admin).

  python scripts/send_legal_notices.py            # check, and remind the founder if a notice is waiting
  python scripts/send_legal_notices.py --dry-run  # report only

Needs SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY and RESEND_API_KEY. See gympulse_legal_notices.py.
"""
import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
logging.getLogger("streamlit").setLevel(logging.ERROR)

import gympulse_admin as gadm             # noqa: E402
import gympulse_legal_notices as notices  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    sc = gadm.service_client()
    if sc is None:
        print("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
        return 1
    status = notices.run(sc, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
