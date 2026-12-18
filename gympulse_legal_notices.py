"""Legal notices: one button tells every gym owner that a legal document changed.

How it works:
* The app fingerprints the Terms of Service, Privacy Policy, Data Processing Agreement and
  Subscription Agreement in docs/legal/. When one differs from the last notice, Admin → Owner
  emails shows a "Send legal notice" panel listing what changed.
* The founder writes (or keeps) a plain summary and the date it takes effect, ticks that a lawyer
  has reviewed the change, and presses one button. Every active owner is emailed from the
  send-only legal@ address, 100 to a request, whatever the number of owners.
* Nothing is ever sent to owners without that button. The daily job (scripts/send_legal_notices.py)
  only notices a change and sends the founder one reminder to review it and press send.

State lives in platform_settings under "legal_notices". Each owner is recorded as they're
emailed, so if a send is interrupted, pressing the button again only emails the rest.
"""
from __future__ import annotations

import hashlib
import os
from datetime import date, datetime, timedelta, timezone

KEY = "legal_notices"
FALLBACK_ALERT = "emmanuel@usegympulseai.com"


def fingerprints():
    import gympulse_legal as gl
    return {kind: gl.fingerprint(gl.read(kind)) for kind in gl.DOCS}


def load(sc):
    try:
        rows = sc.table("platform_settings").select("value").eq("key", KEY).limit(1).execute().data or []
        return dict(rows[0]["value"] or {}) if rows else {}
    except Exception:
        return {}


def save(sc, state):
    sc.table("platform_settings").upsert({"key": KEY, "value": state,
                                         "updated_at": datetime.now(timezone.utc).isoformat()},
                                        on_conflict="key").execute()


def changed(old, new):
    return [k for k in new if old.get(k) != new[k]]


def status(sc):
    """What a notice would announce now: {"docs", "version", "entry", "pending", "state"}."""
    import gympulse_legal as gl
    state = load(sc)
    now = fingerprints()
    if not state.get("fingerprints"):        # first look: today's documents are the starting point
        state = {**state, "fingerprints": now, "version": gl.LEGAL_VERSION}
        try:
            save(sc, state)
        except Exception:
            pass
    pending = state.get("pending") or {}
    docs = changed(state["fingerprints"], now) or list(pending.get("docs") or [])
    return {"docs": docs, "version": gl.LEGAL_VERSION, "entry": gl.LEGAL_CHANGES.get(gl.LEGAL_VERSION) or {},
            "pending": pending, "state": state, "now": now}


def notice(summary, effective, docs, today=None):
    """(subject, heading, body) for the owners' email."""
    import gympulse_owner_mail as om
    today = today or date.today()
    if not isinstance(effective, date):
        try:
            effective = date.fromisoformat(str(effective))
        except Exception:
            effective = today + timedelta(days=30)
    return om.draft("Legal update", today=today, docs=docs, effective=effective, summary=str(summary or ""))


def send_notice(sc, gyms, banned, *, summary, effective, reviewed_by, progress=None, log=print):
    """Email every active owner who hasn't had this notice yet. Returns (sent, failed, left_out)."""
    import gympulse_admin as gadm
    import gympulse_campaigns as gcamp
    import gympulse_owner_mail as om
    st_ = status(sc)
    state, docs, version = st_["state"], st_["docs"], st_["version"]
    if not docs:
        raise ValueError("No legal document has changed since the last notice.")
    if not str(summary or "").strip():
        raise ValueError("Write a short summary of what's changing.")
    if not str(reviewed_by or "").strip():
        raise ValueError("Confirm that a lawyer has reviewed the changes.")
    to, why = om.recipients(gyms, "Legal update", banned)
    record = dict((state.get("sent") or {}).get(version) or {})
    done = set(record.get("to") or []) if not record.get("done") else set()
    todo = [e for e in to if e["email"].lower() not in done]
    subject, heading, body = notice(summary, effective, docs)
    run_id = hashlib.sha256(repr(sorted(st_["now"].items())).encode()).hexdigest()[:12]
    sent_all, failed = [], 0
    for i in range(0, len(todo), gcamp.BATCH_MAX):
        part = todo[i:i + gcamp.BATCH_MAX]
        s, f, errors = om.send(part, "Legal update", subject, heading, body, f"legal-{version}-{run_id}-{i}")
        sent_all += s
        failed += f
        done |= {e["email"].lower() for e in s}
        if errors:
            log(errors[0][:200])
        if progress:
            progress(min(i + len(part), len(todo)), len(todo))
    for e in sent_all:
        try:
            gadm.audit(sc, "owner_email", e, {"kind": "Legal update", "subject": om.fill(subject, e),
                                              "broadcast": f"legal-{version}", "reviewed_by": reviewed_by})
        except Exception:
            pass
    complete = not failed
    record = {"to": sorted(done), "done": complete, "docs": docs, "summary": summary,
              "effective": str(effective), "reviewed_by": reviewed_by, "subject": subject,
              "at": datetime.now(timezone.utc).isoformat()}
    new_state = {**state, "sent": {**(state.get("sent") or {}), version: record}, "version": version}
    if complete:
        new_state["fingerprints"] = st_["now"]
        new_state.pop("pending", None)
        new_state.pop("alerted", None)
    else:
        new_state["pending"] = {"docs": docs}
    save(sc, new_state)
    return len(sent_all), failed, why


def _alert(text, log):
    """One email to the founder (GYMPULSE_ADMINS, else the founder's address)."""
    import gympulse_campaigns as gcamp
    import gympulse_email as ge
    to = [e.strip() for e in os.environ.get("GYMPULSE_ADMINS", "").split(",") if e.strip()] or [FALLBACK_ALERT]
    html = ge.layout("Legal documents changed", "".join(f"<p>{ge.esc(p)}</p>" for p in text.split("\n\n")))
    try:
        gcamp.send_batch([{"from": ge.PLATFORM_FROM, "to": [t], "subject": "Legal documents changed: ready to send",
                           "html": html, "text": text} for t in to[:5]])
        log(f"Reminder sent to {', '.join(to[:5])}.")
    except Exception as error:
        log(f"Reminder could not be sent: {error}")


def run(sc, *, dry_run=False, log=print):
    """Daily check. Never emails owners: it reminds the founder once when a notice is waiting."""
    import gympulse_legal as gl
    if not load(sc).get("fingerprints"):
        if dry_run:
            log("First run: would record the current legal documents.")
            return "baseline"
        status(sc)
        log("First run: recorded the current legal documents. Nothing sent.")
        return "baseline"
    st_ = status(sc)
    if not st_["docs"]:
        log("No legal document has changed since the last notice.")
        return "unchanged"
    names = ", ".join(gl.TITLES[d] for d in st_["docs"])
    log(f"Changed since the last notice: {names}. Waiting for the founder to send it.")
    key = hashlib.sha256(repr(sorted(st_["now"].items())).encode()).hexdigest()[:16]
    if not dry_run and st_["state"].get("alerted") != key:
        _alert(f"These documents changed since owners were last told: {names}.\n\nOnce a lawyer has reviewed "
               f"the changes, open GymPulse AI, go to Admin, Owner emails, and press \"Send legal notice\". "
               f"Owners are not emailed until you do.", log)
        save(sc, {**st_["state"], "alerted": key})
    return "waiting"
