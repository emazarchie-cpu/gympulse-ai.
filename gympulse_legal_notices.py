"""Automatic legal notices: when a legal document changes, every gym owner is told by email.

A daily job (scripts/send_legal_notices.py) fingerprints the Terms of Service, Privacy Policy,
Data Processing Agreement and Subscription Agreement in docs/legal/. When one changes:

* If gympulse_legal.LEGAL_CHANGES has an entry for the current LEGAL_VERSION (the plain summary
  of what changed and when it takes effect), every active owner gets the notice from
  legal@usegympulseai.com. Owners who opted out of news still get it: it's a service notice.
* If there's no entry yet, owners are not emailed. The founder gets one alert instead, so a
  half-finished change is never announced.

The very first run only records the current documents (nothing is sent). State lives in
platform_settings under "legal_notices". Each owner is recorded as they're emailed, so a
failed or interrupted run picks up where it stopped and never emails anyone twice.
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


def notice(entry, docs, today=None):
    """(subject, heading, body) for the owners' email."""
    import gympulse_owner_mail as om
    today = today or date.today()
    try:
        effective = date.fromisoformat(str(entry.get("effective")))
    except Exception:
        effective = today + timedelta(days=30)
    return om.draft("Legal update", today=today, docs=entry.get("docs") or docs, effective=effective,
                    summary=str(entry.get("summary") or ""))


def _alert(text, log):
    """One email to the founder (GYMPULSE_ADMINS, else the founder's address)."""
    import gympulse_campaigns as gcamp
    import gympulse_email as ge
    to = [e.strip() for e in os.environ.get("GYMPULSE_ADMINS", "").split(",") if e.strip()] or [FALLBACK_ALERT]
    html = ge.layout("Legal documents changed", "".join(f"<p>{ge.esc(p)}</p>" for p in text.split("\n\n")))
    try:
        gcamp.send_batch([{"from": ge.PLATFORM_FROM, "to": [t], "subject": "Legal documents changed: owners not told yet",
                           "html": html, "text": text} for t in to[:5]])
        log(f"Alert sent to {', '.join(to[:5])}.")
    except Exception as error:
        log(f"Alert could not be sent: {error}")


def run(sc, *, dry_run=False, log=print, gyms=None):
    """Check the documents and send what's due. Returns a short status word."""
    import gympulse_admin as gadm
    import gympulse_legal as gl
    import gympulse_owner_mail as om

    state = load(sc)
    now = fingerprints()
    if not state.get("fingerprints"):
        log("First run: recorded the current legal documents. Nothing sent.")
        if not dry_run:
            save(sc, {**state, "fingerprints": now, "version": gl.LEGAL_VERSION})
        return "baseline"
    docs = changed(state["fingerprints"], now)
    pending = state.get("pending") or {}
    if not docs and not pending:
        log("No legal document has changed.")
        return "unchanged"

    version = gl.LEGAL_VERSION
    entry = gl.LEGAL_CHANGES.get(version)
    sent_before = (state.get("sent") or {}).get(version) or {}
    if not entry or (sent_before.get("done") and docs):
        # Documents changed but no new summary (or this version was already announced).
        key = hashlib.sha256(repr(sorted(now.items())).encode()).hexdigest()[:16]
        names = ", ".join(gl.TITLES[d] for d in docs)
        log(f"Changed without a notice entry for version {version}: {names}. Owners not emailed.")
        if not dry_run and state.get("alerted") != key:
            _alert(f"These documents changed: {names}.\n\nOwners have not been emailed, because there is no "
                   f"summary for version {version} yet, or that version was already announced.\n\nTo announce the "
                   f"change, raise LEGAL_VERSION in gympulse_legal.py and add an entry to LEGAL_CHANGES with the "
                   f"date it takes effect and a plain summary. The next daily run emails every owner.", log)
            save(sc, {**state, "alerted": key})
        return "needs_summary"

    gyms = gyms if gyms is not None else gadm.all_gyms(sc, fresh=True)
    to, why = om.recipients(gyms, "Legal update", gadm._is_banned)
    done = set(sent_before.get("to") or [])
    todo = [e for e in to if e["email"].lower() not in done]
    use_docs = docs or pending.get("docs") or list(gl.DOCS)
    subject, heading, body = notice(entry, use_docs)
    log(f"Version {version}: {len(todo)} owner(s) to email ({len(done)} already done). Left out: {why or 'none'}.")
    if dry_run:
        log(f"Subject: {subject}")
        return "dry_run"
    sent, failed, errors = om.send(todo, "Legal update", subject, heading, body, f"legal-{version}")
    done |= {e["email"].lower() for e in sent}
    for e in sent:
        try:
            gadm.audit(sc, "owner_email", e, {"kind": "Legal update", "subject": om.fill(subject, e),
                                              "broadcast": f"legal-{version}", "automatic": True})
        except Exception:
            pass
    complete = not failed
    record = {"to": sorted(done), "done": complete, "docs": use_docs,
              "at": datetime.now(timezone.utc).isoformat(), "subject": subject}
    new_state = {**state, "sent": {**(state.get("sent") or {}), version: record}, "version": version}
    if complete:
        new_state["fingerprints"] = now
        new_state.pop("pending", None)
    else:
        new_state["pending"] = {"docs": use_docs}
        log(f"{failed} could not be emailed; they'll be tried again tomorrow. {errors[0][:200] if errors else ''}")
    save(sc, new_state)
    log(f"Legal notice sent to {len(sent)} owner(s).")
    return "sent" if complete else "partial"
