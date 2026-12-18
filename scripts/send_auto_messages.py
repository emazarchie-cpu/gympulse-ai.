"""Send every gym's automatic messages for today (renewal reminders, we missed you, reward ready).

Runs every morning from .github/workflows/auto-messages.yml. Only gyms that switched a
message on in Smart Communications -> Automation are affected; suspended owners are skipped.

  python scripts/send_auto_messages.py            # send
  python scripts/send_auto_messages.py --dry-run  # list what would be sent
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
import gympulse_loyalty as gl        # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    sc = gadm.service_client()
    if sc is None:
        print("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
        return 1
    import gympulse_billing as gbill
    locked = gbill.locked_gyms(sc)                    # plan ended: no messages until they renew
    total = [0, 0, 0]
    import gympulse_ladder as glad
    statuses = None
    try:
        import gympulse_whatsapp as gwa
        statuses = gwa.template_statuses() if gwa.ready() else None
    except Exception:
        pass
    for entry in gadm.all_gyms(sc, fresh=True):
        if entry["gym"]["id"] in locked:
            print(f"{entry['name']}: plan ended, skipped")
            continue
        auto = gl.auto_cfg(entry["profile"])
        lc = glad.cfg(entry["profile"])
        ladder_on = bool(lc["on"] and lc["auto"])
        if not any(auto[k]["on"] for k in gl.AUTO_KINDS) and not ladder_on:
            continue
        if gadm._is_banned(entry):
            print(f"{entry['name']}: suspended, skipped")
            continue
        if (entry.get("email") or "").lower() == gadm.DEMO_EMAIL:     # sample members: never message them
            continue
        print(entry["name"])
        try:
            with gadm.as_gym(entry):
                if ladder_on:
                    n = glad.run_auto(sc, entry["gym"]["id"], entry["profile"], dry_run=args.dry_run,
                                      statuses=statuses)
                    print(f"  bring-back offers: {n} {'would send' if args.dry_run else 'sent'}")
                if not any(auto[k]["on"] for k in gl.AUTO_KINDS):
                    continue
                s, k, f = gl.send_due(sc, entry["gym"]["id"], entry["profile"], dry_run=args.dry_run)
                import gympulse_chase as gch
                a, c = gch.run(sc, entry["gym"]["id"], entry["profile"], entry.get("name") or "your gym",
                               dry_run=args.dry_run)
                if a or c:
                    print(f"  follow-up calls: {a} {'would add' if args.dry_run else 'added'}, {c} closed")
                import gympulse_grow as ggr
                ggr.send_company_renewals(sc, entry["gym"]["id"], entry["profile"], dry_run=args.dry_run)
        except Exception as error:
            print(f"  failed: {error}")
            total[2] += 1
            continue
        print(f"  {s} {'would queue' if args.dry_run else 'queued'}, {k} skipped, {f} failed to queue")
        total = [total[0] + s, total[1] + k, total[2] + f]
    print(f"Done: {total[0]} {'would queue' if args.dry_run else 'queued'}, {total[1]} skipped, {total[2]} failed to queue.")
    print("Trial and renewal reminders")
    n = gbill.trial_reminders(sc, gadm.all_gyms(sc, fresh=True), dry_run=args.dry_run)
    print(f"  {n} {'would send' if args.dry_run else 'sent'}")
    # Recurring membership charges run once in cron_renewal_worker.py.
    # This general messaging job must not trigger a second charge attempt.
    if not args.dry_run:
        print("Paystack payments")
        try:
            print(f"  {gbill.reconcile_paystack(sc)} switched on")
        except Exception as error:
            print(f"  failed: {error}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
