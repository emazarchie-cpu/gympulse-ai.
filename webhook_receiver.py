"""GymPulse AI inbound webhooks: WhatsApp, email and Paystack.

Run as a dedicated web service (never expose Streamlit or a service-role key):
    uvicorn webhook_receiver:app --host 0.0.0.0 --port $PORT

Required environment:
    SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, PAYSTACK_SECRET_KEY
    WHATSAPP_VERIFY_TOKEN, WHATSAPP_APP_SECRET (WhatsApp routes)
    RESEND_WEBHOOK_SECRET (Resend Svix signing secret)
"""
import base64
import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Request, Response
from supabase import create_client

app = FastAPI(title="GymPulse AI Webhooks")
sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
VERIFY_TOKEN = os.environ.get("WHATSAPP_VERIFY_TOKEN", "")
EMAIL_SECRET = os.environ.get("EMAIL_WEBHOOK_SECRET", "")
RESEND_WEBHOOK_SECRET = os.environ.get("RESEND_WEBHOOK_SECRET", "")
PAYSTACK_SECRET = os.environ.get("PAYSTACK_SECRET_KEY", "")


def digits(phone):
    d = re.sub(r"\D", "", str(phone or ""))
    if d.startswith("00"):
        d = d[2:]
    elif d.startswith("0") and len(d) == 11:
        d = "234" + d[1:]
    return d


def members_matching(phone=None, email=None):
    rows = (sb.table("members").select("id, gym_id, phone, email")
            .eq("archived", False).execute().data or [])
    found = []
    for r in rows:
        if phone:
            a, b = digits(r.get("phone")), digits(phone)
            if a and b and (a == b or a[-10:] == b[-10:]):
                found.append(r)
        elif email and (r.get("email") or "").strip().lower() == email.strip().lower():
            found.append(r)
    return found


def save(member, channel, body, subject=None):
    sb.table("messages").insert({
        "gym_id": member["gym_id"], "member_id": member["id"], "channel": channel,
        "direction": "in", "subject": subject, "body": body or "(no text)",
        "status": "received", "is_read": False,
    }).execute()


def _paystack_signature_valid(raw, signature):
    if not PAYSTACK_SECRET or not signature:
        return False
    expected = hmac.new(PAYSTACK_SECRET.encode(), raw, hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def _event_key(event, data):
    # Paystack does not send a universal event ID; derive a stable key from its
    # event name and transaction/subscription/invoice reference.
    ref = (data.get("reference") or data.get("subscription_code") or
           data.get("invoice_code") or data.get("id") or "")
    if not ref:
        ref = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return f"{event}:{ref}"[:250]


def _mark_attempt(reference, status, detail=None):
    try:
        sb.table("renewal_attempts").update({
            "status": status, "gateway_message": str(detail or "")[:500],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }).eq("paystack_reference", str(reference)).execute()
    except Exception:
        # A normal/manual transaction may not have a renewal attempt row.
        pass


def _notify_failed(data, metadata):
    member_id = metadata.get("member_id")
    if not member_id:
        return
    rows = (sb.table("members").select("id,gym_id,full_name,phone,whatsapp_opt_out,email")
            .eq("id", member_id).limit(1).execute().data or [])
    if not rows:
        return
    try:
        import gympulse_memberpay as gmp
        gmp._notify_renewal_failure(
            sb, rows[0], data.get("gateway_response") or "Payment could not be completed"
        )
    except Exception:
        pass


def _prioritize_clicked_followup(gym_id, member_id):
    """Prioritise an existing play or create one when an engaged member has only a suggestion."""
    if not member_id or not gym_id:
        raise ValueError("Clicked email is missing its gym or member link.")

    # Use Nigeria local date for the gym's follow-up board.
    today = datetime.now(timezone(timedelta(hours=1))).date().isoformat()
    rows = (sb.table("retention_actions").select("id,note,archived_at,status")
            .eq("gym_id", gym_id).eq("member_id", member_id).neq("status", "Done")
            .order("created_at", desc=True).limit(10).execute().data or [])
    action = next((r for r in rows if not r.get("archived_at")), None)
    stamp = f"Member clicked an email link; personal follow-up prioritised on {today}."

    if action:
        old_note = str(action.get("note") or "").strip()
        note = old_note if stamp in old_note else (old_note + "\\n" if old_note else "") + stamp
        updated = (sb.table("retention_actions").update({
            "due_date": today, "follow_up_on": today, "note": note,
        }).eq("id", action["id"]).select("id").execute().data or [])
        if not updated:
            raise RuntimeError("Clicked-email follow-up update did not return the retention action.")
        print("Prioritised clicked-email follow-up:", action["id"], "member:", member_id)
        return

    # Suggested members have no saved play yet. Create one so the click becomes
    # a visible, actionable item on the Action Centre instead of being ignored.
    created = (sb.table("retention_actions").insert({
        "gym_id": gym_id,
        "member_id": member_id,
        "action_type": "Personal follow-up after email engagement",
        "due_date": today,
        "follow_up_on": today,
        "note": stamp + " Contact the member personally and discuss their membership needs.",
    }).select("id").execute().data or [])
    if not created:
        raise RuntimeError("Clicked-email follow-up creation did not return a retention action.")
    print("Created clicked-email follow-up:", created[0]["id"], "member:", member_id)


@app.get("/")
def health():
    return {"ok": True, "service": "gympulse-webhooks"}


@app.post("/paystack/webhook")
async def paystack_webhook(request: Request):
    raw = await request.body()
    signature = request.headers.get("x-paystack-signature", "")
    if not _paystack_signature_valid(raw, signature):
        return Response(status_code=401, content="Invalid Paystack signature")
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return Response(status_code=400, content="Invalid JSON")

    event = str(payload.get("event") or "")
    data = payload.get("data") or {}
    if event not in {"charge.success", "charge.failed", "subscription.create", "subscription.disable",
                     "invoice.create", "invoice.payment_failed"}:
        return {"received": True, "ignored": event}

    key = _event_key(event, data)
    # Persist an audit-safe copy only. Paystack may include reusable
    # authorization_code values in charge payloads; never store those in logs.
    audit_payload = json.loads(json.dumps(payload))
    auth = (audit_payload.get("data") or {}).get("authorization")
    if isinstance(auth, dict):
        auth.pop("authorization_code", None)
    row = {"event_key": key, "event": event, "reference": data.get("reference"),
           "payload": audit_payload, "status": "processing",
           "received_at": datetime.now(timezone.utc).isoformat()}
    try:
        sb.table("paystack_webhook_events").insert(row).execute()
        is_new = True
    except Exception:
        is_new = False
        existing = (sb.table("paystack_webhook_events").select("status,received_at")
                    .eq("event_key", key).limit(1).execute().data or [])
        if existing and existing[0].get("status") == "processed":
            return {"received": True, "duplicate": True}
        if not existing:
            return Response(status_code=500, content="Could not persist webhook event")
        # A second delivery can arrive while the first request is still running.
        # Do not run side effects concurrently; stale claims can be recovered
        # after ten minutes if the original worker crashed.
        prior = existing[0]
        if prior.get("status") == "processing":
            try:
                claimed_at = datetime.fromisoformat(str(prior.get("received_at")).replace("Z", "+00:00"))
                age_seconds = (datetime.now(timezone.utc) - claimed_at).total_seconds()
            except (TypeError, ValueError):
                age_seconds = 0
            if age_seconds < 600:
                return {"received": True, "duplicate": True, "processing": True}
        # Claim a retry with compare-and-set semantics. Without matching the
        # observed status and timestamp, two stale retries could both take over
        # the same event and apply its side effects concurrently.
        claim = (sb.table("paystack_webhook_events").update({
            "status": "processing", "payload": audit_payload,
            "received_at": datetime.now(timezone.utc).isoformat(), "error": None,
        }).eq("event_key", key).eq("status", prior.get("status"))
          .eq("received_at", prior.get("received_at")).select("event_key").execute().data or [])
        if not claim:
            return {"received": True, "duplicate": True, "processing": True}

    try:
        metadata = data.get("metadata") or {}
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except ValueError:
                metadata = {}
        if event == "charge.success":
            reference = data.get("reference")
            if not reference:
                raise ValueError("Successful charge has no reference")
            source = metadata.get("source")
            if source in {"gympulse_member", "gympulse_balance", "gympulse_pt"}:
                # apply() independently verifies the transaction with Paystack.
                import gympulse_memberpay as gmp
                ok, message, _ = gmp.apply(reference, sb)
                if not ok:
                    raise RuntimeError(message)
                _mark_attempt(reference, "succeeded", "Paystack confirmed payment")
            # Other Paystack products (e.g. GymPulse's own SaaS billing) are
            # intentionally left to their existing reconciliation worker.
        elif event in {"charge.failed", "invoice.payment_failed"}:
            reference = data.get("transaction", {}).get("reference") or data.get("reference")
            _mark_attempt(reference, "failed", data.get("gateway_response") or "Payment failed")
            if not metadata.get("member_id") and data.get("subscription_code"):
                pref = (sb.table("renewal_preferences").select("member_id,gym_id")
                        .eq("subscription_reference", data["subscription_code"]).limit(1).execute().data or [])
                if pref:
                    metadata.update(pref[0])
            _notify_failed(data, metadata)
        elif event == "subscription.create":
            member_id, gym_id = metadata.get("member_id"), metadata.get("gym_id")
            if member_id and gym_id and data.get("subscription_code"):
                sb.table("renewal_preferences").upsert({
                    "member_id": member_id, "gym_id": gym_id,
                    "subscription_reference": data["subscription_code"],
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }, on_conflict="member_id").execute()
        elif event == "subscription.disable":
            # Keep the payment history but switch off future recurring charges.
            member_id, gym_id = metadata.get("member_id"), metadata.get("gym_id")
            if not member_id and data.get("subscription_code"):
                pref = (sb.table("renewal_preferences").select("member_id,gym_id")
                        .eq("subscription_reference", data["subscription_code"]).limit(1).execute().data or [])
                if pref:
                    member_id, gym_id = pref[0]["member_id"], pref[0]["gym_id"]
            if member_id and gym_id:
                import gympulse_memberpay as gmp
                card = gmp._cards(sb, gym_id).get(str(member_id))
                if card:
                    gmp._set_card(sb, gym_id, member_id, {**card, "on": False})
                sb.table("renewal_preferences").upsert({
                    "member_id": member_id, "gym_id": gym_id, "automatic_enabled": False,
                    "subscription_reference": data.get("subscription_code"),
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }, on_conflict="member_id").execute()
        # invoice.create is recorded for audit. This implementation uses the
        # existing reusable-authorisation charge flow for scheduled renewals.
        sb.table("paystack_webhook_events").update({
            "status": "processed", "processed_at": datetime.now(timezone.utc).isoformat(),
            "error": None,
        }).eq("event_key", key).execute()
        return {"received": True, "event": event, "duplicate": not is_new}
    except Exception as exc:
        sb.table("paystack_webhook_events").update({
            "status": "failed", "error": str(exc)[:1000],
        }).eq("event_key", key).execute()
        return Response(status_code=500, content="Webhook processing failed; Paystack may retry")


def _resend_signature_valid(raw, headers, now=None):
    """Verify Resend Svix signatures and log only safe rejection reasons."""
    secret = RESEND_WEBHOOK_SECRET.strip()
    msg_id = headers.get("svix-id", "")
    timestamp = headers.get("svix-timestamp", "")
    signatures = headers.get("svix-signature", "")
    if not secret or not msg_id or not timestamp or not signatures:
        print("Resend signature rejected: missing secret or Svix headers",
              {"secret_configured": bool(secret), "svix_id": bool(msg_id),
               "timestamp": bool(timestamp), "signature": bool(signatures)})
        return False
    try:
        sent_at = int(timestamp)
        current = int(now if now is not None else datetime.now(timezone.utc).timestamp())
        age = current - sent_at
        if abs(age) > 300:
            print("Resend signature rejected: timestamp outside 5-minute tolerance",
                  {"age_seconds": age})
            return False
        encoded = secret[len("whsec_"):] if secret.startswith("whsec_") else secret
        key = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError) as exc:
        print("Resend signature rejected: malformed timestamp or signing secret",
              {"error_type": type(exc).__name__})
        return False
    signed = msg_id.encode() + b"." + timestamp.encode() + b"." + raw
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    for item in signatures.split():
        version, separator, value = item.partition(",")
        if version == "v1" and separator and hmac.compare_digest(expected, value):
            return True
    print("Resend signature rejected: HMAC mismatch",
          {"secret_prefix_ok": secret.startswith("whsec_"),
           "signature_versions": [x.partition(",")[0] for x in signatures.split()]})
    return False


@app.post("/resend/webhook")
async def resend_webhook(request: Request):
    raw = await request.body()
    headers = {name: request.headers.get(name, "") for name in ("svix-id", "svix-timestamp", "svix-signature")}
    if not _resend_signature_valid(raw, headers):
        return Response(status_code=401, content="Invalid Resend webhook signature")
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return Response(status_code=400, content="Invalid JSON")
    event = str(payload.get("type") or "")
    data = payload.get("data") or {}
    status_by_event = {
        "email.sent": "sent", "email.delivered": "delivered",
        "email.delivery_delayed": "delayed", "email.bounced": "bounced",
        "email.complained": "complained", "email.failed": "failed",
        "email.suppressed": "suppressed", "email.opened": "opened",
        "email.clicked": "clicked",
    }
    new_status = status_by_event.get(event)
    if not new_status:
        return {"received": True, "ignored": event}
    event_id = headers["svix-id"]
    email_id = str(data.get("email_id") or data.get("id") or "")
    if not email_id:
        return Response(status_code=400, content="Resend event has no email ID")
    try:
        sb.table("resend_webhook_events").insert({"event_id": event_id, "event": event, "email_id": email_id, "payload": payload, "status": "processing", "received_at": datetime.now(timezone.utc).isoformat()}).execute()
    except Exception:
        existing = (sb.table("resend_webhook_events").select("status,received_at").eq("event_id", event_id).limit(1).execute().data or [])
        if existing and existing[0].get("status") == "processed":
            return {"received": True, "duplicate": True}
        if not existing:
            return Response(status_code=500, content="Could not persist Resend event")
        prior = existing[0]
        if prior.get("status") == "processing":
            try:
                claimed_at = datetime.fromisoformat(str(prior.get("received_at")).replace("Z", "+00:00"))
                age_seconds = (datetime.now(timezone.utc) - claimed_at).total_seconds()
            except (TypeError, ValueError):
                age_seconds = 0
            if age_seconds < 600:
                return {"received": True, "duplicate": True, "processing": True}
        sb.table("resend_webhook_events").update({"status": "processing", "received_at": datetime.now(timezone.utc).isoformat(), "payload": payload, "error": None}).eq("event_id", event_id).execute()
    try:
        matched = (sb.table("messages").select("id,gym_id,member_id,status").eq("provider_id", email_id).eq("channel", "email").eq("direction", "out").limit(1).execute().data or [])
        if not matched:
            # Resend also reports delivery for platform emails that are not
            # represented in the gym-member messages table (for example,
            # public demo-booking confirmations and founder/admin emails).
            # Those are valid Resend events, not processing failures. Ack and
            # persist them so they cannot trigger endless retries and disable
            # the webhook. Tracked gym-member emails continue through the
            # normal status-update path below.
            sb.table("resend_webhook_events").update({
                "status": "processed",
                "processed_at": datetime.now(timezone.utc).isoformat(),
                "error": None,
            }).eq("event_id", event_id).execute()
            print("Resend event acknowledged for untracked platform email:",
                  {"event": event, "email_id": email_id}, flush=True)
            return {"received": True, "event": event, "updated": False,
                    "ignored": "untracked_platform_email"}
        message = matched[0]
        # Resend events can arrive out of order; never let an older event regress status.
        rank = {"sent": 1, "delayed": 2, "delivered": 3, "opened": 4, "clicked": 5,
                "bounced": 6, "complained": 6, "failed": 6, "suppressed": 6}
        current_status = str(message.get("status") or "").lower()
        if rank.get(new_status, 0) >= rank.get(current_status, 0):
            sb.table("messages").update({"status": new_status, "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", message["id"]).execute()
        if event == "email.complained" and message.get("member_id"):
            sb.table("members").update({"email_opt_out": True}).eq("id", message["member_id"]).execute()
        if event == "email.clicked":
            _prioritize_clicked_followup(message.get("gym_id"), message.get("member_id"))
        sb.table("resend_webhook_events").update({"status": "processed", "processed_at": datetime.now(timezone.utc).isoformat(), "error": None}).eq("event_id", event_id).execute()
        return {"received": True, "event": event, "updated": True}
    except Exception as exc:
        sb.table("resend_webhook_events").update({"status": "failed", "error": str(exc)[:1000]}).eq("event_id", event_id).execute()
        return Response(status_code=500, content="Resend event processing failed; Resend may retry")

@app.get("/whatsapp")
def whatsapp_verify(request: Request):
    q = request.query_params
    if q.get("hub.mode") == "subscribe" and q.get("hub.verify_token") == VERIFY_TOKEN:
        return Response(content=q.get("hub.challenge", ""), media_type="text/plain")
    return Response(status_code=403)


@app.post("/whatsapp")
async def whatsapp_incoming(request: Request):
    raw = await request.body()
    app_secret = os.environ.get("WHATSAPP_APP_SECRET", "")
    signature = request.headers.get("x-hub-signature-256", "")
    if not app_secret:
        return Response(status_code=503, content="WhatsApp signature verification is not configured")
    expected = "sha256=" + hmac.new(app_secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        return Response(status_code=401)
    data = json.loads(raw or b"{}")
    saved = 0
    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            for msg in change.get("value", {}).get("messages", []):
                kind = msg.get("type", "text")
                body = msg.get("text", {}).get("body") if kind == "text" else f"[{kind} message]"
                for member in members_matching(phone=msg.get("from")):
                    save(member, "whatsapp", body)
                    saved += 1
    return {"saved": saved}


@app.post("/email")
async def email_incoming(request: Request):
    if EMAIL_SECRET and request.headers.get("x-webhook-secret") != EMAIL_SECRET:
        return Response(status_code=403)
    ctype = request.headers.get("content-type", "")
    data = await request.json() if "json" in ctype else dict(await request.form())
    data = data.get("data", data) if isinstance(data.get("data"), dict) else data
    sender = str(data.get("from") or data.get("from_email") or data.get("sender") or "")
    match = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", sender)
    body = data.get("text") or data.get("plain") or data.get("body") or ""
    saved = 0
    if match:
        for member in members_matching(email=match.group(0)):
            save(member, "email", body, subject=data.get("subject"))
            saved += 1
    return {"saved": saved}
