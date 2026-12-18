"""Daily membership-renewal orchestrator.

Runs from GitHub Actions, not from a Streamlit session. Automatic renewals are
charged only when a member has explicitly enabled them. Members without consent
receive the WhatsApp two-choice renewal prompt on their exact expiry date.
"""
import logging

# Renewal communications are processed on both channels where available.
from datetime import date

import gympulse_billing as gbill
import gympulse_memberpay as gmp
import gympulse_whatsapp as gwa
import gympulse_workspaces as gw

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


def _tag_latest_outgoing(sc, member_id, ref):
    """Attach the daily idempotency key to whichever channel sent the renewal."""
    try:
        rows = (sc.table("messages").select("id,meta").eq("member_id", member_id)
                .eq("direction", "out").order("created_at", desc=True).limit(1).execute().data or [])
        if rows:
            meta = dict(rows[0].get("meta") or {})
            meta.update({"kind": "renewal", "source_ref": ref})
            sc.table("messages").update({"meta": meta}).eq("id", rows[0]["id"]).execute()
    except Exception:
        logging.exception("Could not tag renewal message for %s", member_id)


def send_part_due(sc, gym_id, member, part, first, biz, ref, today_iso):
    """Part n of a plan paid in parts is due today and no card pays it: WhatsApp (email if WhatsApp can't),
    with a tip to tick automatic payment so these reminders stop. Returns True if queued."""
    import gympulse_communications as comms
    import gympulse_parts as gpp
    mid = member["id"]
    n, amount = int(part["paid_parts"]) + 1, gpp.next_amount(part)
    phrase = gw.plan_phrase(part["plan"])
    link = gmp.pay_url(mid)
    subject = f"Part {n} of your {phrase} plan is due today"
    body = (f"Hi {first}, part {n} of {part['parts']} of your {phrase} plan at {biz} is due today: "
            f"₦{amount:,.0f}. Pay it securely here: {link}\n\nTip: tick 'Pay each part automatically' "
            "when you pay, and each part is paid on its due day with no more reminders.")
    key = comms.idempotency_key("part-due", mid, today_iso)
    if not member.get("whatsapp_opt_out") and gwa.ready() and gwa.to_digits(member.get("phone")):
        comms.queue_whatsapp_template(
            sc, gym_id, member, "gp_part_due",
            [first, f"{n} of {part['parts']}", phrase, biz, f"₦{amount:,.0f}"],
            category="operational", purpose="Part payment due today", key=key,
            url_suffix=gmp.wa_suffix(link), subject=subject, body=body, meta={"source_ref": ref})
        return True
    if member.get("email"):
        comms.queue_email(sc, gym_id, member, subject, body, category="operational",
                          purpose="Part payment due today", key=key)
        return True
    return False


def automate_daily_expiry_payouts(dry_run=False):
    sc = gbill._service()
    if not sc:
        logging.error("Supabase service connection unavailable.")
        return 1

    today = gw.today_local()
    today_iso = today.isoformat()
    logging.info("Starting daily membership renewal run for %s", today_iso)

    # Charge reusable authorisations first. charge_due writes a durable
    # attempt row before contacting Paystack and refuses ambiguous duplicates.
    try:
        paid, failed = gmp.charge_due(sc, dry_run=dry_run, log=logging.info, today=today)
        logging.info("Automatic card renewals: %s succeeded, %s failed", paid, failed)
    except Exception:
        logging.exception("Automatic card renewal pass failed")
        if not dry_run:
            return 1

    try:
        members = (sc.table("members")
                   .select("id,gym_id,full_name,phone,email,membership_end,archived,whatsapp_opt_out")
                   .eq("membership_end", today_iso).eq("archived", False).execute().data or [])
    except Exception:
        logging.exception("Could not query expiring memberships")
        return 1

    sent = skipped = failed_messages = 0
    for member in members:
        mid, gym_id = member["id"], member["gym_id"]
        cards = gmp._cards(sc, gym_id)
        card = cards.get(str(mid)) or {}
        if card.get("on") and card.get("auth"):
            skipped += 1
            logging.info("%s: automatic renewal enabled; no manual prompt sent", member.get("full_name"))
            continue
        ref = f"renewal:{mid}:{today_iso}"
        try:
            prior = (sc.table("messages").select("id").eq("member_id", mid)
                     .contains("meta", {"source_ref": ref})
                     .limit(1).execute().data or [])
            if prior:
                skipped += 1
                continue
            gym = (sc.table("gyms").select("business_name,owner_id")
                   .eq("id", gym_id).limit(1).execute().data or [])
            if not gym:
                skipped += 1
                continue
            biz = gym[0].get("business_name") or "your gym"
            profile = {}
            owner_id = gym[0].get("owner_id")
            if owner_id:
                profile_rows = (sc.table("profiles").select("id,business_name,full_name,settings")
                                .eq("id", owner_id).limit(1).execute().data or [])
                if profile_rows:
                    profile = profile_rows[0]
            profile["business_name"] = profile.get("business_name") or biz
            activity = (sc.table("member_activity").select("membership_type,monthly_fee")
                        .eq("member_id", mid).limit(1).execute().data or [])
            if activity:
                member.update(activity[0])
            member["end"] = today
            if dry_run:
                logging.info("DRY RUN: would send renewal options to %s", member.get("full_name"))
                sent += 1
                continue
            first = (str(member.get("full_name") or "there").split() or ["there"])[0]
            import gympulse_parts as gpp
            part = gpp.active_plan(sc, mid)
            if part:                                    # paying in parts: one message on the day, about the part
                if send_part_due(sc, gym_id, member, part, first, biz, ref, today_iso):
                    sent += 1
                else:
                    skipped += 1
                continue
            link = gmp.pay_url(mid)
            email_body = (f"Hi {first}, your membership at {biz} ends today. "
                          f"Renew securely through Paystack here: {link} "
                          "Your membership updates automatically after Paystack confirms payment.")

            import gympulse_communications as comms
            queued_channels = []
            if not member.get("whatsapp_opt_out") and gwa.to_digits(member.get("phone")):
                comms.enqueue(
                    sc, gym_id=gym_id, member_id=mid, channel="whatsapp", category="operational",
                    purpose="Membership renewal due today", payload={
                        "automation_kind": "renewal", "auto_ref": ref, "subject": "Membership renewal due today",
                        "body": "", "buttons": [],
                    }, key=comms.idempotency_key("expiry-renewal", mid, today_iso, "whatsapp"))
                queued_channels.append("WhatsApp")
            if member.get("email"):
                comms.queue_email(
                    sc, gym_id, member, f"Your membership at {biz} renews today", email_body,
                    category="operational", purpose="Membership renewal due today",
                    key=comms.idempotency_key("expiry-renewal", mid, today_iso, "email"))
                queued_channels.append("email")
            if queued_channels:
                sent += 1
                logging.info("Renewal reminder queued for %s via %s",
                             member.get("full_name"), " and ".join(queued_channels))
            else:
                skipped += 1
                logging.info("No permitted renewal reminder channel for %s", member.get("full_name"))
        except Exception:
            failed_messages += 1
            logging.exception("Renewal message failed for member %s", mid)

    logging.info("Renewal messages: %s sent, %s skipped, %s failed",
                 sent, skipped, failed_messages)
    return 0 if failed_messages == 0 else 1


if __name__ == "__main__":
    import sys
    raise SystemExit(automate_daily_expiry_payouts(dry_run="--dry-run" in sys.argv))
