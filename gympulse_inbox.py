"""GymPulse AI · The Inbox (Follow-ups → Inbox): every conversation with a member in one place.

Two panes, like a modern mail app: conversations on the left (newest first, unread in bold with a dot),
the whole thread on the right (email, WhatsApp and member-app messages together, oldest at the top), and a
reply box under it. On a phone it shows one pane at a time, with a Back button.

Replies go out the way the member wrote in, or another channel they have:
  Email       the gym's branded letter (gympulse_campaigns.email_member); replies come back here
  WhatsApp    sent directly inside WhatsApp's 24-hour window, otherwise opened in WhatsApp on the phone
  Member app  shows in the member's own app (messages, channel "portal")

Accessibility: each row is a real button with a spoken label (works with a keyboard and screen readers),
unread is shown by weight, a dot and the word "Unread" for screen readers (not colour alone), tap targets are
at least 44px and text meets 4.5:1 contrast.
"""
from datetime import timedelta
from urllib.parse import quote

import pandas as pd
import streamlit as st

import gympulse_workspaces as gw

CHANNEL = {"email": "Email", "whatsapp": "WhatsApp", "portal": "Member app", "sms": "SMS"}
FILTERS = ["All", "Unread", "Email", "WhatsApp", "App"]

CSS = """<style>
html body .stApp { --ibx-line: rgba(255,255,255,0.08); --ibx-s1: rgba(255,255,255,0.03);
  --ibx-s2: rgba(255,255,255,0.06); --ibx-muted: #9AA4B2; --ibx-text: #EEF2F7; --ibx-lime: var(--gp-lime, #B7F34A); }

/* ---- conversation list ---- */
html body .stApp [class*="st-key-ibx_row_"] { position: relative; border-bottom: 1px solid var(--ibx-line);
  border-left: 2px solid transparent; }
html body .stApp [class*="st-key-ibx_row_"]:hover { background: var(--ibx-s1); }
html body .stApp [class*="st-key-ibx_row_on_"] { background: var(--ibx-s2); border-left-color: var(--ibx-lime); }
html body .stApp [class*="st-key-ibx_row_"] [data-testid="stElementContainer"]:has(.stButton) {
  position: absolute; inset: 0; margin: 0 !important; z-index: 2; }
html body .stApp [class*="st-key-ibx_row_"] .stButton, html body .stApp [class*="st-key-ibx_row_"] .stButton button {
  width: 100% !important; height: 100% !important; }
html body .stApp [class*="st-key-ibx_row_"] .stButton button { opacity: 0 !important; min-height: 44px !important;
  cursor: pointer; }
html body .stApp [class*="st-key-ibx_row_"]:has(button:focus-visible) { outline: 2px solid var(--ibx-lime);
  outline-offset: -2px; }
html body .stApp .st-key-ibx_flt button { max-width: none !important; min-width: 0 !important; padding: 4px 12px !important; }
html body .stApp .st-key-ibx_flt button p { overflow: visible !important; text-overflow: clip !important; white-space: nowrap !important; }
html body .stApp .st-key-ibx_flt [data-testid="stButtonGroup"] > div { flex-wrap: wrap !important; gap: 6px !important; }
.ibx-rule { border-bottom: 1px solid var(--ibx-line); margin: 2px 0 0; }
.ibx-row { display: flex; gap: 12px; align-items: flex-start; padding: 12px 12px 14px 10px; }
.ibx-row .avatar { margin-top: 2px; }
.ibx-main { min-width: 0; flex: 1; }
.ibx-top { display: flex; gap: 8px; align-items: baseline; }
.ibx-name { flex: 1; min-width: 0; color: var(--ibx-text); font-size: 15px; font-weight: 500;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ibx-time { color: var(--ibx-muted); font-size: 12px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.ibx-snip { color: var(--ibx-muted); font-size: 14px; line-height: 1.45; margin-top: 2px;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.ibx-meta { color: var(--ibx-muted); font-size: 12px; margin-top: 4px; }
.ibx-unread .ibx-name { font-weight: 700; }
.ibx-unread .ibx-snip { color: #D5DCE6; }
.ibx-unread .ibx-time { color: var(--ibx-text); font-weight: 600; }
.ibx-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--ibx-lime); display: inline-block;
  margin-left: 6px; flex: none; align-self: center; }
.ibx-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.ibx-count { color: var(--ibx-muted); font-size: 13px; margin: 4px 0 8px; }

/* ---- thread ---- */
.ibx-head { display: flex; gap: 12px; align-items: center; padding: 4px 0 6px; }
.ibx-head b { color: var(--ibx-text); font-size: 18px; font-weight: 600; display: block; }
.ibx-head span { color: var(--ibx-muted); font-size: 13px; }
.ibx-thread { display: flex; flex-direction: column; gap: 10px; padding: 16px 0 8px; }
.ibx-day { align-self: center; color: var(--ibx-muted); font-size: 12px; padding: 6px 0 2px; }
.ibx-b { max-width: 78%; padding: 10px 14px; border-radius: 14px; font-size: 15px; line-height: 1.55;
  color: var(--ibx-text); overflow-wrap: anywhere; }
.ibx-b.in { align-self: flex-start; background: #1A2232; border-bottom-left-radius: 4px; }
.ibx-b.out { align-self: flex-end; background: #232D3F; border: 1px solid rgba(183,243,74,0.28);
  border-bottom-right-radius: 4px; }
.ibx-b .subj { display: block; font-weight: 600; margin-bottom: 4px; white-space: normal; }
.ibx-b small { display: block; color: var(--ibx-muted); font-size: 12px; margin-top: 6px; white-space: normal; }
.ibx-b.out small { text-align: right; }
.ibx-empty { color: var(--ibx-muted); font-size: 15px; padding: 48px 8px; text-align: center; }
.ibx-empty b { color: var(--ibx-text); display: block; font-size: 17px; margin-bottom: 6px; }
html body .stApp .st-key-ibx_compose { border-top: 1px solid var(--ibx-line); padding-top: 12px; }
html body .stApp .st-key-ibx_back { display: none; }

/* ---- phones: one pane at a time ---- */
@media (max-width: 760px) {
  /* Hide the unused COLUMN, not just its inner container. Otherwise Streamlit
     leaves the desktop column width reserved and the visible inbox sits in a
     narrow strip on the phone. */
  html body .stApp [data-testid="stHorizontalBlock"]:has(.st-key-ibx_list_open),
  html body .stApp [data-testid="stHorizontalBlock"]:has(.st-key-ibx_list) {
    flex-wrap: wrap !important;
    gap: 0 !important;
  }
  html body .stApp [data-testid="column"]:has(.st-key-ibx_list_open),
  html body .stApp [data-testid="column"]:has(.st-key-ibx_thread_auto) {
    display: none !important;
  }
  html body .stApp [data-testid="column"]:has(.st-key-ibx_list),
  html body .stApp [data-testid="column"]:has(.st-key-ibx_thread_open) {
    flex: 1 1 100% !important;
    width: 100% !important;
    min-width: 100% !important;
  }
  html body .stApp .st-key-ibx_back { display: block; }
  html body .stApp .ibx-b { max-width: 92%; }
  html body .stApp [data-testid="stHorizontalBlock"]:has(.ibx-head) {
    flex-wrap: wrap !important;
    gap: 8px !important;
  }
  html body .stApp [data-testid="stHorizontalBlock"]:has(.ibx-head) > [data-testid="column"] {
    flex: 1 1 100% !important;
    width: 100% !important;
    min-width: 100% !important;
  }
}
</style>"""


# ------------------------------------------------------------------ helpers
def _when(stamp):
    """Short time for the list: '2:14 pm' today, 'Tue' this week, '28 Nov' otherwise."""
    t = pd.to_datetime(stamp, errors="coerce", utc=True)
    if pd.isna(t):
        return ""
    local = t.tz_convert(gw.APP_TZ)
    today = gw.today_local()
    if local.date() == today:
        return f"{local:%I:%M %p}".lstrip("0").lower()
    if (today - local.date()).days < 7:
        return f"{local:%a}"
    return f"{local:%-d %b}"


def _clock(stamp):
    t = pd.to_datetime(stamp, errors="coerce", utc=True)
    return "" if pd.isna(t) else f"{t.tz_convert(gw.APP_TZ):%I:%M %p}".lstrip("0").lower()


def _rid(key):
    import hashlib
    return hashlib.md5(str(key).encode()).hexdigest()[:10]


def _key(r):
    """One conversation per member; replies from someone who isn't a member are grouped by their address."""
    if r.get("member_id"):
        return str(r["member_id"])
    meta = r.get("meta") or {}
    addr = gw._text(meta.get("from") or meta.get("to") or r.get("wa_to"), "")
    return f"addr:{addr.lower()}" if addr else f"msg:{r['id']}"


def load_messages(supabase, gym_id, limit=600):
    try:
        return (supabase.table("messages")
                .select("id, member_id, channel, direction, subject, body, status, is_read, created_at, wa_to, meta")
                .eq("gym_id", gym_id).order("created_at", desc=True).limit(limit).execute().data or [])
    except Exception:
        return None


def conversations(rows, names):
    """[{key, name, member_id, address, last, unread, channels, msgs}] newest first."""
    convs = {}
    for r in rows:                                      # rows arrive newest first
        k = _key(r)
        c = convs.get(k)
        if c is None:
            meta = r.get("meta") or {}
            c = convs[k] = {"key": k, "member_id": r.get("member_id"), "last": r, "unread": 0, "channels": [],
                            "msgs": [], "address": gw._text(meta.get("from") or meta.get("to") or r.get("wa_to"), "")}
            c["name"] = names.get(r.get("member_id")) or c["address"] or "Unknown sender"
        c["msgs"].append(r)
        if r.get("direction") == "in" and not r.get("is_read"):
            c["unread"] += 1
        if r.get("channel") not in c["channels"]:
            c["channels"].append(r.get("channel"))
    return list(convs.values())


def _matches(c, flt, q):
    if flt == "Unread" and not c["unread"]:
        return False
    if flt in ("Email", "WhatsApp", "App"):
        want = {"Email": "email", "WhatsApp": "whatsapp", "App": "portal"}[flt]
        if want not in c["channels"]:
            return False
    if q:
        q = q.lower()
        hay = " ".join([c["name"], c["address"]] + [gw._text(m.get("body"), "") + " " + gw._text(m.get("subject"), "")
                                                    for m in c["msgs"][:20]]).lower()
        return q in hay
    return True


def _mark_read(supabase, c):
    ids = [m["id"] for m in c["msgs"] if m.get("direction") == "in" and not m.get("is_read")]
    for i in ids:
        try:
            supabase.table("messages").update({"is_read": True}).eq("id", i).execute()
        except Exception:
            pass
    return bool(ids)


# ------------------------------------------------------------------ the screen
def render_inbox(supabase, gym_id, members, owner="", gym=""):
    gw._md(CSS)
    rows = load_messages(supabase, gym_id)
    if rows is None:
        st.warning("Run follow_up_upgrade.sql in Supabase to turn on the inbox.")
        return
    names = dict(zip(members["id"], members["full_name"])) if len(members) else {}
    photos = dict(zip(members["id"], members["photo"])) if len(members) and "photo" in members.columns else {}
    convs = conversations(rows, names)
    flash = st.session_state.pop("ibx_flash", None)
    if flash:
        (st.success if flash[0] == "ok" else st.error)(flash[1])
    if not convs:
        gw._md('<div class="ibx-empty"><b>No messages yet</b>When a member replies by email or WhatsApp, or writes '
               'from the member app, the conversation shows here.</div>')
        return

    sel = st.session_state.get("ibx_sel")
    explicit = bool(sel) and st.session_state.get("ibx_explicit", False)
    by_key = {c["key"]: c for c in convs}
    if sel not in by_key:
        sel, explicit = convs[0]["key"], False

    left, right = st.columns([1, 1.7], gap="large")
    with left.container(key="ibx_list_open" if explicit else "ibx_list"):
        q = st.text_input("Search messages", key="ibx_q", placeholder="Search names and messages",
                          label_visibility="collapsed")
        flt = st.pills("Show", FILTERS, default="All", key="ibx_flt", label_visibility="collapsed") or "All"
        shown = [c for c in convs if _matches(c, flt, q.strip())]
        unread_total = sum(1 for c in convs if c["unread"])
        gw._md(f'<div class="ibx-count">{len(shown)} conversation{"s" if len(shown) != 1 else ""}'
               + (f", {unread_total} unread" if unread_total else "") + "</div>")
        if not shown:
            st.caption("Nothing matches. Try another word or filter.")
        for c in shown[:80]:
            last = c["last"]
            on = c["key"] == sel
            unread = c["unread"] > 0
            who = "You: " if last.get("direction") == "out" else ""
            snip = gw._text(last.get("subject") if last.get("channel") == "email" and last.get("direction") == "in"
                            and not gw._text(last.get("body"), "") else last.get("body"), "")
            chans = ", ".join(CHANNEL.get(ch, "Email") for ch in c["channels"])
            with st.container(key=f"ibx_row_{'on_' if on else ''}{_rid(c['key'])}"):
                gw._md(
                    f'<div class="ibx-row{" ibx-unread" if unread else ""}">'
                    + gw.avatar_html(c["name"], photos.get(c["member_id"]), 40)
                    + '<div class="ibx-main"><div class="ibx-top">'
                    f'<span class="ibx-name">{gw._esc(c["name"])}</span>'
                    f'<span class="ibx-time">{_when(last.get("created_at"))}</span>'
                    + ('<span class="ibx-dot" aria-hidden="true"></span><span class="ibx-sr">Unread</span>' if unread else "")
                    + f'</div><div class="ibx-snip">{gw._esc(who + snip[:180])}</div>'
                    f'<div class="ibx-meta">{gw._esc(chans)}'
                    + (f", {c['unread']} new" if c["unread"] > 1 else "") + "</div></div></div>")
                label = (f"Open conversation with {c['name']}" + (f", {c['unread']} unread" if unread else ""))
                if st.button(label, key=f"ibx_open_{_rid(c['key'])}"):
                    st.session_state["ibx_sel"] = c["key"]
                    st.session_state["ibx_explicit"] = True
                    _mark_read(supabase, c)
                    gw.bump_data_version()
                    st.rerun()

    c = by_key[sel]
    with right.container(key="ibx_thread_open" if explicit else "ibx_thread_auto"):
        if st.button("Back to inbox", key="ibx_back", icon=":material/arrow_back:", type="tertiary"):
            st.session_state["ibx_explicit"] = False
            st.rerun()
        _thread(supabase, gym_id, c, members, photos, owner, gym, explicit)


def _bubble(r, last_day):
    """One message, with a day line before it when the day changes."""
    pre = ""
    t = pd.to_datetime(r.get("created_at"), errors="coerce", utc=True)
    if not pd.isna(t):
        day = t.tz_convert(gw.APP_TZ).date()
        if day != last_day:
            label = ("Today" if day == gw.today_local()
                     else "Yesterday" if day == gw.today_local() - timedelta(days=1) else f"{day:%A %-d %B}")
            pre = f'<div class="ibx-day">{label}</div>'
    side = "out" if r.get("direction") == "out" else "in"
    subj = gw._text(r.get("subject"), "")
    status = gw._text(r.get("status"), "")
    note = CHANNEL.get(r.get("channel"), "Email") + ", " + _clock(r.get("created_at"))
    meta = r.get("meta") if isinstance(r.get("meta"), dict) else {}
    if side == "out" and meta.get("assistant"):
        note += ", by the assistant"
    if side == "in" and meta.get("answered_by_assistant"):
        note += ", answered by the assistant"
    if side == "in" and meta.get("handoff"):
        note += ", for staff" + (f": {meta.get('reason')}" if meta.get("reason") else "")
    if side == "out" and r.get("channel") == "email":
        email_status_labels = {
            "sent": "Sent", "delivered": "Delivered", "delayed": "Delivery delayed",
            "opened": "Opened", "clicked": "Clicked", "bounced": "Bounced",
            "complained": "Marked as spam", "failed": "Failed",
            "suppressed": "Suppressed", "manual": "Sent manually",
        }
        label = email_status_labels.get(status.lower())
        if label:
            note += ", " + label
    elif side == "out" and status in ("failed", "manual"):
        note += ", not delivered" if status == "failed" else ", sent from your phone"
    return (pre + f'<div class="ibx-b {side}">'
            + (f'<span class="subj">{gw._esc(subj)}</span>' if subj and r.get("channel") == "email" else "")
            + gw._esc(gw._text(r.get("body"), "")).replace("\n", "<br>")
            + f'<small>{gw._esc(note)}</small></div>')


def _thread(supabase, gym_id, c, members, photos, owner, gym, explicit):
    m = None
    if c["member_id"] is not None and len(members):
        hit = members[members["id"] == c["member_id"]]
        m = hit.iloc[0].to_dict() if len(hit) else None
    sub = []
    if m:
        for v in (gw._text(m.get("phone"), ""), gw._text(m.get("email"), "")):
            if v:
                sub.append(v)
    elif c["address"]:
        sub.append(f"{c['address']}, not a member")
    h1, h2 = st.columns([4, 1.6], vertical_alignment="center")
    gw._md(f'<div class="ibx-head">{gw.avatar_html(c["name"], photos.get(c["member_id"]), 44)}'
           f'<div><b>{gw._esc(c["name"])}</b><span>{gw._esc(", ".join(sub))}</span></div></div>', h1)
    with h2:
        if m and st.button("Open profile", key="ibx_profile", use_container_width=True):
            gw.open_profile(m["id"], back_page="Follow-ups")
            st.rerun()
        if not c["unread"] and any(x.get("direction") == "in" for x in c["msgs"]) and \
                st.button("Mark unread", key="ibx_unread", type="tertiary", use_container_width=True):
            last_in = next(x for x in c["msgs"] if x.get("direction") == "in")
            supabase.table("messages").update({"is_read": False}).eq("id", last_in["id"]).execute()
            st.session_state["ibx_explicit"] = False
            st.rerun()

    gw._md('<div class="ibx-rule"></div>')
    # the thread, oldest first, with a line for each day
    out, last_day = [], None
    for r in reversed(c["msgs"][:60]):
        out.append(_bubble(r, last_day))
        t = pd.to_datetime(r.get("created_at"), errors="coerce", utc=True)
        if not pd.isna(t):
            last_day = t.tz_convert(gw.APP_TZ).date()
    gw._md('<div class="ibx-thread" role="log" aria-label="Conversation">' + "".join(out) + "</div>")
    _compose(supabase, gym_id, c, m)


def _compose(supabase, gym_id, c, m):
    import gympulse_campaigns as gcamp
    import gympulse_followups as fu
    email = gw._text(m.get("email") if m else c["address"] if "@" in c["address"] else "", "")
    phone = gw.whatsapp_digits(m.get("phone")) if m else gw.whatsapp_digits(c["last"].get("wa_to"))
    options = []
    if "@" in email:
        options.append("Email")
    if phone and len(phone) >= 10:
        options.append("WhatsApp")
    if m:
        options.append("Member app")
    if not options:
        st.caption("There's no email or phone number to reply to.")
        return
    first_in = next((x for x in c["msgs"] if x.get("direction") == "in"), c["last"])
    natural = CHANNEL.get(first_in.get("channel"), "Email")
    n = st.session_state.get("ibx_n", 0)                      # a fresh box after each send
    with st.container(key="ibx_compose"):
        how = st.segmented_control("Reply by", options, default=natural if natural in options else options[0],
                                   key=f"ibx_how_{c['key']}") or options[0]
        subj = ""
        if how == "Email":
            last_subj = next((gw._text(x.get("subject"), "") for x in c["msgs"] if gw._text(x.get("subject"), "")), "")
            subj = last_subj if last_subj.lower().startswith("re:") else (f"Re: {last_subj}" if last_subj else "")
            subj = st.text_input("Subject", value=subj or "A message from the gym", key=f"ibx_subj_{n}")
        text = st.text_area(f"Reply to {c['name']}", key=f"ibx_text_{n}", height=110, max_chars=4000,
                            placeholder=f"Write to {c['name'].split(' ')[0]}…", label_visibility="collapsed")
        window = how == "WhatsApp" and m is not None and fu.whatsapp_ready() and fu._in_whatsapp_window(supabase, m["id"])
        a, b = st.columns([1, 2], vertical_alignment="center")
        if how == "WhatsApp" and not window:
            if text.strip():
                a.link_button("Open in WhatsApp", f"https://wa.me/{phone}?text={quote(text.strip())}",
                              type="primary", use_container_width=True)
            else:
                a.button("Open in WhatsApp", key="ibx_wa_off", disabled=True, use_container_width=True)
            b.caption("WhatsApp only lets businesses send a free message within 24 hours of the member's last "
                      "message, so this opens WhatsApp on your phone with your words ready.")
            if text.strip() and st.button("I've sent it: save to this conversation", key="ibx_wa_log", type="tertiary"):
                fu.log_message(supabase, gym_id, m["id"] if m else None, "whatsapp", "out", text.strip(), status="manual")
                _done(f"Saved to {c['name']}'s conversation.")
            return
        if a.button("Send", key="ibx_send", type="primary", use_container_width=True, disabled=not text.strip()):
            body = text.strip()
            try:
                if how == "Email":
                    if m:
                        ok, msg = gcamp.email_member(supabase, gym_id, {"id": m["id"], "email": email,
                                                                        "full_name": c["name"]}, subj, body)
                        if not ok:
                            raise RuntimeError(msg)
                    else:
                        pid = gcamp.email_letter(email, subj, body)
                        supabase.table("messages").insert({
                            "gym_id": gym_id, "member_id": None, "channel": "email", "direction": "out",
                            "subject": subj, "body": body, "status": "sent", "provider_id": pid or None,
                            "is_read": True, "meta": {"to": email}}).execute()
                elif how == "WhatsApp":
                    if not m:
                        raise RuntimeError("Choose a linked member to send WhatsApp through GymPulse AI.")
                    import gympulse_communications as comms
                    comms.queue_whatsapp_text(
                        supabase, gym_id, m, body, category="operational",
                        purpose="Inbox manual reply",
                    )
                else:
                    supabase.table("messages").insert({
                        "gym_id": gym_id, "member_id": m["id"], "channel": "portal", "direction": "out",
                        "body": body, "status": "sent", "is_read": True}).execute()
            except Exception as error:
                st.session_state["ibx_flash"] = ("err", f"Not sent: {error}")
                st.rerun()
            _done(f"{'Queued for delivery to' if how in ('Email', 'WhatsApp') and m else 'Sent to'} {c['name']} by {how.lower() if how != 'Member app' else 'the member app'}.")
        b.caption({"Email": "Sent as your gym's email. Their reply comes back here.",
                   "WhatsApp": "Sent from your gym's WhatsApp number.",
                   "Member app": "Shows in their member app under Messages."}[how])


def _done(msg):
    st.session_state["ibx_flash"] = ("ok", msg)
    st.session_state["ibx_n"] = st.session_state.get("ibx_n", 0) + 1
    gw.bump_data_version()
    st.rerun()


# ------------------------------------------------------------------ on the member's profile
def member_unread(supabase, member_id):
    try:
        return len(supabase.table("messages").select("id").eq("member_id", member_id).eq("direction", "in")
                   .eq("is_read", False).execute().data or [])
    except Exception:
        return 0


def render_member_messages(supabase, gym_id, member_row):
    """Member profile → Messages: every email, WhatsApp and member-app message with this member, and a reply box.
    member_row: a one-row DataFrame with id, full_name, phone, email (and photo)."""
    gw._md(CSS)
    m = member_row.iloc[0].to_dict()
    try:
        rows = (supabase.table("messages")
                .select("id, member_id, channel, direction, subject, body, status, is_read, created_at, wa_to, meta")
                .eq("gym_id", gym_id).eq("member_id", m["id"]).order("created_at", desc=True).limit(200)
                .execute().data or [])
    except Exception:
        st.caption("Messages need a one-time database update (follow_up_upgrade.sql).")
        return
    flash = st.session_state.pop("ibx_flash", None)
    if flash:
        (st.success if flash[0] == "ok" else st.error)(flash[1])
    name = gw._text(m.get("full_name"), "Member")
    c = {"key": str(m["id"]), "member_id": m["id"], "name": name, "address": "", "msgs": rows,
         "last": rows[0] if rows else {}, "unread": 0,
         "channels": list(dict.fromkeys(r.get("channel") for r in rows))}
    if any(r.get("direction") == "in" and not r.get("is_read") for r in rows):
        _mark_read(supabase, c)                               # opening the profile tab reads them
    if rows:
        out, last_day = [], None
        for r in reversed(rows[:60]):
            out.append(_bubble(r, last_day))
            t = pd.to_datetime(r.get("created_at"), errors="coerce", utc=True)
            if not pd.isna(t):
                last_day = t.tz_convert(gw.APP_TZ).date()
        gw._md('<div class="ibx-thread" role="log" aria-label="Messages with ' + gw._esc(name) + '">'
               + "".join(out) + "</div>")
        if len(rows) > 60:
            st.caption("Showing the latest 60 messages.")
    else:
        gw._md(f'<div class="ibx-empty"><b>No messages yet</b>Emails, WhatsApp messages and member-app messages '
               f'with {gw._esc(name.split(" ")[0])} will show here.</div>')
    _compose(supabase, gym_id, c, m)
