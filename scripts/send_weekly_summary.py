"""The Sunday summary to members: queue their weekly gym activity email.

Runs every Sunday evening from .github/workflows/weekly-summary.yml. The owner must enable
Settings -> Preferences -> Sunday summary to members. This script only creates durable
Smart Communications jobs; the central queue worker performs delivery and records history.
Archived members, invalid addresses and plans ended more than 14 days ago are skipped.

  python scripts/send_weekly_summary.py            # queue
  python scripts/send_weekly_summary.py --dry-run  # list what would be queued
"""
import argparse
import logging
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
logging.getLogger("streamlit").setLevel(logging.ERROR)
import gympulse_monitoring as gmon   # noqa: E402
gmon.init("scheduled job")

import pandas as pd                  # noqa: E402

import gympulse_admin as gadm        # noqa: E402
import gympulse_communications as comms  # noqa: E402
import gympulse_workspaces as gw     # noqa: E402


def body_for(first, visits, last_week, month, gym):
    if visits:
        more = (" That's more than last week." if visits > last_week else
                " Same as last week: steady wins." if visits == last_week else "")
        return (f"Hi {first},\n\nYou trained {visits} time{'s' if visits != 1 else ''} at {gym} this week."
                f"{more} That's {month} visit{'s' if month != 1 else ''} this month.\n\n"
                "Keep the rhythm going next week. Book your classes in your member app.")
    return (f"Hi {first},\n\nIt was a busy week and we didn't see you at {gym}. That happens.\n\n"
            "Pick one session for tomorrow or the day after and put it in your diary now. "
            "Your member app shows how busy the gym is, so you can choose a quiet time.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    sc = gadm.service_client()
    if sc is None:
        print("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
        return 1
    today = gw.today_local()
    week_start = today - timedelta(days=today.weekday())
    queued = skipped = failed = 0
    for g in sc.table("gyms").select("id, owner_id, business_name").execute().data or []:
        prof = (sc.table("profiles").select("*").eq("id", g["owner_id"]).limit(1).execute().data or [{}])[0]
        if not dict(dict(prof.get("settings") or {}).get("weekly_summary") or {}).get("on"):
            continue
        gym = gw._text(prof.get("business_name") or g.get("business_name"), "the gym")
        members = gw.fetch_all(sc.table("members").select("id, full_name, email, membership_end, archived")
                               .eq("gym_id", g["id"]).order("id"))
        since = (week_start - timedelta(days=35)).isoformat()
        ck = gw.fetch_all(sc.table("checkins").select("member_id, checked_in_at").eq("gym_id", g["id"])
                          .gte("checked_in_at", since).order("id"))
        days = {}
        for r in ck:
            t = pd.to_datetime(r["checked_in_at"], errors="coerce", utc=True)
            if not pd.isna(t):
                days.setdefault(r["member_id"], set()).add(t.tz_convert(gw.APP_TZ).date())
        for m in members:
            end = pd.to_datetime(m.get("membership_end"), errors="coerce")
            if (
                m.get("archived")
                or "@" not in gw._text(m.get("email"))
                or pd.isna(end)
                or end.date() < today - timedelta(days=14)
            ):
                skipped += 1
                continue
            d = days.get(m["id"], set())
            visits = sum(1 for x in d if week_start <= x <= today)
            last = sum(1 for x in d if week_start - timedelta(days=7) <= x < week_start)
            month = sum(1 for x in d if x.year == today.year and x.month == today.month)
            if not visits and end.date() < today:
                skipped += 1
                continue
            first = (gw._text(m.get("full_name")).split() or ["there"])[0]
            subject = (f"Your week: {visits} visit{'s' if visits != 1 else ''}" if visits
                       else "Let's get back on track this week")
            body = body_for(first, visits, last, month, gym)
            if args.dry_run:
                print(f"  {gym}: {m['full_name']} <{m['email']}>: {subject}")
                queued += 1
                continue
            try:
                comms.queue_email(
                    sc, g["id"], m, subject, body,
                    category="marketing", purpose="Weekly member engagement summary",
                    key=comms.idempotency_key(g["id"], m["id"], "weekly-summary", week_start.isoformat()),
                )
                queued += 1
            except Exception as error:
                print(f"  Could not queue {m.get('full_name')}: {error}")
                failed += 1
    print(f"Done: {queued} {'would queue' if args.dry_run else 'queued'}, {skipped} skipped, {failed} failed to queue.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
