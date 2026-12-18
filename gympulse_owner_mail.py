"""Emails from GymPulse AI to gym owners: season's greetings, product news and legal updates.

Admin only. Greetings and news respect owners who asked not to get them; legal updates are
service notices and go to every active account. Nothing is sent without a preview, a test
option and a confirmation tick.
"""
from __future__ import annotations

import hashlib
import html as _html
import uuid
from datetime import datetime, timedelta

import streamlit as st

import gympulse_workspaces as gw

LEGAL_FROM = "GYMPULSE AI Legal <legal@usegympulseai.com>"
LEGAL_REPLY = "legal@usegympulseai.com"
NEWS_REPLY = "hello@usegympulseai.com"
UNSUB = "<mailto:hello@usegympulseai.com?subject=Unsubscribe%20from%20GymPulse%20news>"
KINDS = ["Season's greeting", "Product news", "Legal update"]
DOC_NAMES = {"terms": "Terms of Service", "privacy": "Privacy Policy", "dpa": "Data Processing Agreement",
             "subscription": "Subscription Agreement"}


def _first(name):
    return (gw._text(name).split(" ") or [""])[0]


def fill(text, entry):
    first = _first(entry.get("owner")) or "there"
    return str(text or "").replace("{first}", first).replace("{gym}", entry.get("name") or "your gym")


def draft(kind, today=None, docs=(), effective=None, summary=""):
    """(subject, heading, body) to start from. The founder edits before sending."""
    today = today or datetime.now(gw.APP_TZ).date()
    if kind == "Season's greeting":
        if today.month == 1 or (today.month == 12 and today.day >= 27):
            return ("Happy New Year, {first}", "Happy New Year from GymPulse AI",
                    "Hi {first},\n\nThank you for running {gym} with GymPulse AI. I hope the year ahead brings "
                    "you full classes, steady renewals and members who keep coming back.\n\nIf there's anything "
                    "GymPulse AI could do better for {gym} this year, reply to this email and tell me.\n\n"
                    "Happy New Year,\nEmmanuel Archibong\nFounder, GYMPULSE AI")
        return ("Merry Christmas, {first}", "Merry Christmas from GymPulse AI",
                "Hi {first},\n\nThank you for running {gym} with GymPulse AI this year. The check-ins your team "
                "recorded and the members you followed up with are the work that keeps a gym full.\n\nI hope you "
                "and your team get some rest over the holidays. If anything in GymPulse AI could work better for "
                "{gym} in the new year, reply to this email and tell me.\n\nMerry Christmas and a happy New Year,\n"
                "Emmanuel Archibong\nFounder, GYMPULSE AI")
    if kind == "Product news":
        return ("New in GymPulse AI: ", "What's new in GymPulse AI",
                "Hi {first},\n\nHere's what's new in GymPulse AI this month.\n\n\n\nAs always, every plan "
                "includes every feature. Reply to this email if you have questions.\n\nEmmanuel Archibong\n"
                "Founder, GYMPULSE AI")
    names = [DOC_NAMES[d] for d in docs if d in DOC_NAMES] or ["our legal terms"]
    listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    when = (effective or today + timedelta(days=30)).strftime("%-d %B %Y")
    return (f"We're updating our {listed}", f"Changes to our {listed}",
            f"Hi {{first}},\n\nWe're updating our {listed}. The changes take effect on {when}.\n\n"
            f"What's changing:\n{summary.strip() or '(write a short, plain summary of each change)'}\n\n"
            f"You'll see the updated documents the next time you sign in to GymPulse AI, and you can read them "
            f"in full there. If you keep using GymPulse AI after {when}, the updated terms will apply.\n\n"
            f"Questions about these changes? Reply to this email or write to {LEGAL_REPLY}.\n\n"
            f"GYMPULSE AI LTD")


def render_email(kind, heading, body):
    """(html, text) for one owner."""
    import gympulse_email as ge
    paras = "".join(f'<p style="margin:0 0 14px">{_html.escape(p.strip()).replace(chr(10), "<br>")}</p>'
                    for p in str(body or "").split("\n\n") if p.strip())
    if kind == "Legal update":
        foot = "You're receiving this because you have a GymPulse AI account. Legal notices go to every account."
    else:
        foot = ("You're receiving this because you have a GymPulse AI account. To stop news and greetings, "
                "reply with \"unsubscribe\". Account and legal notices will still reach you.")
    html = ge.layout(heading, paras, preheader=str(body or "").split("\n\n")[1][:120]
                     if "\n\n" in str(body or "") else "", footer_html=_html.escape(foot))
    return html, f"{body}\n\n{foot}"


def sender(kind):
    import gympulse_email as ge
    if kind == "Legal update":
        return LEGAL_FROM, LEGAL_REPLY
    if kind == "Season's greeting":
        return ge.FOUNDER_FROM, NEWS_REPLY
    return ge.PLATFORM_FROM, NEWS_REPLY


def payload(kind, entry, subject, heading, body):
    frm, reply = sender(kind)
    html, text = render_email(kind, fill(heading, entry), fill(body, entry))
    p = {"from": frm, "to": [entry["email"]], "reply_to": reply, "subject": fill(subject, entry),
         "html": html, "text": text}
    if kind != "Legal update":
        p["headers"] = {"List-Unsubscribe": UNSUB}
    return p


def opted_out(entry):
    return bool(dict((entry.get("profile") or {}).get("settings") or {}).get("news_opt_out"))


def recipients(gyms, kind, banned):
    """Owners this email goes to, and how many were left out and why."""
    import gympulse_campaigns as gcamp
    out, why = [], {}
    seen = set()
    for e in gyms:
        email = gw._text(e.get("email")).lower()
        reason = None
        if banned(e):
            reason = "Account suspended"
        elif not gcamp.deliverable(email):
            reason = "No usable email address"
        elif kind != "Legal update" and opted_out(e):
            reason = "Asked not to get news"
        elif email in seen:
            reason = "Same owner as another gym"
        if reason:
            why[reason] = why.get(reason, 0) + 1
            continue
        seen.add(email)
        out.append(e)
    return out, why


def send(entries, kind, subject, heading, body, broadcast):
    """Send in batches of up to 100. Returns (sent, failed, errors)."""
    import gympulse_campaigns as gcamp
    sent, failed, errors = [], 0, []
    for i in range(0, len(entries), gcamp.BATCH_MAX):
        part = entries[i:i + gcamp.BATCH_MAX]
        key = hashlib.sha256(f"owners|{broadcast}|{i}".encode()).hexdigest()
        try:
            gcamp.send_batch([payload(kind, e, subject, heading, body) for e in part], idempotency_key=key)
            sent += part
        except Exception as error:
            failed += len(part)
            errors.append(str(error))
    return sent, failed, errors


def history(sc):
    try:
        rows = (sc.table("admin_audit").select("*").eq("action", "owner_email")
                .order("at", desc=True).limit(1000).execute().data or [])
    except Exception:
        return []
    groups = {}
    for r in rows:
        d = r.get("detail") or {}
        g = groups.setdefault(d.get("broadcast") or r.get("at"), {"at": r.get("at"), "kind": d.get("kind"),
                                                                 "subject": d.get("subject"), "n": 0})
        g["n"] += 1
    return list(groups.values())


def render(sc, gyms, audit, banned):
    import streamlit.components.v1 as components
    import gympulse_campaigns as gcamp
    import gympulse_legal as gl

    gw.intro("Owner emails", ":material/mail:",
             "Write to every gym owner on GymPulse AI: a season's greeting, product news or a legal update. "
             "You see the email first, can send yourself a test, and tick to confirm before anything goes.")
    flash = st.session_state.pop("om_flash", None)
    if flash:
        st.success(flash)
    if not gyms:
        st.info("No gyms yet.")
        return
    kind = st.segmented_control("Kind", KINDS, key="om_kind", default=KINDS[0]) or KINDS[0]
    docs, effective, summary = (), None, ""
    if kind == "Legal update":
        st.caption(f"Documents in the app are at version {gl.LEGAL_VERSION}. Changes are announced automatically: "
                   "when the Terms, Privacy Policy, DPA or Subscription Agreement change, a daily check emails every "
                   "owner from legal@ using the summary in LEGAL_CHANGES. Use this form only for an extra notice.")
        c1, c2 = st.columns([2, 1])
        docs = c1.multiselect("What changed", list(DOC_NAMES), format_func=DOC_NAMES.get, default=["terms", "privacy"],
                              key="om_docs")
        effective = c2.date_input("Takes effect", datetime.now(gw.APP_TZ).date() + timedelta(days=30),
                                  key="om_eff")
        summary = st.text_area("What's changing, in plain words", key="om_sum", height=110,
                               placeholder="- We now store door access logs for 12 months, not 6.\n- ...")
    subject0, heading0, body0 = draft(kind, docs=docs, effective=effective, summary=summary)
    k = "om_" + hashlib.md5(f"{kind}|{docs}|{effective}|{summary}".encode()).hexdigest()[:8]
    left, right = st.columns([1, 1], gap="large")
    with left:
        subject = st.text_input("Subject", subject0, key=f"{k}_s")
        heading = st.text_input("Heading", heading0, key=f"{k}_h")
        body = st.text_area("Email", body0, key=f"{k}_b", height=360,
                            help="{first} becomes the owner's first name and {gym} their gym's name.")
        frm, reply = sender(kind)
        st.caption(f"From {frm}. Replies go to {reply}.")
        if kind == "Legal update":
            st.caption("Replies to legal@ need that mailbox set up in Zoho Mail, or an alias forwarding to you.")
    sample = gyms[0]
    with right:
        st.caption(f"Preview, as {sample.get('owner') or sample['name']} will see it")
        components.html(render_email(kind, fill(heading, sample), fill(body, sample))[0], height=640, scrolling=True)

    st.markdown("#### Who gets it")
    who = st.radio("Owners", ["All gym owners", "Choose gyms"], horizontal=True, key="om_who")
    pool = gyms
    if who == "Choose gyms":
        names = {e["gym"]["id"]: e["name"] for e in gyms}
        pick = st.multiselect("Gyms", list(names), format_func=names.get, key="om_pick")
        pool = [e for e in gyms if e["gym"]["id"] in pick]
    to, why = recipients(pool, kind, banned)
    st.markdown(f"**{len(to)}** owner{'s' if len(to) != 1 else ''} will get it"
                + ("".join(f"<br><span style='color:#9AA6B8'>{n} left out: {r.lower()}</span>" for r, n in why.items())),
                unsafe_allow_html=True)
    if kind != "Legal update":
        with st.expander("Owners who asked not to get news"):
            names = {e["gym"]["id"]: f"{e['name']} ({e.get('email') or 'no email'})" for e in gyms}
            current = [e["gym"]["id"] for e in gyms if opted_out(e)]
            chosen = st.multiselect("Don't send news or greetings to", list(names), default=current,
                                    format_func=names.get, key="om_optout")
            if st.button("Save", key="om_optout_save") and set(chosen) != set(current):
                for e in gyms:
                    want = e["gym"]["id"] in chosen
                    if want != opted_out(e) and (e.get("profile") or {}).get("id"):
                        s = dict((e.get("profile") or {}).get("settings") or {})
                        s["news_opt_out"] = want
                        sc.table("profiles").update({"settings": s}).eq("id", e["profile"]["id"]).execute()
                st.session_state.pop("_adm_gyms", None)
                st.session_state["om_flash"] = "Saved."
                st.rerun()

    if not gcamp.ready():
        st.info("Email sending isn't switched on (RESEND_API_KEY on Render).")
        return
    me = gw._text((st.session_state.get("auth_user") or {}).get("email"))
    t1, t2 = st.columns([1, 2])
    if me and t1.button("Email me a test", key="om_test", use_container_width=True):
        test = dict(sample, email=me)
        try:
            gcamp.send_batch([dict(payload(kind, test, "Test: " + subject, heading, body))])
            t2.caption(f"Test sent to {me}.")
        except Exception as error:
            t2.caption(f"The test couldn't be sent: {error}")
    ready = bool(to) and subject.strip() and body.strip() and not (kind == "Legal update" and not summary.strip())
    if kind == "Legal update" and not summary.strip():
        st.caption("Add a plain summary of what's changing before sending.")
    broadcast = st.session_state.setdefault("om_broadcast", uuid.uuid4().hex)
    sure = st.checkbox(f"Yes, email {len(to)} gym owner{'s' if len(to) != 1 else ''} now", key="om_sure",
                       disabled=not ready)
    if st.button("Send to owners", type="primary", key="om_go", disabled=not (ready and sure),
                 use_container_width=True):
        sent, failed, errors = send(to, kind, subject, heading, body, broadcast)
        for e in sent:
            audit(sc, "owner_email", e, {"kind": kind, "subject": fill(subject, e), "broadcast": broadcast})
        st.session_state.pop("om_broadcast", None)
        st.session_state.pop("om_sure", None)
        st.session_state["om_flash"] = (f"Sent to {len(sent)} owner{'s' if len(sent) != 1 else ''}."
                                        + (f" {failed} failed: {errors[0][:160]}" if failed else ""))
        st.rerun()

    past = history(sc)
    if past:
        st.markdown("#### Sent")
        gw.table([{"Subject": p["subject"], "Kind": p["kind"], "Owners": p["n"],
                   "When": gw._text(p["at"])[:16].replace("T", " ")} for p in past[:20]], wide=("Subject",))
