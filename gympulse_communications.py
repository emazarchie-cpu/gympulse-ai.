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


def queue_emails(supabase, gym_id, items, *, category="marketing", purpose="Member email",
                 scheduled_for=None, campaign_id=None, chunk=500):
    """Queue many member emails with a few bulk inserts. items: dicts with member, subject, body,
    and optional button, design and key. A repeated key is skipped, never sent twice.
    Returns how many jobs were newly queued."""
    when = (scheduled_for or now_utc())
    when = when.isoformat() if hasattr(when, "isoformat") else str(when)
    stamp = now_utc().isoformat()
    rows = []
    for item in items:
        member = item["member"]
        mid = member.get("id")
        if not mid:
            continue
        payload = {"subject": str(item.get("subject") or ""), "body": str(item.get("body") or ""),
                   "button": item.get("button"), "design": item.get("design"),
                   "member": {"id": mid, "email": member.get("email"),
                              "full_name": member.get("full_name") or member.get("name")}}
        # Roster rows come from pandas: NaN and timestamps aren't valid JSON, so normalise them.
        payload = json.loads(json.dumps(payload, default=str), parse_constant=lambda _c: None)
        rows.append({
            "gym_id": str(gym_id), "member_id": str(mid), "campaign_id": campaign_id, "channel": "email",
            "category": category, "purpose": str(purpose or "Member email")[:120], "payload": payload,
            "status": "queued", "scheduled_for": when, "next_attempt_at": when,
            "idempotency_key": item.get("key") or idempotency_key(
                gym_id, mid, "email", purpose, json.dumps(payload, sort_keys=True, default=str)),
            "attempts": 0, "max_attempts": 5, "created_at": stamp, "updated_at": stamp,
        })
    queued = 0
    for part in [rows[i:i + chunk] for i in range(0, len(rows), chunk)]:
        result = (supabase.table(QUEUE_TABLE)
                  .upsert(part, on_conflict="idempotency_key", ignore_duplicates=True).execute())
        queued += len(result.data or [])
    return queued


def queue_whatsapp_template(supabase, gym_id, member, template_name, params, *, category="operational",
                            purpose="Member WhatsApp", scheduled_for=None, key=None, meta=None,
                            url_suffix=None, subject=None, body=None):
    """subject and body are the email sent instead if WhatsApp can't deliver (e.g. template not approved)."""
    mid = member.get("id")
    if not mid:
        raise ValueError("A member id is required to queue a member WhatsApp message.")
    payload = {"template_name": template_name, "params": list(params or []), "meta": meta or {}}
    if url_suffix:
        payload["url_suffix"] = url_suffix
    if subject:
        payload["subject"], payload["body"] = subject, body or ""
    return enqueue(supabase, gym_id=gym_id, member_id=mid, channel="whatsapp", category=category,
                   purpose=purpose, payload=payload, scheduled_for=scheduled_for, key=key)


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
    if job["category"] == "marketing" and not is_newsletter(job):
        since = (now_utc() - timedelta(days=7)).isoformat()
        recent = (supabase.table(EVENT_TABLE).select("id").eq("gym_id", job["gym_id"])
                  .eq("member_id", job["member_id"]).eq("category", "marketing")
                  .eq("status", "sent").gte("created_at", since).limit(1).execute().data or [])
        if recent:
            return False, "Marketing frequency cap: a marketing message was sent within the last seven days.", None
    if not_joined(job, member):
        return False, "Member hasn't joined the newsletter.", None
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
                                             profile=profile, category=job["category"], queue_id=str(job.get("id")),
                                             campaign_id=job.get("campaign_id"))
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
            provider_id = whatsapp.send_template(digits, payload["template_name"], payload.get("params") or [],
                                                 url_suffix=payload.get("url_suffix"))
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


PERMANENT_HINTS = ("unsubscribed", "opted out", "hasn't joined the newsletter", "no valid", "no email", "archived",
                   "no longer exists", "requires a recorded", "not configured", "frequency cap")
TERMINAL = ("sent", "failed", "skipped", "cancelled")


def is_newsletter(job):
    """Newsletter-style emails skip the 7-day limit, which is for promotions. Only members who joined
    the newsletter get the gym newsletter itself (not_joined)."""
    design = (job.get("payload") or {}).get("design") or {}
    return isinstance(design, dict) and design.get("style") == "newsletter"


def not_joined(job, member):
    """The gym newsletter goes only to members who joined it (members.newsletter_at)."""
    return str(job.get("purpose") or "") == "Newsletter" and not (member or {}).get("newsletter_at")


def is_permanent(detail):
    return any(x in str(detail).lower() for x in PERMANENT_HINTS)


def _lease(query, job):
    return query.eq("id", job["id"]).eq("status", "processing").eq("lock_token", job["lock_token"])


def _settle(supabase, job, ok, detail, provider_id, totals, crashed=False):
    """Record one claimed job's outcome: sent, retry later, or a final skip or failure."""
    stamp = now_utc().isoformat()
    if ok:
        totals["sent"] += 1
        _record_event(supabase, job, "sent", detail, provider_id)
        _mark_auto_message(supabase, job, "sent")
        _lease(supabase.table(QUEUE_TABLE).update({
            "status": "sent", "provider_id": provider_id, "last_error": None,
            "sent_at": stamp, "updated_at": stamp, "locked_at": None, "lock_token": None,
        }), job).execute()
        return
    attempts = int(job.get("attempts") or 1)
    permanent = not crashed and is_permanent(detail)
    if not permanent and attempts < int(job.get("max_attempts") or 5):
        totals["retried"] += 1
        _record_event(supabase, job, "failed", f"Attempt {attempts}: {detail}")
        next_at = now_utc() + timedelta(seconds=retry_delay_seconds(attempts))
        _lease(supabase.table(QUEUE_TABLE).update({
            "status": "queued", "next_attempt_at": next_at.isoformat(), "last_error": str(detail)[:500],
            "locked_at": None, "lock_token": None, "updated_at": stamp,
        }), job).execute()
        return
    final = "skipped" if permanent else "failed"
    totals[final] += 1
    _record_event(supabase, job, final, f"Attempt {attempts}: {detail}" if crashed else detail)
    _mark_auto_message(supabase, job, final)
    _lease(supabase.table(QUEUE_TABLE).update({
        "status": final, "last_error": str(detail)[:500],
        "locked_at": None, "lock_token": None, "updated_at": stamp,
    }), job).execute()


def finalise_campaigns(supabase, campaign_ids):
    """Close a campaign only when every recipient job has reached a terminal state."""
    for campaign_id in {c for c in campaign_ids if c}:
        try:
            statuses = (supabase.table(QUEUE_TABLE).select("status").eq("campaign_id", campaign_id)
                        .execute().data or [])
            if statuses and all(r.get("status") in TERMINAL for r in statuses):
                final = "sent" if any(r.get("status") == "sent" for r in statuses) else "failed"
                supabase.table("communication_campaigns").update({
                    "status": final, "updated_at": now_utc().isoformat()
                }).eq("id", campaign_id).eq("status", "scheduled").execute()
        except Exception:
            log.exception("Could not finalise scheduled campaign %s", campaign_id)


def recover_stale_leases(supabase):
    now = now_utc().isoformat()
    try:
        stale_before = (now_utc() - timedelta(minutes=20)).isoformat()
        stale = (supabase.table(QUEUE_TABLE).select("id").eq("status", "processing")
                 .lt("locked_at", stale_before).limit(500).execute().data or [])
        for item in stale:
            supabase.table(QUEUE_TABLE).update({
                "status": "queued", "next_attempt_at": now, "locked_at": None,
                "lock_token": None, "last_error": "Recovered after worker lease expired.",
                "updated_at": now,
            }).eq("id", item["id"]).eq("status", "processing").execute()
    except Exception:
        log.exception("Could not recover stale communication queue leases")


def process_queue(supabase, *, limit=50, dry_run=False, logger=print, recover_stale=True, channels=None):
    """Claim due jobs with compare-and-set, deliver, and retry temporary failures safely.

    Jobs are ordered by intended delivery time. A continuous worker calls this with
    limit=1 so independent consumers can claim jobs in parallel. channels limits the
    run to some channels (the batch email path handles email on scheduled runs).
    """
    now = now_utc().isoformat()
    # Recover abandoned jobs periodically, not on every short polling pass.
    if recover_stale:
        recover_stale_leases(supabase)
    query = (supabase.table(QUEUE_TABLE).select("*").eq("status", "queued")
             .lte("next_attempt_at", now))
    if channels:
        query = query.in_("channel", list(channels))
    rows = (query.order("scheduled_for").order("created_at")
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
            _settle(supabase, job, ok, detail, provider_id, totals)
        except Exception as exc:
            try:
                _settle(supabase, job, False, str(exc), None, totals, crashed=True)
            except Exception:
                log.exception("Could not record the outcome of queue job %s", job.get("id"))
    finalise_campaigns(supabase, [r.get("campaign_id") for r in rows])
    logger("Communication queue: " + ", ".join(f"{k}={v}" for k, v in totals.items()))
    return totals


# ------------------------------------------------------------------ batch email delivery
BATCH_SIZE = 100


def _chunks(items, size):
    items = list(items)
    for i in range(0, len(items), size):
        yield items[i:i + size]


def _claim_batch(supabase, rows):
    """Claim rows in bulk (one update per attempt count) under a single lease token."""
    token, stamp = str(uuid.uuid4()), now_utc().isoformat()
    by_attempts = {}
    for row in rows:
        by_attempts.setdefault(int(row.get("attempts") or 0), []).append(row["id"])
    claimed = []
    for attempts, ids in by_attempts.items():
        claimed += (supabase.table(QUEUE_TABLE).update({
            "status": "processing", "locked_at": stamp, "lock_token": token,
            "attempts": attempts + 1, "updated_at": stamp,
        }).in_("id", ids).eq("status", "queued").eq("attempts", attempts).execute().data or [])
    return claimed, token


def _delivered_ids(supabase, jobs):
    """Queue ids that already have a logged provider message (a worker stopped after sending)."""
    ids = [str(j["id"]) for j in jobs]
    try:
        rows = (supabase.table("messages").select("provider_id,meta")
                .in_("meta->>queue_id", ids).execute().data or [])
        return {str((r.get("meta") or {}).get("queue_id")): r.get("provider_id") for r in rows}
    except Exception:
        found = {}
        for qid in ids:
            prior = _was_delivered(supabase, qid)
            if prior:
                found[qid] = prior[0].get("provider_id")
        return found


def _recent_marketing_members(supabase, member_ids):
    """Members who had a marketing message in the last seven days, or None if that can't be checked."""
    since = (now_utc() - timedelta(days=7)).isoformat()
    ids, capped, checked = list(member_ids), set(), False
    if not ids:
        return capped
    try:
        rows = (supabase.table(EVENT_TABLE).select("member_id").in_("member_id", ids)
                .eq("category", "marketing").eq("status", "sent").gte("created_at", since)
                .execute().data or [])
        capped |= {str(r["member_id"]) for r in rows}
        checked = True
    except Exception:
        pass
    try:
        rows = (supabase.table("messages").select("member_id").in_("member_id", ids)
                .eq("direction", "out").contains("meta", {"category": "marketing"})
                .gte("created_at", since).execute().data or [])
        capped |= {str(r["member_id"]) for r in rows}
        checked = True
    except Exception:
        pass
    return capped if checked else None


def _settle_sent(supabase, sent, totals):
    """Log a batch of delivered emails with a few bulk writes. sent: [(job, msg, provider_id)]."""
    import gympulse_followups as fu
    stamp = now_utc().isoformat()
    logs = [{"gym_id": j["gym_id"], "member_id": j["member_id"], "channel": "email", "direction": "out",
             "subject": m["subject"], "body": m["log_body"], "status": "sent", "provider_id": pid or None,
             "is_read": True, "meta": {"category": j["category"], "queue_id": str(j["id"]),
                                       **({"campaign_id": str(j["campaign_id"])} if j.get("campaign_id") else {})}}
            for j, m, pid in sent]
    try:
        supabase.table("messages").insert(logs).execute()
    except Exception:
        for row in logs:
            fu.log_message(supabase, row["gym_id"], row["member_id"], "email", "out", row["body"],
                           row["subject"], provider_id=row["provider_id"], meta=row["meta"])
    events = [{"gym_id": j["gym_id"], "member_id": j["member_id"], "campaign_id": j.get("campaign_id"),
               "category": j["category"], "channel": "email", "status": "sent",
               "detail": f"Email sent to {m['to']}."[:500], "created_at": stamp, "source": "queue",
               "queue_id": j["id"], "provider_id": pid or None} for j, m, pid in sent]
    try:
        supabase.table(EVENT_TABLE).insert(events).execute()
    except Exception:
        for (j, m, pid) in sent:
            _record_event(supabase, j, "sent", f"Email sent to {m['to']}.", pid)
    by_token = {}
    for j, _m, _pid in sent:
        by_token.setdefault(j["lock_token"], []).append(j["id"])
        _mark_auto_message(supabase, j, "sent")
    for token, ids in by_token.items():
        supabase.table(QUEUE_TABLE).update({
            "status": "sent", "last_error": None, "sent_at": stamp, "updated_at": stamp,
            "locked_at": None, "lock_token": None,
        }).in_("id", ids).eq("status", "processing").eq("lock_token", token).execute()
    totals["sent"] += len(sent)


def process_email_batch(supabase, *, size=BATCH_SIZE, logger=print):
    """Claim up to `size` due email jobs and deliver them in one provider request.

    The same rules as dispatch() apply to every job: archived members, unsubscribes,
    missing addresses and the 7-day marketing limit (newsletters excepted)."""
    import gympulse_campaigns as campaigns
    totals = {"sent": 0, "failed": 0, "skipped": 0, "retried": 0}
    if not campaigns.ready():
        logger("Email is not switched on (RESEND_API_KEY); email jobs stay queued.")
        return totals
    now = now_utc().isoformat()
    rows = (supabase.table(QUEUE_TABLE).select("*").eq("status", "queued").eq("channel", "email")
            .lte("next_attempt_at", now).order("scheduled_for").order("created_at")
            .limit(max(1, min(int(size), campaigns.BATCH_MAX))).execute().data or [])
    if not rows:
        return totals
    jobs, token = _claim_batch(supabase, rows)
    if not jobs:
        return totals
    members = {}
    for ids in _chunks({j["member_id"] for j in jobs}, 100):
        for m in supabase.table("members").select("*").in_("id", ids).execute().data or []:
            members[str(m["id"])] = m
    delivered = _delivered_ids(supabase, jobs)
    capped = _recent_marketing_members(
        supabase, {j["member_id"] for j in jobs if j["category"] == "marketing" and not is_newsletter(j)})
    brands, ready, already = {}, [], []
    for job in jobs:
        try:
            member = members.get(str(job["member_id"]))
            if not member or member.get("archived") or str(member.get("gym_id")) != str(job["gym_id"]):
                _settle(supabase, job, False, "Member no longer exists or is archived.", None, totals)
                continue
            if str(job["id"]) in delivered:
                already.append((job, {"subject": "", "log_body": "", "to": ""}, delivered[str(job["id"])]))
                continue
            name = member.get("full_name") or "This member"
            if job["category"] == "marketing" and not is_newsletter(job):
                if capped is None:
                    _settle(supabase, job, False, "Marketing history could not be verified.", None, totals)
                    continue
                if str(job["member_id"]) in capped:
                    _settle(supabase, job, False, "Marketing frequency cap: a marketing message was "
                            "sent within the last seven days.", None, totals)
                    continue
            if "@" not in str(member.get("email") or ""):
                _settle(supabase, job, False, f"{name} has no email address.", None, totals)
                continue
            if not campaigns.deliverable(member.get("email")):
                _settle(supabase, job, False, f"{name} has no valid email address "
                        f"({member.get('email')} is a placeholder).", None, totals)
                continue
            if member.get("email_opt_out"):
                _settle(supabase, job, False, f"{name} unsubscribed from email.", None, totals)
                continue
            if not_joined(job, member):
                _settle(supabase, job, False, f"{name} hasn't joined the newsletter.", None, totals)
                continue
            gid = str(job["gym_id"])
            if gid not in brands:
                brands[gid] = campaigns.brand(_gym_profile(supabase, gid))
            b = brands[gid]
            payload = job.get("payload") or {}
            msg = campaigns.build_member_email(b, member, payload.get("subject", ""), payload.get("body", ""),
                                               payload.get("button"), payload.get("design"),
                                               member.get("unsub_token"))
            ready.append((job, msg, campaigns.email_payload(msg["to"], msg["subject"], msg["html"],
                                                             msg["text"], b, msg["unsub"])))
        except Exception as exc:
            _settle(supabase, job, False, str(exc), None, totals, crashed=True)
    if already:
        # Delivered before a worker stopped: close them without logging a second message.
        for job, _m, pid in already:
            _settle(supabase, job, True, "Already delivered by an earlier queue attempt.", pid, totals)
    # A renewal or check-in may have cancelled some jobs while they were prepared.
    if ready:
        live = {}
        for ids in _chunks([j["id"] for j, _m, _p in ready], 100):
            for r in (supabase.table(QUEUE_TABLE).select("id,status,lock_token").in_("id", ids)
                      .execute().data or []):
                live[r["id"]] = r
        ready = [(j, m, p) for j, m, p in ready
                 if live.get(j["id"], {}).get("status") == "processing"
                 and live.get(j["id"], {}).get("lock_token") == token]
    if ready:
        key = idempotency_key("batch", *sorted(str(j["id"]) for j, _m, _p in ready),
                              sum(int(j.get("attempts") or 0) for j, _m, _p in ready))
        try:
            ids = campaigns.send_batch([p for _j, _m, p in ready], idempotency_key=key)
            _settle_sent(supabase, [(j, m, pid) for (j, m, _p), pid in zip(ready, ids)], totals)
        except campaigns.EmailError as exc:
            if exc.status and exc.status < 500 and exc.status != 429:
                # The batch was refused as a whole (one bad address can do this): send one by one.
                _send_singly(supabase, ready, totals)
            else:
                for job, _m, _p in ready:
                    _settle(supabase, job, False, str(exc), None, totals)
        except Exception as exc:
            for job, _m, _p in ready:
                _settle(supabase, job, False, str(exc), None, totals)
    finalise_campaigns(supabase, [j.get("campaign_id") for j in jobs])
    logger("Email batch: " + ", ".join(f"{k}={v}" for k, v in totals.items()))
    return totals


def _send_singly(supabase, ready, totals):
    import time
    import gympulse_campaigns as campaigns
    for job, msg, payload in ready:
        try:
            pid = campaigns._post("/emails", payload, job.get("idempotency_key")).get("id", "")
            _settle_sent(supabase, [(job, msg, pid)], totals)
        except Exception as exc:
            _settle(supabase, job, False, str(exc), None, totals)
        time.sleep(0.5)     # stay inside the provider's per-second limit


def drain(supabase, *, budget_seconds=900, logger=print):
    """Deliver everything that is due, until the queue is empty or the time budget runs out.
    Email goes out in batches of 100; WhatsApp and SMS one at a time."""
    import time
    started = time.monotonic()
    totals = {"sent": 0, "failed": 0, "skipped": 0, "retried": 0}
    recover_stale_leases(supabase)
    while time.monotonic() - started < budget_seconds:
        email = process_email_batch(supabase, logger=logger)
        other = process_queue(supabase, limit=50, logger=logger, recover_stale=False,
                              channels=("whatsapp", "sms"))
        for k in totals:
            totals[k] += email[k] + other[k]
        if not any(email.values()) and not any(other.values()):
            break
    logger("Communication queue drained: " + ", ".join(f"{k}={v}" for k, v in totals.items()))
    return totals
