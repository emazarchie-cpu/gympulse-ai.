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
            import gympulse_sidebyside as gsbs
            if gsbs.skips_renewals(profile):
                skipped += 1
                logging.info("%s: renewal reminders are handled by the connected gym system",
                             member.get("full_name"))
                continue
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
            link = gmp.pay_url(mid)
            email_body = (f"Hi {first}, your membership at {biz} ends today. "
                          f"Renew securely through Paystack here: {link} "
                          "Your membership updates automatically after Paystack confirms payment.")

            sent_channels = []
            if not member.get("whatsapp_opt_out"):
                ok, info = gwa.send_member(
                    supabase=sc, gym_id=gym_id, m=member, kind="renewal",
                    ref=ref, subject="Membership renewal due today", body="",
                    buttons=[], profile=profile or {"business_name": biz},
                )
                if ok:
                    sent_channels.append("WhatsApp")
                    _tag_latest_outgoing(sc, mid, ref)
                else:
                    logging.warning("WhatsApp renewal reminder failed for %s: %s",
                                    member.get("full_name"), info)

            if member.get("email"):
                try:
                    import gympulse_campaigns as gcamp
                    ok, info = gcamp.email_member(
                        sc, gym_id, member, f"Your membership at {biz} renews today", email_body
                    )
                    if ok:
                        sent_channels.append("email")
                        _tag_latest_outgoing(sc, mid, ref)
                    else:
                        logging.warning("Email renewal reminder unavailable for %s: %s",
                                        member.get("full_name"), info)
                except Exception:
                    logging.exception("Email renewal reminder failed for %s", mid)

            if sent_channels:
                sent += 1
                logging.info("Renewal options sent to %s via %s",
                             member.get("full_name"), " and ".join(sent_channels))
            else:
                failed_messages += 1
                logging.error("No renewal reminder channel succeeded for %s", member.get("full_name"))
        except Exception:
            failed_messages += 1
            logging.exception("Renewal message failed for member %s", mid)

    logging.info("Renewal messages: %s sent, %s skipped, %s failed",
                 sent, skipped, failed_messages)
    return 0 if failed_messages == 0 else 1


if __name__ == "__main__":
    import sys
    raise SystemExit(automate_daily_expiry_payouts(dry_run="--dry-run" in sys.argv))
