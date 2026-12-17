"""Public "Book a demo" flow for the GymPulse AI website.

?demo=book            booking page: details, date, free time slot
?demo_cancel=<token>  cancel a booking from the link in the confirmation email

Bookings are stored through Supabase functions (sql/demo_bookings.sql), so
visitors never read the table. Each booking creates a Zoho Calendar event with
its own Zoho Meeting link; both the client and the owner receive a calendar invite.

Settings (Render environment variables or Streamlit secrets):
  ZOHO_CLIENT_ID       Zoho OAuth client ID
  ZOHO_CLIENT_SECRET   Zoho OAuth client secret
  ZOHO_REFRESH_TOKEN   offline refresh token with Calendar + Meeting scopes
  ZOHO_CALENDAR_UID    calendar UID where demo events are created
  ZOHO_ACCOUNTS_URL    optional Zoho accounts data-centre URL
  ZOHO_CALENDAR_API_BASE optional Zoho Calendar API base URL
  DEMO_OWNER_EMAIL    where new bookings are sent (default emmanuel@usegympulseai.com)
  DEMO_EMAIL_FROM     retired; platform emails use PLATFORM_EMAIL_FROM (default GYMPULSE AI <hello@usegympulseai.com>)
  DEMO_DAYS           working days, default Mon,Tue,Wed,Thu,Fri
  DEMO_HOURS          first and last start time, default 10:00-16:30
  DEMO_SLOT_MINUTES   gap between bookable start times, default 30 (also blocks overlaps)
  DEMO_LENGTH_MINUTES length of the call itself, default 15 (must not exceed the slot)
  RESEND_API_KEY, EMAIL_FROM   email sending (already used by Follow-ups)
"""
import base64
import os
import uuid
from datetime import datetime, time, timedelta, timezone

import streamlit as st

import gympulse_workspaces as gw

TZ = gw.APP_TZ
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MEMBER_RANGES = ["Under 100", "100–300", "300–700", "700–1,500", "Over 1,500"]


def _setting(name, default=""):
    v = os.environ.get(name)
    if v:
        return v.strip()
    try:
        return str(st.secrets.get(name, default) or default).strip()
    except Exception:
        return default


def config():
    days = [d.strip()[:3].title() for d in _setting("DEMO_DAYS", "Mon,Tue,Wed,Thu,Fri").split(",") if d.strip()]
    hours = _setting("DEMO_HOURS", "10:00-16:30").split("-")
    try:
        first = time.fromisoformat(hours[0].strip())
        last = time.fromisoformat(hours[1].strip())
    except Exception:
        first, last = time(10, 0), time(16, 30)
    try:
        slot = max(15, min(90, int(_setting("DEMO_SLOT_MINUTES", "30") or 30)))
    except ValueError:
        slot = 30
    try:
        length = max(10, min(slot, int(_setting("DEMO_LENGTH_MINUTES", "15") or 15)))
    except ValueError:
        length = min(15, slot)
    return {"owner": _setting("DEMO_OWNER_EMAIL", "emmanuel@usegympulseai.com"),
            "sender": __import__("gympulse_email").PLATFORM_FROM,
            "days": [DAY_NAMES.index(d) for d in days if d in DAY_NAMES] or [0, 1, 2, 3, 4],
            "first": first, "last": last,
            "slot": slot, "length": length}


# ------------------------------------------------------------------ slots
def open_days(cfg, n=21):
    today = datetime.now(TZ).date()
    out, d = [], today
    while len(out) < n:
        if d.weekday() in cfg["days"]:
            out.append(d)
        d += timedelta(days=1)
    return out


def day_slots(cfg, day):
    out, t = [], datetime.combine(day, cfg["first"], tzinfo=TZ)
    end = datetime.combine(day, cfg["last"], tzinfo=TZ)
    while t <= end:
        out.append(t)
        t += timedelta(minutes=cfg["slot"])
    return out


def taken_slots(supabase, day):
    start = datetime.combine(day, time(0, 0), tzinfo=TZ)
    try:
        rows = supabase.rpc("demo_taken_slots", {
            "p_from": start.astimezone(timezone.utc).isoformat(),
            "p_to": (start + timedelta(days=1)).astimezone(timezone.utc).isoformat()}).execute().data or []
    except Exception:
        return None
    taken = set()
    for r in rows:
        v = r if isinstance(r, str) else (list(r.values())[0] if isinstance(r, dict) else r)
        try:
            taken.add(datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(TZ).replace(second=0, microsecond=0))
        except Exception:
            pass
    return taken


def bookable(supabase, cfg):
    """{day: [free slots]} for the open days that still have a free time, in one database call
    (None if booking isn't set up). The form only offers these days, so it never opens on a full day."""
    days = open_days(cfg)
    start = datetime.combine(days[0], time(0, 0), tzinfo=TZ)
    end = datetime.combine(days[-1], time(0, 0), tzinfo=TZ) + timedelta(days=1)
    try:
        rows = supabase.rpc("demo_taken_slots", {
            "p_from": start.astimezone(timezone.utc).isoformat(),
            "p_to": end.astimezone(timezone.utc).isoformat()}).execute().data or []
    except Exception:
        return None
    taken = set()
    for r in rows:
        v = r if isinstance(r, str) else (list(r.values())[0] if isinstance(r, dict) else r)
        try:
            taken.add(datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(TZ).replace(second=0, microsecond=0))
        except Exception:
            pass
    soon = datetime.now(TZ) + timedelta(hours=2)
    out = {}
    for d in days:
        free = [x for x in day_slots(cfg, d) if x > soon and x not in taken]
        if free:
            out[d] = free
    return out


def free_slots(supabase, cfg, day):
    taken = taken_slots(supabase, day)
    if taken is None:
        return None
    soon = datetime.now(TZ) + timedelta(hours=2)
    return [s for s in day_slots(cfg, day) if s > soon and s not in taken]


# ------------------------------------------------------------------ calendar
def _ics_time(dt):
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _ics_escape(text):
    return str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def ics_invite(b, cfg):
    start = b["start"]
    end = start + timedelta(minutes=cfg["length"])
    meet = b.get("meeting_url") or "Zoho Meeting link will follow by email"
    desc = (f"GymPulse AI demo for {b['gym']}.\nJoin: {meet}\n\n"
            f"Booked by {b['name']} ({b['email']}{', ' + b['phone'] if b['phone'] else ''}).\n"
            f"Members: {b['members'] or 'not given'}.\nNotes: {b['notes'] or 'none'}\n\n"
            f"Need to cancel? {b['cancel_url']}")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//GymPulse AI//Demo booking//EN",
             "CALSCALE:GREGORIAN", "METHOD:REQUEST", "BEGIN:VEVENT",
             f"UID:{b['id']}@usegympulseai.com", f"DTSTAMP:{_ics_time(datetime.now(timezone.utc))}",
             f"DTSTART:{_ics_time(start)}", f"DTEND:{_ics_time(end)}",
             f"SUMMARY:{_ics_escape('GymPulse AI demo · ' + b['gym'])}",
             f"DESCRIPTION:{_ics_escape(desc)}", f"LOCATION:{_ics_escape(meet)}",
             f"ORGANIZER;CN=GymPulse AI:mailto:{cfg['owner']}",
             f"ATTENDEE;CN={_ics_escape(b['name'])};RSVP=TRUE:mailto:{b['email']}",
             "STATUS:CONFIRMED", "BEGIN:VALARM", "TRIGGER:-PT15M", "ACTION:DISPLAY",
             "DESCRIPTION:GymPulse AI demo in 15 minutes", "END:VALARM", "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


def calendar_event_url(b, cfg):
    """Zoho Calendar event URL. The attached ICS is the calendar fallback."""
    return b.get("calendar_url") or ""


# ------------------------------------------------------------------ email
def _log(msg):
    """Shows up in Render → Logs, so email problems are never silent."""
    print(f"[GymPulse demo email] {msg}", flush=True)


def _send(to, subject, html, text, ics=None):
    import requests
    # Demo emails come from Emmanuel; EMAIL_FROM stays the sender for gyms' member emails
    key, sender = _setting("RESEND_API_KEY"), config()["sender"] or _setting("EMAIL_FROM")
    if not key:
        _log("not sent: RESEND_API_KEY is not set on this service")
        return False
    payload = {"from": sender, "to": [to], "subject": subject, "html": html, "text": text}
    reply = __import__("gympulse_email").PLATFORM_REPLY_TO
    if reply:
        payload["reply_to"] = reply
    attempts = []
    if ics:
        attempts.append({**payload, "attachments": [{
            "filename": "gympulse-demo.ics",
            "content": base64.b64encode(ics.encode()).decode()}]})
    attempts.append(payload)          # if the attachment is refused, send without it
    for body in attempts:
        try:
            r = requests.post("https://api.resend.com/emails", json=body, timeout=20,
                              headers={"Authorization": f"Bearer {key}"})
        except Exception as error:
            _log(f"not sent to {to}: could not reach Resend ({error})")
            continue
        if r.status_code < 300:
            _log(f"sent to {to}: {subject}")
            return True
        _log(f"Resend refused email to {to} ({r.status_code}): {r.text[:300]}")
    return False


def _email_html(title, rows, cta=None, footer="", intro="", preheader=""):
    import gympulse_email as ge
    buttons = "".join(ge.button(label, url, primary=(i == 0)) for i, (label, url) in enumerate(cta or []))
    body = (f"<p style=\"margin:0 0 6px\">{intro}</p>" if intro else "") + ge.details(rows) + \
        (f'<div style="margin-top:8px">{buttons}</div>' if buttons else "")
    return ge.layout(title, body, preheader=preheader, footer_html=footer)


def send_confirmations(b, cfg):
    when = f"{b['start']:%A %d %B %Y, %I:%M %p} (Lagos time)"
    # The event creates a unique Zoho Meeting conference for this booking.
    try:
        from gympulse_zoho import create_demo_event
        b.update(create_demo_event(
            name=b["name"], email=b["email"], company=b["gym"],
            starts_at=b["start"], duration_minutes=cfg["length"]))
    except Exception as error:
        b["meeting_url"] = ""
        b["calendar_url"] = ""
        b["zoho_error"] = str(error)
        _log(f"Zoho event creation failed for booking {b.get('id')}: {error}")

    meet = b.get("meeting_url", "")
    cal = calendar_event_url(b, cfg)
    ics = ics_invite(b, cfg)
    join = (f'<a href="{gw._esc(meet)}" style="color:#0B8F5A">{gw._esc(meet)}</a>' if meet
            else "We'll send your Zoho Meeting link separately.")
    calendar_cta = [("View Zoho Calendar event", cal)] if cal else []
    client_html = _email_html(
        f"Your GymPulse AI demo is booked, {b['name'].split(' ')[0]}",
        [("When", gw._esc(when)), ("Length", f"{cfg['length']} minutes"), ("Where", "Zoho Meeting"),
         ("Join", join), ("Gym", gw._esc(b["gym"]))],
        ([("Join Zoho Meeting", meet)] if meet else []) + calendar_cta,
        f"Can't make it? <a href=\"{gw._esc(b['cancel_url'])}\" style=\"color:#5B6678\">Cancel this booking</a>. "
        "Reply to this email to pick another time.",
        intro="Thanks for booking. Here are your details. The calendar invite is attached.",
        preheader=f"{when} on Zoho Meeting")
    client_text = (f"Your GymPulse AI demo is booked.\n\nWhen: {when}\nLength: {cfg['length']} minutes\n"
                   f"Join: {meet or 'Zoho Meeting link will follow by email'}\n"
                   f"Calendar: {cal or 'An .ics calendar invite is attached'}\n\n"
                   f"Cancel: {b['cancel_url']}\n")
    owner_html = _email_html(
        f"New demo booked: {b['gym']}",
        [("When", gw._esc(when)), ("Name", gw._esc(b["name"])), ("Email", gw._esc(b["email"])),
         ("WhatsApp", gw._esc(b["phone"] or "—")), ("Gym", gw._esc(b["gym"])),
         ("Members", gw._esc(b["members"] or "—")), ("Notes", gw._esc(b["notes"] or "—"))],
        ([("Join Zoho Meeting", meet)] if meet else []) + calendar_cta
        + ([("WhatsApp them", f"https://wa.me/{gw.whatsapp_digits(b['phone'])}")]
           if gw.whatsapp_digits(b["phone"]) else []),
        ("Zoho event creation needs attention. " if b.get("zoho_error") else "")
        + "The calendar invite is attached. Bookings are in Supabase → Table Editor → demo_bookings.")
    owner_text = (f"New demo: {b['gym']}\nWhen: {when}\nName: {b['name']}\nEmail: {b['email']}\n"
                  f"WhatsApp: {b['phone']}\nMembers: {b['members']}\nNotes: {b['notes']}\n"
                  + (f"ZOHO ERROR: {b['zoho_error']}\n" if b.get("zoho_error") else "")
                  + f"Zoho Meeting: {meet or 'not created'}\nCalendar event: {cal or 'not created'}\n")
    sent_client = _send(b["email"], "Your GymPulse AI demo is booked", client_html, client_text, ics)
    _send(cfg["owner"], f"New demo booked · {b['gym']} · {b['start']:%a %d %b %I:%M %p}",
          owner_html, owner_text, ics)
    return sent_client


def persist_zoho_event(supabase, booking, cancel_token):
    """Persist the Zoho UID so a later cancellation can remove the calendar event."""
    if not booking.get("event_uid"):
        return False
    try:
        response = supabase.rpc("save_demo_zoho_event", {
            "p_booking_id": booking["id"],
            "p_cancel_token": str(cancel_token),
            "p_event_uid": booking["event_uid"],
            "p_event_etag": booking.get("event_etag", ""),
            "p_meeting_url": booking.get("meeting_url", ""),
            "p_calendar_url": booking.get("calendar_url", ""),
        }).execute()
        if response.data is False:
            _log(f"Zoho event UID was not persisted for booking {booking.get('id')}.")
            return False
        return True
    except Exception as error:
        _log(f"Could not persist Zoho event UID for booking {booking.get('id')}: {error}")
        return False


# ------------------------------------------------------------------ pages
PAGE_CSS = """
.bk-wrap { max-width: 760px; margin: 0 auto; }
.bk-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 6px 0 22px; }
.bk-head img { height: 42px; }
html body .stApp.stApp.stApp [data-testid="stMarkdownContainer"] .bk-head a,
html body .stApp.stApp.stApp [data-testid="stMarkdownContainer"] .bk-head a:visited { color: #93A1B8 !important;
    font-size: 13.5px; font-weight: 600; text-decoration: none !important; border: 0 !important; }
html body .stApp.stApp.stApp [data-testid="stMarkdownContainer"] .bk-head a:hover { color: #E6EAF0 !important; }
.bk-title { font-family: 'Space Grotesk', 'Inter', sans-serif; font-size: 40px; font-weight: 700;
    letter-spacing: -1.3px; line-height: 1.08; color: #F4F7FB; }
.bk-sub { color: #93A1B8; font-size: 15.5px; line-height: 1.6; margin: 10px 0 18px; }
.bk-points { display: flex; flex-wrap: wrap; gap: 8px 18px; color: #C9D3E3; font-size: 13.5px; margin-bottom: 18px; }
.bk-points span::before { content: "✓ "; color: #B7F34A; font-weight: 800; }
.bk-done { border-radius: 20px; padding: 26px; border: 1px solid rgba(183,243,74,0.35);
    background: radial-gradient(420px 180px at 100% 0%, rgba(53,214,237,0.14), transparent 70%), #10172A; }
.bk-done h2 { margin: 0 0 6px; font-size: 26px; color: #F4F7FB; }
.bk-when { font-size: 18px; font-weight: 700; color: #B7F34A; margin: 10px 0 4px; }
.bk-small { color: #93A1B8; font-size: 13px; line-height: 1.55; }


"""


def _header():
    gw._md(f'<style>{PAGE_CSS}</style><div class="bk-wrap"><div class="bk-head">'
           f'<img src="/app/static/gympulse-email-logo.png" alt="GymPulse AI">'
           f'<a href="./" target="_self">← Back to site</a></div></div>')


def render_router(supabase):
    if st.query_params.get("demo_cancel"):
        return render_cancel(supabase, st.query_params.get("demo_cancel"))
    return render_booking(supabase)


def render_booking(supabase):
    cfg = config()
    _header()
    col = gw.center("booking", 760)
    with col:
        done = st.session_state.get("demo_booked")
        if done:
            return _render_done(done, cfg)
        gw._md(f'<div class="bk-title">Book a {cfg["length"]}-minute demo</div>'
               '<div class="bk-sub">See GymPulse AI with your own gym in mind: who’s drifting, why, '
               'and the plays that keep them. Live on Zoho Meeting with the founder.</div>'
               '<div class="bk-points"><span>No preparation needed</span><span>Zoho Meeting</span>'
               '<span>Free, no obligation</span></div>')
        avail = bookable(supabase, cfg)
        with st.container(border=True, key="card_demo_form"):
            c1, c2 = st.columns(2)
            name = c1.text_input("Your full name", key="dm_name")
            email = c2.text_input("Email address", key="dm_email",
                                  help="Your confirmation and Zoho Meeting link go here.")
            c3, c4 = st.columns(2)
            gym = c3.text_input("Gym name", key="dm_gym")
            phone = c4.text_input("WhatsApp number (optional)", key="dm_phone",
                                  placeholder="e.g. 0803 000 0000")
            members = st.selectbox("How many members do you have?", MEMBER_RANGES, index=None,
                                   placeholder="Choose a range", key="dm_members")
            if avail is None:
                st.warning("Online booking is being set up. Email emmanuel@usegympulseai.com and we'll "
                           "book your demo straight away.")
                return
            if not avail:
                st.info("Every demo time for the next few weeks is booked. Email emmanuel@usegympulseai.com "
                        "and we'll find a time that suits you.")
                return
            days = list(avail)
            if st.session_state.get("dm_day") not in days:
                st.session_state.pop("dm_day", None)          # first open, or that day just filled up
            today = datetime.now(TZ).date()
            day = st.selectbox("Date", days, key="dm_day",
                               format_func=lambda d: ("Today, " if d == today else
                                                      "Tomorrow, " if d == today + timedelta(days=1) else "")
                               + f"{d:%A %d %B}")
            slots = avail[day]
            if not slots:
                pick = None
            else:
                # Tap "Set a time", scroll the list of free times, tap one. Nothing is chosen until they do.
                fmt = lambda s: f"{s:%I:%M %p}".lstrip("0")
                pick = st.selectbox("Time (Lagos time, WAT)", slots, index=None, placeholder="Set a time",
                                    format_func=fmt, key=f"dm_time_{day}")
                st.caption(f"You picked {pick:%A %d %B at} {fmt(pick)}. Each demo is {cfg['length']} minutes." if pick else
                           f"Each demo is {cfg['length']} minutes.")
            notes = st.text_area("Anything we should know? (optional)", key="dm_notes", height=80,
                                 placeholder="e.g. we use a spreadsheet today, two locations…")
            go = st.button("Confirm my demo", type="primary", use_container_width=True, key="dm_go",
                           disabled=not pick)
        st.caption("We only use these details to arrange your demo. "
                   "See our Privacy Policy on the main page.")
        if go:
            problem = None
            if not name.strip() or not gym.strip():
                problem = "Please add your name and your gym's name."
            elif "@" not in email or "." not in email.split("@")[-1]:
                problem = "Please enter a valid email address so we can send your confirmation."
            if problem:
                st.error(problem)
                return
            _book(supabase, cfg, name, email, phone, gym, members, notes, pick)


def _book(supabase, cfg, name, email, phone, gym, members, notes, start):
    # Recheck against Supabase at the moment of confirmation. The calendar may
    # have been open while another visitor booked this slot.
    latest = free_slots(supabase, cfg, start.date())
    if latest is None:
        st.error("We couldn't verify availability. Please try again in a moment.")
        st.rerun()
        return
    if start not in latest:
        st.warning("That time has just been booked. The available times have been refreshed; please choose another.")
        st.rerun()
        return
    try:
        rows = supabase.rpc("book_demo", {
            "p_name": name.strip(), "p_email": email.strip(), "p_phone": phone.strip(),
            "p_gym": gym.strip(), "p_members": members or "", "p_notes": notes.strip(),
            "p_starts_at": start.astimezone(timezone.utc).isoformat(),
            "p_duration": cfg["slot"]}).execute().data or []
    except Exception as error:
        msg = str(error)
        if "slot_taken" in msg:
            st.error("Someone just booked that time. Please pick another slot.")
        elif "too_many" in msg:
            st.error("You already have upcoming demos booked. Check your email for the details.")
        elif "bad_time" in msg:
            st.error("That time is no longer available. Please pick another slot.")
        elif "bad_email" in msg:
            st.error("Please check your email address.")
        else:
            st.error("We couldn't book that right now. Please try again, or email emmanuel@usegympulseai.com.")
        if "slot_taken" in msg or "bad_time" in msg:
            st.rerun()
        return
    row = rows[0] if rows else {}
    token = row.get("cancel_token") or str(uuid.uuid4())
    b = {"id": row.get("booking_id") or token, "name": name.strip(), "email": email.strip().lower(),
         "phone": phone.strip(), "gym": gym.strip(), "members": members or "", "notes": notes.strip(),
         "start": start, "cancel_url": f"{gw.APP_URL}/?demo_cancel={token}"}
    b["emailed"] = send_confirmations(b, cfg)
    persist_zoho_event(supabase, b, token)
    st.session_state["demo_booked"] = b
    st.rerun()


def _render_done(b, cfg):
    import gympulse_reports as rp
    meet = b.get("meeting_url", "")
    gw._md(f"""<div class="bk-done"><h2>You're booked, {gw._esc(b['name'].split(' ')[0])} 🎉</h2>
        <div class="bk-when">{b['start']:%A %d %B, %I:%M %p} · Lagos time</div>
        <div class="bk-small">{cfg['length']}-minute demo on Zoho Meeting for <b>{gw._esc(b['gym'])}</b>.<br>
        {"A confirmation with your Zoho Meeting link and a calendar invite is on its way to <b>" + gw._esc(b['email']) + "</b>."
         if b.get("emailed") and b.get("meeting_url") else "Your booking is confirmed. We will send the Zoho Meeting link once the calendar event is ready."}</div></div>""")
    c1, c2 = st.columns(2)
    if meet:
        c1.link_button("Join link: Zoho Meeting", meet, use_container_width=True)
    if b.get("calendar_url"):
        c2.link_button("View Zoho Calendar event", b["calendar_url"], use_container_width=True)
    else:
        c2.caption("A calendar invite is attached to your confirmation email.")
    rp.download_link("Download calendar invite (.ics)", ics_invite(b, cfg), "gympulse-demo.ics",
                     "text/calendar", "dm_ics")
    st.caption(f"Need to change it? Reply to the confirmation email, or cancel here: {b['cancel_url']}")
    if st.button("Book another time", type="tertiary", key="dm_again"):
        st.session_state.pop("demo_booked", None)
        st.rerun()


def render_cancel(supabase, token):
    _header()
    col = gw.center("booking2", 760)
    with col:
        gw._md('<div class="bk-title">Cancel your demo</div>'
               '<div class="bk-sub">If you cancel, the time is freed for someone else. '
               'You can book again any time.</div>')
        if st.session_state.get("demo_cancelled"):
            st.success("Your demo is cancelled. We hope to see you another time.")
            st.link_button("Book a new time", "./?demo=book", use_container_width=True)
            return
        if st.button("Yes, cancel my demo", type="primary", key="dm_cancel"):
            try:
                rows = supabase.rpc("cancel_demo", {"p_token": str(token)}).execute().data or []
            except Exception:
                rows = None
            if not rows:
                st.error("This link has expired or the demo was already cancelled.")
                return
            r = rows[0]
            zoho_cancel_error = ""
            if r.get("zoho_event_uid"):
                try:
                    from gympulse_zoho import delete_demo_event
                    delete_demo_event(r["zoho_event_uid"], r.get("zoho_event_etag"))
                except Exception as error:
                    zoho_cancel_error = str(error)
                    _log(f"Zoho event cancellation failed for booking token: {error}")
            cfg = config()
            try:
                when = datetime.fromisoformat(str(r["starts_at"]).replace("Z", "+00:00")).astimezone(TZ)
                when_txt = f"{when:%A %d %B, %I:%M %p}"
            except Exception:
                when_txt = str(r.get("starts_at"))
            _send(cfg["owner"], f"Demo cancelled · {r.get('gym_name')}",
                  _email_html(f"Demo cancelled: {r.get('gym_name')}",
                              [("Was booked for", gw._esc(when_txt)), ("Name", gw._esc(r.get("full_name"))),
                               ("Email", gw._esc(r.get("email")))]),
                  f"Demo cancelled: {r.get('gym_name')} · {when_txt}"
                  + (f"\nZoho event cancellation failed: {zoho_cancel_error}" if zoho_cancel_error else ""))
            st.session_state["demo_cancelled"] = True
            st.rerun()