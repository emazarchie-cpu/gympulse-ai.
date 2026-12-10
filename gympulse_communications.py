"""Central Smart Communications queue and delivery coordinator.

This module is the shared orchestration boundary for automated and scheduled member messages.

Queue jobs are durable, idempotent and processed by scripts/process_communication_queue.py.
Existing channel adapters remain the source of truth for provider formatting, consent and inbox logging.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone

QUEUE_TABLE = "communication_queue"
EVENT_TABLE = "communication_events"
log = logging.getLogger("gympulse.communications")


def now_utc():
    return datetime.now(timezone.utc)


def idempotency_key(*parts):
    raw = "|".join(str(p or "") for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def enqueue(supabase, *, gym_id, member_id, channel, category, purpose, payload,
            scheduled_for=None, key=None, max_attempts=5, campaign_id=None):
    """Insert one delivery job. Repeated keys return the existing job, never duplicate it."""
    if channel not in ("email", "whatsapp", "sms"):
        raise ValueError("Unsupported communication channel.")
    if category not in ("operational", "marketing"):
        raise ValueError("Unsupported communication category.")
    row = {
        "gym_id": str(gym_id), "member_id": str(member_id), "campaign_id": campaign_id, "channel": channel,
        "category": category, "purpose": str(purpose or "Member communication")[:120],
        "payload": payload if isinstance(payload, dict) else {},
        "status": "queued", "scheduled_for": (scheduled_for or now_utc()).isoformat(),
        "next_attempt_at": (scheduled_for or now_utc()).isoformat(),
        "idempotency_key": key or idempotency_key(gym_id, member_id, channel, purpose,
                                                    json.dumps(payload, sort_keys=True)),
        "attempts": 0, "max_attempts": max(1, min(int(max_attempts), 10)),
        "created_at": now_utc().isoformat(), "updated_at": now_utc().isoformat(),
    }
    try:
        result = supabase.table(QUEUE_TABLE).insert(row).execute()
        rows = result.data or []
        return rows[0] if rows else row
    except Exception as exc:
        # A uniqueness conflict is a successful idempotent enqueue, not a failed send.
        message = str(exc).lower()
        if "duplicate" not in message and "unique" not in message and "23505" not in message:
            raise
        existing = (supabase.table(QUEUE_TABLE).select("*")
                    .eq("idempotency_key", row["idempotency_key"]).limit(1).execute().data or [])
        if existing:
            return existing[0]
        raise


def queue_email(supabase, gym_id, member, subject, body, *, category="operational",
                purpose="Member email", scheduled_for=None, key=None, button=None, design=None, campaign_id=None, auto_kind=None, auto_ref=None):
    mid = member.get("id")
    if not mid:
        raise ValueError("A member id is required to queue a member email.")
    return enqueue(supabase, gym_id=gym_id, member_id=mid, channel="email", category=category,
                   purpose=purpose, payload={"subject": str(subject or ""), "body": str(body or ""),
                                             "button": button, "design": design, "auto_kind": auto_kind, "auto_ref": auto_ref, "member": {
                                                 "id": mid, "email": member.get("email"),
                                                 "full_name": member.get("full_name") or member.get("name")}},
                   scheduled_for=scheduled_for, key=key, campaign_id=campaign_id)


def queue_whatsapp_template(supabase, gym_id, member, template_name, params, *, category="operational",
                            purpose="Member WhatsApp", scheduled_for=None, key=None, meta=None):
    mid = member.get("id")
    if not mid:
        raise ValueError("A member id is required to queue a member WhatsApp message.")
    return enqueue(supabase, gym_id=gym_id, member_id=mid, channel="whatsapp", category=category,
                   purpose=purpose, payload={"template_name": template_name, "params": list(params or []),
                                             "meta": meta or {}},
                   scheduled_for=scheduled_for, key=key)


def queue_whatsapp_text(supabase, gym_id, member, body, *, category="operational",
                         purpose="Manual member WhatsApp", key=None):
    mid = member.get("id")
    if not mid:
        raise ValueError("A member id is required to queue a member WhatsApp message.")
    return enqueue(supabase, gym_id=gym_id, member_id=mid, channel="whatsapp", category=category,
                   purpose=purpose, payload={"text_body": str(body or "")}, key=key)


def queue_sms(supabase, gym_id, member, body, *, category="operational", purpose="Member SMS",
              scheduled_for=None, key=None, auto_kind=None, auto_ref=None):
    mid = member.get("id")
    if not mid:
        raise ValueError("A member id is required to queue a member SMS.")
    return enqueue(supabase, gym_id=gym_id, member_id=mid, channel="sms", category=category,
                   purpose=purpose, payload={"body": str(body or ""), "auto_kind": auto_kind, "auto_ref": auto_ref},
                   scheduled_for=scheduled_for, key=key)


def _member(supabase, job):
    rows = (supabase.table("members").select("*").eq("id", job["member_id"])
            .eq("gym_id", job["gym_id"]).limit(1).execute().data or [])
    return rows[0] if rows else None


def _gym_profile(supabase, gym_id):
    gyms = (supabase.table("gyms").select("id,business_name,owner_id")
            .eq("id", gym_id).limit(1).execute().data or [])
    if not gyms:
        return {"gym_id": gym_id, "business_name": "your gym", "settings": {}}
    gym = gyms[0]
    profile = {}
    if gym.get("owner_id"):
        rows = (supabase.table("profiles").select("id,business_name,full_name,settings,created_at")
                .eq("id", gym["owner_id"]).limit(1).execute().data or [])
        if rows:
            profile = rows[0]
    profile["gym_id"] = gym_id
    profile["business_name"] = profile.get("business_name") or gym.get("business_name") or "your gym"
    return profile


def _mark_auto_message(supabase, job, status):
    payload = job.get("payload") or {}
    kind, ref = payload.get("auto_kind"), payload.get("auto_ref")
    if not kind or not ref:
        return
    try:
        update = (supabase.table("auto_messages").update({
            "status": status, "sent_at": now_utc().isoformat()
        }).eq("gym_id", job["gym_id"]).eq("member_id", job["member_id"])
          .eq("kind", kind).eq("ref", ref))
        if status != "sent":
            update = update.neq("status", "sent")
        update.execute()
    except Exception:
        log.exception("Could not update automatic-message ledger for queue job %s", job.get("id"))

def _was_delivered(supabase, queue_id):
    try:
        return (supabase.table("messages").select("provider_id")
                .contains("meta", {"queue_id": str(queue_id)}).limit(1).execute().data or [])
    except Exception:
        return []


def _record_event(supabase, job, status, detail="", provider_id=None):
    try:
        if job.get("id"):
            prior = (supabase.table(EVENT_TABLE).select("id").eq("queue_id", job["id"])
                     .eq("status", status).limit(1).execute().data or [])
            if prior:
                return
    except Exception:
        pass
    row = {"gym_id": job["gym_id"], "member_id": job["member_id"], "campaign_id": job.get("campaign_id"),
           "category": job["category"], "channel": job["channel"], "status": status,
           "detail": str(detail or "")[:500], "created_at": now_utc().isoformat()}
    # Newer migrations add these optional trace fields; keep old installations compatible.
    try:
        row.update({"source": "queue", "queue_id": job.get("id"), "provider_id": provider_id})
        supabase.table(EVENT_TABLE).insert(row).execute()
    except Exception:
        row.pop("source", None); row.pop("queue_id", None); row.pop("provider_id", None)
        try:
            supabase.table(EVENT_TABLE).insert(row).execute()
        except Exception:
            log.exception("Could not write communication event for queue job %s", job.get("id"))


def dispatch(supabase, job):
    """Deliver one claimed job using existing channel adapters and their consent/logging rules."""
    member = _member(supabase, job)
    if not member or member.get("archived"):
        return False, "Member no longer exists or is archived.", None
    payload = job.get("payload") or {}
    # A provider may have accepted a message immediately before a worker crash.
    prior = _was_delivered(supabase, job.get("id"))
    if prior:
        return True, "Already delivered by an earlier queue attempt.", prior[0].get("provider_id")
    if job["category"] == "marketing":
        since = (now_utc() - timedelta(days=7)).isoformat()
        recent = (supabase.table(EVENT_TABLE).select("id").eq("gym_id", job["gym_id"])
                  .eq("member_id", job["member_id"]).eq("category", "marketing")
                  .eq("status", "sent").gte("created_at", since).limit(1).execute().data or [])
        if recent:
            return False, "Marketing frequency cap: a marketing message was sent within the last seven days.", None
    if job["category"] == "marketing":
        if job["channel"] == "email" and member.get("email_opt_out"):
            return False, "Member has unsubscribed from email.", None
        if job["channel"] == "whatsapp" and member.get("whatsapp_opt_out"):
            return False, "Member has opted out of WhatsApp.", None
    if job["channel"] == "email":
        import gympulse_campaigns as campaigns
        profile = _gym_profile(supabase, job["gym_id"])
        ok, detail = campaigns.email_member(supabase, job["gym_id"], member,
                                             payload.get("subject", ""), payload.get("body", ""),
                                             payload.get("button"), payload.get("design"), idempotency_key=job.get("idempotency_key"),
                                             profile=profile, category=job["category"], queue_id=str(job.get("id")))
        return bool(ok), detail, None
    if job["channel"] == "whatsapp":
        import gympulse_whatsapp as whatsapp
        if "text_body" in payload:
            # Free-form WhatsApp text is only valid inside Meta's 24-hour customer-care window.
            import gympulse_followups as followups
            if not followups._in_whatsapp_window(supabase, member["id"]):
                return False, "WhatsApp customer-care window expired before delivery; use an approved template.", None
            digits = whatsapp.to_digits(member.get("phone"))
            if not digits or not whatsapp.ready():
                return False, "WhatsApp is not configured or the member has no valid WhatsApp number.", None
            provider_id = whatsapp.send_text(digits, payload.get("text_body", ""))
            whatsapp.log(supabase, job["gym_id"], member["id"], payload.get("text_body", ""),
                         provider_id, digits, {"kind": "smart_communications_queue",
                         "queue_id": str(job.get("id")), "category": job["category"]})
            return True, "WhatsApp message sent.", provider_id

        if member.get("whatsapp_opt_out"):
            return False, "Member has opted out of WhatsApp.", None
        # A previous attempt may have reached Meta even if the worker lost its response.
        prior = _was_delivered(supabase, job.get("id"))
        if prior:
            return True, "Already delivered by an earlier queue attempt.", prior[0].get("provider_id")
        profile = _gym_profile(supabase, job["gym_id"])
        if payload.get("automation_kind"):
            ok, detail = whatsapp.send_member(
                supabase, job["gym_id"], member, payload["automation_kind"], payload.get("auto_ref"),
                payload.get("subject", ""), payload.get("body", ""), payload.get("buttons") or [],
                profile=profile, queue_id=str(job.get("id")),
                allow_sms_fallback=job["category"] == "operational")
            if not ok and member.get("email"):
                import gympulse_campaigns as campaigns
                ok, detail = campaigns.email_member(supabase, job["gym_id"], member,
                    payload.get("subject", ""), payload.get("body", ""),
                    idempotency_key=job.get("idempotency_key"), profile=profile,
                    category=job["category"], queue_id=str(job.get("id")))
            return bool(ok), detail, None
        digits = whatsapp.to_digits(member.get("phone"))
        try:
            if not whatsapp.ready():
                raise RuntimeError("WhatsApp is not configured.")
            if not digits:
                raise RuntimeError("Member has no valid WhatsApp number.")
            provider_id = whatsapp.send_template(digits, payload["template_name"], payload.get("params") or [])
            whatsapp.log(supabase, job["gym_id"], member["id"],
                         payload.get("body") or f"Template: {payload['template_name']}",
                         provider_id, digits, {"template": payload["template_name"],
                                                "kind": "smart_communications_queue",
                                                "queue_id": str(job.get("id")), "category": job["category"], **(payload.get("meta") or {})})
            return True, "WhatsApp template sent.", provider_id
        except Exception as wa_error:
            if member.get("email"):
                import gympulse_campaigns as campaigns
                profile = _gym_profile(supabase, job["gym_id"])
                ok, detail = campaigns.email_member(
                    supabase, job["gym_id"], member,
                    payload.get("subject") or "A message from your gym",
                    payload.get("body") or f"Your gym has sent you an update: {wa_error}",
                    idempotency_key=job.get("idempotency_key"), profile=profile,
                    category=job["category"], queue_id=str(job.get("id")))
                if ok:
                    return True, f"WhatsApp unavailable; email fallback sent. {detail}", None
            return False, str(wa_error), None
    if job["channel"] == "sms":
        prior = _was_delivered(supabase, job.get("id"))
        if prior:
            return True, "Already delivered by an earlier queue attempt.", prior[0].get("provider_id")
        if job["category"] == "marketing":
            return False, "Marketing SMS requires a recorded SMS consent preference.", None
        import gympulse_sms as sms
        ok, detail = sms.send_member(supabase, job["gym_id"], member, payload.get("body", ""),
                                     {"kind": "smart_communications_queue", "queue_id": str(job.get("id")), "category": job["category"]})
        return bool(ok), detail, detail if ok else None
    return False, "Unsupported channel.", None


def retry_delay_seconds(attempts):
    """Short, bounded retry delays keep transient provider failures from missing their window."""
    attempt = max(1, int(attempts or 1))
    return min(1800, 30 * (2 ** (attempt - 1)))


def process_queue(supabase, *, limit=50, dry_run=False, logger=print, recover_stale=True):
    """Claim due jobs with compare-and-set, deliver, and retry temporary failures safely.

    Jobs are ordered by intended delivery time. A continuous worker calls this with
    limit=1 so independent consumers can claim jobs in parallel.
    """
    now_dt = now_utc()
    now = now_dt.isoformat()
    # Recover abandoned jobs periodically, not on every short polling pass.
    if recover_stale:
        try:
            stale_before = (now_dt - timedelta(minutes=20)).isoformat()
            stale = (supabase.table(QUEUE_TABLE).select("id").eq("status", "processing")
                     .lt("locked_at", stale_before).limit(200).execute().data or [])
            for item in stale:
                supabase.table(QUEUE_TABLE).update({
                    "status": "queued", "next_attempt_at": now, "locked_at": None,
                    "lock_token": None, "last_error": "Recovered after worker lease expired.",
                    "updated_at": now,
                }).eq("id", item["id"]).eq("status", "processing").execute()
        except Exception:
            log.exception("Could not recover stale communication queue leases")
    rows = (supabase.table(QUEUE_TABLE).select("*").eq("status", "queued")
            .lte("next_attempt_at", now).order("scheduled_for").order("created_at")
            .limit(max(1, min(int(limit), 200))).execute().data or [])
    totals = {"sent": 0, "failed": 0, "skipped": 0, "retried": 0}
    for candidate in rows:
        if dry_run:
            logger(f"DRY RUN: would process {candidate.get('channel')} job {candidate.get('id')}")
            continue
        claimed = (supabase.table(QUEUE_TABLE).update({
            "status": "processing", "locked_at": now, "lock_token": str(uuid.uuid4()),
            "attempts": int(candidate.get("attempts") or 0) + 1, "updated_at": now,
        }).eq("id", candidate["id"]).eq("status", "queued").execute().data or [])
        if not claimed:
            continue
        job = claimed[0]
        try:
            # Re-check the lease after claiming: a renewal/check-in trigger may have cancelled it.
            live = (supabase.table(QUEUE_TABLE).select("status,lock_token").eq("id", job["id"])
                    .limit(1).execute().data or [])
            if not live or live[0].get("status") != "processing" or live[0].get("lock_token") != job.get("lock_token"):
                continue
            ok, detail, provider_id = dispatch(supabase, job)
            if ok:
                status = "sent"
                totals["sent"] += 1
                _record_event(supabase, job, status, detail, provider_id)
                _mark_auto_message(supabase, job, "sent")
                supabase.table(QUEUE_TABLE).update({
                    "status": "sent", "provider_id": provider_id, "last_error": None,
                    "sent_at": now_utc().isoformat(), "updated_at": now_utc().isoformat(),
                    "locked_at": None, "lock_token": None,
                }).eq("id", job["id"]).eq("status", "processing").eq("lock_token", job["lock_token"]).execute()
            else:
                permanent = any(x in str(detail).lower() for x in (
                    "unsubscribed", "opted out", "no valid", "no email", "archived",
                    "no longer exists", "requires a recorded", "not configured", "frequency cap"))
                attempts = int(job.get("attempts") or 1)
                retry = not permanent and attempts < int(job.get("max_attempts") or 5)
                if retry:
                    delay = retry_delay_seconds(attempts)
                    next_at = now_utc() + timedelta(seconds=delay)
                    totals["retried"] += 1
                    _record_event(supabase, job, "failed", f"Attempt {attempts}: {detail}")
                    supabase.table(QUEUE_TABLE).update({
                        "status": "queued", "next_attempt_at": next_at.isoformat(),
                        "last_error": str(detail)[:500], "locked_at": None, "lock_token": None,
                        "updated_at": now_utc().isoformat(),
                    }).eq("id", job["id"]).eq("status", "processing").eq("lock_token", job["lock_token"]).execute()
                else:
                    totals["skipped" if permanent else "failed"] += 1
                    final_status = "skipped" if permanent else "failed"
                    _record_event(supabase, job, final_status, detail)
                    _mark_auto_message(supabase, job, final_status)
                    supabase.table(QUEUE_TABLE).update({
                        "status": final_status, "last_error": str(detail)[:500],
                        "locked_at": None, "lock_token": None, "updated_at": now_utc().isoformat(),
                    }).eq("id", job["id"]).eq("status", "processing").eq("lock_token", job["lock_token"]).execute()
        except Exception as exc:
            attempts = int(job.get("attempts") or 1)
            retry = attempts < int(job.get("max_attempts") or 5)
            _record_event(supabase, job, "failed", f"Attempt {attempts}: {exc}")
            if retry:
                next_at = now_utc() + timedelta(seconds=retry_delay_seconds(attempts))
                totals["retried"] += 1
                supabase.table(QUEUE_TABLE).update({
                    "status": "queued", "next_attempt_at": next_at.isoformat(),
                    "last_error": str(exc)[:500], "locked_at": None, "lock_token": None,
                    "updated_at": now_utc().isoformat(),
                }).eq("id", job["id"]).eq("status", "processing").eq("lock_token", job["lock_token"]).execute()
            else:
                totals["failed"] += 1
                _mark_auto_message(supabase, job, "failed")
                supabase.table(QUEUE_TABLE).update({
                    "status": "failed", "last_error": str(exc)[:500],
                    "locked_at": None, "lock_token": None, "updated_at": now_utc().isoformat(),
                }).eq("id", job["id"]).eq("status", "processing").eq("lock_token", job["lock_token"]).execute()
    # Close scheduled campaigns only when every recipient job has reached a terminal state.
    campaign_ids = {r.get("campaign_id") for r in rows if r.get("campaign_id")}
    for campaign_id in campaign_ids:
        try:
            statuses = (supabase.table(QUEUE_TABLE).select("status").eq("campaign_id", campaign_id)
                        .execute().data or [])
            if statuses and all(r.get("status") in ("sent", "failed", "skipped", "cancelled") for r in statuses):
                final = "sent" if any(r.get("status") == "sent" for r in statuses) else "failed"
                supabase.table("communication_campaigns").update({
                    "status": final, "updated_at": now_utc().isoformat()
                }).eq("id", campaign_id).eq("status", "scheduled").execute()
        except Exception:
            log.exception("Could not finalise scheduled campaign %s", campaign_id)
    logger("Communication queue: " + ", ".join(f"{k}={v}" for k, v in totals.items()))
    return totals
