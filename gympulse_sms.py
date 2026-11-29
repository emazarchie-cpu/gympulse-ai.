"""GymPulse AI · SMS when WhatsApp can't reach someone (Termii, a Nigerian SMS provider).

Off until the founder adds TERMII_API_KEY (and optionally TERMII_SENDER_ID, a sender name Termii has approved)
on Render and in GitHub secrets. Then an automatic message that can't go on WhatsApp (WhatsApp not set up yet,
or the send fails) goes by SMS instead, shortened to fit two text messages, and is logged in the Inbox.
"""
import os
import re

API = "https://api.ng.termii.com/api/sms/send"
MAX_CHARS = 300


def _secret(name):
    v = os.environ.get(name, "")
    if not v:
        try:
            import streamlit as st
            v = str(st.secrets.get(name, "") or "")
        except Exception:
            v = ""
    return v.strip()


def ready():
    return bool(_secret("TERMII_API_KEY"))


def digits(phone):
    d = re.sub(r"\D", "", str(phone or ""))
    if d.startswith("0") and len(d) == 11:
        d = "234" + d[1:]
    return d if len(d) >= 12 else ""


def shorten(text):
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t if len(t) <= MAX_CHARS else t[:MAX_CHARS - 1].rsplit(" ", 1)[0] + "…"


def send(phone, text):
    """Send one SMS. Returns (ok, message id or reason)."""
    if not ready():
        return False, "SMS isn't set up (TERMII_API_KEY)"
    to = digits(phone)
    if not to:
        return False, "no phone number"
    import requests
    body = {"to": to, "from": _secret("TERMII_SENDER_ID") or "N-Alert", "sms": shorten(text), "type": "plain",
            "channel": "generic" if _secret("TERMII_SENDER_ID") else "dnd", "api_key": _secret("TERMII_API_KEY")}
    try:
        r = requests.post(API, json=body, timeout=15)
        j = r.json() if r.content else {}
    except Exception as error:
        return False, str(error)[:120]
    if r.status_code < 300 and (j.get("message_id") or j.get("code") == "ok"):
        return True, str(j.get("message_id") or "")
    return False, str(j.get("message") or r.status_code)[:120]


def send_member(supabase, gym_id, m, text, meta=None):
    """SMS a member and log it in the Inbox. Returns (ok, info)."""
    ok, info = send(m.get("phone"), text)
    if ok:
        try:
            supabase.table("messages").insert({
                "gym_id": gym_id, "member_id": m["id"], "channel": "sms", "direction": "out",
                "body": shorten(text), "status": "sent", "provider_id": info or None, "is_read": True,
                "meta": meta or {}}).execute()
        except Exception:
            pass
    return ok, info
