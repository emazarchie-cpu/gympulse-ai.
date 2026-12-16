"""Send the previous week's sales-partner report to GymPulse AI administrators."""
import argparse
import os
from datetime import datetime, timedelta, timezone, date
from zoneinfo import ZoneInfo
import html
import requests
from supabase import create_client

TZ = ZoneInfo("Africa/Lagos")
KINDS = ["outreach", "meaningful_conversation", "demo_booked", "demo_completed", "trial_activated", "follow_up", "conversion"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    url = os.environ["SUPABASE_URL"]
    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    resend = os.environ.get("RESEND_API_KEY", "")
    admins = [x.strip() for x in os.environ.get("GYMPULSE_ADMINS", "").split(",") if x.strip()]
    if not admins:
        raise RuntimeError("GYMPULSE_ADMINS must contain the administrator email address(es).")
    if not args.dry_run and not resend:
        raise RuntimeError("RESEND_API_KEY is required.")
    db = create_client(url, key)
    today = datetime.now(TZ).date()
    this_monday = today - timedelta(days=today.weekday())
    start, end = this_monday - timedelta(days=7), this_monday - timedelta(days=1)
    start_iso = datetime.combine(start, datetime.min.time(), TZ).isoformat()
    end_iso = datetime.combine(end, datetime.max.time(), TZ).isoformat()
    partners = db.table("sales_partners").select("*").eq("status", "active").execute().data or []
    sent = skipped = 0
    for p in partners:
        pid = p["user_id"]
        old = db.table("sales_weekly_reports").select("id,sent_at").eq("partner_user_id", pid).eq("week_start", start.isoformat()).limit(1).execute().data or []
        if old and old[0].get("sent_at"):
            skipped += 1
            continue
        prospects = db.table("sales_prospects").select("id,gym_name,city,status,pain_points,ideal_solution,created_at").eq("partner_user_id", pid).gte("created_at", start_iso).lte("created_at", end_iso).execute().data or []
        activities = db.table("sales_activities").select("activity_type,prospect_id,notes,activity_date").eq("partner_user_id", pid).gte("activity_date", start.isoformat()).lte("activity_date", end.isoformat()).execute().data or []
        checkins = db.table("sales_daily_checkins").select("checkin_date,wins,blockers,start_note,end_note").eq("partner_user_id", pid).gte("checkin_date", start.isoformat()).lte("checkin_date", end.isoformat()).order("checkin_date").execute().data or []
        counts = {k: sum(1 for a in activities if a["activity_type"] == k) for k in KINDS}
        metrics = {"gyms_identified": len(prospects), "gyms_contacted": counts["outreach"],
                   "meaningful_conversations": counts["meaningful_conversation"], "demos_booked": counts["demo_booked"],
                   "demos_completed": counts["demo_completed"], "trials_activated": counts["trial_activated"],
                   "follow_ups": counts["follow_up"], "conversions": counts["conversion"],
                   "daily_checkins": len(checkins)}
        details = "".join(
            "<tr><td style='padding:8px;border-bottom:1px solid #e8edf2'><b>{}</b><br><span style='color:#687386'>{}</span></td>"
            "<td style='padding:8px;border-bottom:1px solid #e8edf2'>{}</td><td style='padding:8px;border-bottom:1px solid #e8edf2'>{}</td></tr>".format(
                html.escape(x.get("gym_name") or ""), html.escape(x.get("city") or ""),
                html.escape(x.get("status") or ""), html.escape(x.get("pain_points") or "Not documented"))
            for x in prospects)
        activity_rows = "".join(f"<tr><td style='padding:7px 0;color:#536174'>{label}</td><td style='padding:7px 0;text-align:right;font-weight:700'>{value}</td></tr>"
            for label, value in [("Gyms identified", metrics["gyms_identified"]), ("Gyms contacted", metrics["gyms_contacted"]),
            ("Meaningful conversations", metrics["meaningful_conversations"]), ("Demos booked", metrics["demos_booked"]),
            ("Demos completed", metrics["demos_completed"]), ("30-day trials activated", metrics["trials_activated"]),
            ("Follow-ups completed", metrics["follow_ups"]), ("Conversions", metrics["conversions"]),
            ("Daily check-ins submitted", metrics["daily_checkins"])])
        notes = "".join(f"<p style='margin:6px 0'><b>{html.escape(c['checkin_date'])}</b> — {html.escape(c.get('wins') or c.get('end_note') or c.get('start_note') or '')}"
                        + (f"<br><span style='color:#9b5b36'>Blocker: {html.escape(c['blockers'])}</span>" if c.get("blockers") else "") + "</p>"
                        for c in checkins)
        body = f"""<div style="font-family:Arial,sans-serif;color:#172033;max-width:680px;margin:auto">
        <div style="padding:22px 24px;background:#0B1020;color:white;border-radius:14px 14px 0 0">
        <div style="color:#B7F34A;font-size:12px;font-weight:bold;letter-spacing:1.5px">GYMPULSE AI · SALES</div>
        <h1 style="margin:10px 0 4px;font-size:24px">Weekly sales report</h1><div style="color:#b8c3d2">{start:%d %b} – {end:%d %b %Y}</div></div>
        <div style="padding:22px 24px;border:1px solid #e8edf2;border-top:0;border-radius:0 0 14px 14px">
        <p>Hi, here's the recorded activity for <b>{html.escape(p['full_name'])}</b>.</p>
        <table style="width:100%;border-collapse:collapse">{activity_rows}</table>
        <h3 style="margin:24px 0 8px">Gyms added this week</h3>
        <table style="width:100%;border-collapse:collapse"><tr style="text-align:left;color:#687386"><th>Gym</th><th>Stage</th><th>What they told us</th></tr>{details or '<tr><td colspan=3>No new gyms recorded this week.</td></tr>'}</table>
        <h3 style="margin:24px 0 8px">Daily notes</h3>{notes or '<p>No daily check-ins recorded.</p>'}
        <p style="color:#687386;font-size:12px;margin-top:24px">This report is generated from the Sales workspace records. Counts reflect logged activity.</p>
        </div></div>"""
        subject = f"GymPulse AI sales report · {p['full_name']} · {start:%d %b}–{end:%d %b}"
        if args.dry_run:
            print(f"DRY RUN: {subject} -> {', '.join(admins)}")
        else:
            response = requests.post("https://api.resend.com/emails", timeout=30,
                headers={"Authorization": f"Bearer {resend}"},
                json={"from": os.environ.get("PLATFORM_EMAIL_FROM", "GYMPULSE AI <notification@usegympulseai.com>"),
                      "to": admins, "subject": subject, "html": body})
            if response.status_code >= 300:
                raise RuntimeError(f"Resend {response.status_code}: {response.text[:250]}")
            print(f"Sent report for {p['full_name']}")
            if old:
                db.table("sales_weekly_reports").update({"metrics": metrics, "week_end": end.isoformat(),
                    "sent_at": datetime.now(timezone.utc).isoformat()}).eq("id", old[0]["id"]).execute()
            else:
                db.table("sales_weekly_reports").insert({"partner_user_id": pid, "week_start": start.isoformat(),
                    "week_end": end.isoformat(), "metrics": metrics, "sent_at": datetime.now(timezone.utc).isoformat()}).execute()
        sent += 1
    print(f"Reports processed: {sent}; already sent: {skipped}; period: {start} to {end}")


if __name__ == "__main__":
    main()
