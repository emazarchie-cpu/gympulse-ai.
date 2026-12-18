"""GymPulse AI · sign up by booking a demo; the app opens after set-up.

New owners sign up and pick a demo time in the same form. Until the founder (or an agent) has shown them
around and set the gym up, signing in shows "Your demo is booked" instead of the app. In Admin -> Gyms the
founder taps "Set-up done", which opens the app and starts the 30 free days from that day.

* The demo is booked through the existing demo booking (gympulse_booking, book_demo).
* The owner's account carries user_metadata demo_first=True and demo_at (ISO time).
* Set-up is recorded in platform_settings under "gym_setup" ({"gyms": {gym_id: {"done_on", "by"}}}), which gyms
  can't read or change. Owners who signed up before this existed are never held back (no demo_first).
"""
from datetime import datetime, timedelta, timezone

import streamlit as st

import gympulse_workspaces as gw

KEY = "gym_setup"
DAYS_OFFERED = 10


# ------------------------------------------------------------------ page loading
def hold():
    """Keep the page behind the loading screen until done() (see hide_streamlit_chrome: .gp-hold/.gp-done)."""
    st.markdown('<span class="gp-hold"></span>', unsafe_allow_html=True)


def done():
    st.markdown('<span class="gp-done"></span>', unsafe_allow_html=True)


@st.cache_data(ttl=60, show_spinner=False)
def _bookable_cached(_supabase, cfg_key):
    import gympulse_booking as gb
    return gb.bookable(_supabase, gb.config())


# ------------------------------------------------------------------ demo times for the sign-up form
def slot_options(supabase):
    """Free demo times over the next open days as one flat list (None when booking isn't set up).
    Kept for a minute, so the page doesn't wait on the booking calendar every time it opens."""
    import gympulse_booking as gb
    cfg = gb.config()
    avail = _bookable_cached(supabase, str(sorted((k, str(v)) for k, v in cfg.items())))
    if avail is None:                                # a failed lookup isn't kept: try again now
        _bookable_cached.clear()
        avail = gb.bookable(supabase, cfg)
    if not avail:                                    # still failing, or every time is taken
        return None, cfg
    out = []
    for day in list(avail)[:DAYS_OFFERED]:
        out += avail[day]
    return out, cfg


def slot_label(s):
    today = datetime.now(gw.APP_TZ).date()
    day = ("Today" if s.date() == today else "Tomorrow" if s.date() == today + timedelta(days=1)
           else f"{s:%a %-d %b}")
    return f"{day}, {s:%-I:%M %p}"


def book(supabase, cfg, name, email, phone, gym, start, notes="", members=""):
    """Book the demo. Returns (booking dict or None, error message or None)."""
    import gympulse_booking as gb
    import uuid
    try:
        rows = supabase.rpc("book_demo", {
            "p_name": name, "p_email": email, "p_phone": phone, "p_gym": gym, "p_members": members or "",
            "p_notes": ("Signed up for an account (set-up demo)\n" + notes).strip(),
            "p_starts_at": start.astimezone(timezone.utc).isoformat(), "p_duration": cfg["slot"]}).execute().data or []
    except Exception as error:
        msg = str(error)
        if "slot_taken" in msg or "bad_time" in msg:
            return None, "Someone just booked that time. Please pick another."
        if "too_many" in msg:
            return None, "You already have a demo booked. Check your email for the details."
        if "bad_email" in msg:
            return None, "Please check your email address."
        return None, "We couldn't book the demo right now. Please try again in a minute."
    _bookable_cached.clear()                         # that time is taken now
    row = rows[0] if rows else {}
    token = row.get("cancel_token") or str(uuid.uuid4())
    b = {"id": row.get("booking_id") or token, "name": name, "email": email.lower(), "phone": phone, "gym": gym,
         "members": members or "", "notes": notes, "start": start, "cancel_url": f"{gw.APP_URL}/?demo_cancel={token}"}
    try:
        b["emailed"] = gb.send_confirmations(b, cfg)
    except Exception:
        b["emailed"] = False
    gb.persist_zoho_event(supabase, b, token)
    return b, None


# ------------------------------------------------------------------ set-up records (server side)
def _service():
    import gympulse_billing as gbill
    return gbill._service()


def setup_done_all(sc):
    try:
        rows = sc.table("platform_settings").select("value").eq("key", KEY).limit(1).execute().data
        return dict((rows[0]["value"] or {}).get("gyms") or {}) if rows else {}
    except Exception:
        return {}


def founder_welcome_state(sc):
    """Read the durable per-gym founder welcome log."""
    try:
        rows = sc.table("platform_settings").select("value").eq("key", "founder_welcome").limit(1).execute().data or []
        return dict((rows[0].get("value") or {}).get("gyms") or {}) if rows else {}
    except Exception:
        return {}


def send_founder_welcome(sc, gym_id, owner_name, owner_email, gym_name):
    """Send Emmanuel's personal welcome once, after the founder marks setup complete."""
    import os
    import requests
    import gympulse_email as ge

    gid = str(gym_id)
    sent = founder_welcome_state(sc)
    if (sent.get(gid) or {}).get("sent_at"):
        return True
    key = os.environ.get("RESEND_API_KEY", "").strip()
    if not key:
        return False
    first = gw._text(owner_name).split()[0] if gw._text(owner_name) else "there"
    body = (
        f"<p style=\"margin:0 0 12px\">Hi {ge.esc(first)},</p>"
        f"<p style=\"margin:0 0 12px\">I wanted to personally welcome you to GYMPULSE AI. "
        f"We've completed the initial setup for <b>{ge.esc(gym_name)}</b>, and your member records are now in your workspace.</p>"
        "<p style=\"margin:0 0 12px\">You can now start using GYMPULSE AI to manage your members, "
        "check-ins, payments, renewals and retention workflows. Your 30-day trial has started.</p>"
        "<p style=\"margin:0 0 12px\">My team and I are here to help you get the most out of the platform. "
        "If you need anything or have feedback, just reply to this email. I'll be glad to hear from you.</p>"
        "<p style=\"margin:0\">Welcome aboard,<br><b>Emmanuel Archibong</b><br>Founder, GYMPULSE AI</p>"
    )
    subject = f"Welcome to GYMPULSE AI, {first}"
    payload = {
        "from": ge.FOUNDER_FROM, "to": [owner_email], "reply_to": "emmanuel@usegympulseai.com",
        "subject": subject, "html": ge.layout("A personal welcome from our founder", body, preheader=subject),
        "text": (f"Hi {first},\n\nI wanted to personally welcome you to GYMPULSE AI. "
                 f"We've completed the initial setup for {gym_name}, and your member records are now in your workspace.\n\n"
                 "You can now manage your members, check-ins, payments, renewals and retention workflows. "
                 "Your 30-day trial has started.\n\n"
                 "My team and I are here to help. Reply to this email if you need anything.\n\n"
                 "Welcome aboard,\nEmmanuel Archibong\nFounder, GYMPULSE AI")
    }
    try:
        response = requests.post(
            "https://api.resend.com/emails", json=payload, timeout=25,
            headers={"Authorization": f"Bearer {key}", "Idempotency-Key": f"founder-welcome-{gid}"}
        )
        if response.status_code >= 300:
            print(f"[Founder welcome] Resend refused {owner_email}: {response.status_code} {response.text[:250]}", flush=True)
            return False
        sent[gid] = {"sent_at": datetime.now(timezone.utc).isoformat(), "email": owner_email}
        sc.table("platform_settings").upsert(
            {"key": "founder_welcome", "value": {"gyms": sent},
             "updated_at": datetime.now(timezone.utc).isoformat()}, on_conflict="key"
        ).execute()
        return True
    except Exception as error:
        print(f"[Founder welcome] Could not send to {owner_email}: {error}", flush=True)
        return False


def mark_done(sc, gym_id, by="admin", trial_days=30, entry=None):
    """Open the app, start its free days and personally welcome its owner after setup."""
    import gympulse_billing as gbill
    done = setup_done_all(sc)
    done[str(gym_id)] = {"done_on": gw.today_local().isoformat(), "by": by}
    sc.table("platform_settings").upsert({"key": KEY, "value": {"gyms": done},
                                          "updated_at": datetime.now(timezone.utc).isoformat()},
                                         on_conflict="key").execute()
    gbill.admin_set(sc, gym_id, status="trial",
                    trial_ends_on=(gw.today_local() + timedelta(days=trial_days - 1)).isoformat())
    if entry and entry.get("email"):
        return send_founder_welcome(sc, gym_id, entry.get("owner"), entry["email"], entry.get("name") or "your gym")
    return False


def _user_meta():
    """The signed-in owner's user_metadata, read once per session with the server key."""
    hit = st.session_state.get("_onb_meta")
    if hit is not None:
        return hit
    meta = {}
    uid = (st.session_state.get("auth_user") or {}).get("id")
    sc = _service()
    if uid and sc:
        try:
            user = getattr(sc.auth.admin.get_user_by_id(uid), "user", None)
            meta = dict(getattr(user, "user_metadata", None) or {})
        except Exception:
            meta = {}
    st.session_state["_onb_meta"] = meta
    return meta


def waiting(gym_id):
    """True while this owner signed up through a demo and their gym hasn't been set up yet."""
    if not gym_id:
        return False
    meta = _user_meta()
    if not meta.get("demo_first"):
        return False
    sc = _service()
    if sc is None:
        return False                                   # never lock anyone out because a key is missing
    return str(gym_id) not in setup_done_all(sc)


def render_waiting(log_out=None):
    meta = _user_meta()
    first = (gw._text(meta.get("full_name")).split() or ["there"])[0]
    when = None
    try:
        when = datetime.fromisoformat(str(meta.get("demo_at"))).astimezone(gw.APP_TZ)
    except Exception:
        pass
    import gympulse_booking as gb
    meet = meta.get("demo_meet_url") or ""
    col = gw.center("onb_wait", 620)
    with col:
        gw._md('<div class="onb-eyebrow">Welcome to GymPulse AI</div>'
               f'<div class="onb-title">Your demo is booked, {gw._esc(first)}.</div>'
               + (f'<div class="onb-when">{when:%A %-d %B} at {when:%-I:%M %p}, Lagos time</div>' if when else "")
               + '<div class="onb-sub">On the call we show you around and set up your gym together: your members, '
                 'your check-ins, and who to call first. Your 30 free days start then, so you don\'t lose any of '
                 'them.</div>'
               '<ol class="onb-steps"><li><b>Before the call:</b> have your member list ready, from Excel, '
               'your current software or register.</li><li><b>On the call:</b> we load it together and record your '
               'first check-ins.</li><li><b>After the call:</b> the app opens here, and your 30 free days start.</li>'
               '</ol>')
        c1, c2 = st.columns(2)
        if meet:
            c1.link_button("Join the call (Zoho Meeting)", meet, use_container_width=True, type="primary")
        wa = ""
        try:
            import gympulse_billing as gbill
            wa = gw.whatsapp_digits(gbill.pricing(_service()).get("contact_whatsapp"))
        except Exception:
            wa = ""
        msg = "Hi%20GymPulse%20AI%2C%20I%27d%20like%20to%20change%20my%20demo%20time."
        c2.link_button("Change the time", f"https://wa.me/{wa}?text={msg}" if len(wa) >= 10 else
                       "mailto:hello@usegympulseai.com?subject=Change%20my%20demo%20time", use_container_width=True)
        st.caption("The confirmation email has your calendar invite. Questions: hello@usegympulseai.com")
        if log_out is not None:
            st.button("Log out", on_click=log_out, type="tertiary", key="onb_logout")
    gw._md("""<style>
.onb-eyebrow{color:var(--gp-muted,#8A96AB);font-size:14px;margin:28px 0 6px}
.onb-title{font-family:'Instrument Sans',sans-serif;font-weight:500;letter-spacing:-0.035em;font-size:clamp(30px,5vw,44px);
 line-height:1.08;color:var(--gp-text,#F4F6FA)}
.onb-when{margin-top:10px;font-size:17px;color:#B7F34A;font-weight:600}
.onb-sub{margin-top:14px;color:var(--gp-muted,#AAB4C3);font-size:15px;line-height:1.6}
.onb-steps{margin:18px 0 18px 18px;padding:0;color:var(--gp-text,#E6EAF0);font-size:14.5px;line-height:1.6}
.onb-steps li{margin:0 0 8px}
html body .stApp [data-testid="stBaseLinkButton-primary"], html body .stApp [data-testid="stBaseLinkButton-primary"] *{
 color:#0B1220 !important;font-weight:700 !important}
</style>""")


# ------------------------------------------------------------------ admin
def render_admin(sc, gyms, audit):
    """Admin -> Gyms: complete set-up and send/retry the founder's personal welcome."""
    done = setup_done_all(sc)
    welcome = founder_welcome_state(sc)
    wait = [g for g in gyms if g.get("demo_first") and str(g["gym"]["id"]) not in done]
    pending = [g for g in gyms if g.get("demo_first") and str(g["gym"]["id"]) in done
               and not (welcome.get(str(g["gym"]["id"])) or {}).get("sent_at")]
    if not wait and not pending:
        return

    def when(g):
        try:
            return datetime.fromisoformat(str(g.get("demo_at"))).astimezone(gw.APP_TZ)
        except Exception:
            return None

    if wait:
        st.markdown(f"**Waiting for set-up** ({len(wait)})")
        st.caption("Complete the demo and import the gym's member records first. Then tap Set-up done: this opens the app, starts their 30 free days and sends a personal welcome email from Emmanuel.")
        wait.sort(key=lambda g: (when(g) is None, when(g) or datetime.max.replace(tzinfo=timezone.utc)))
        gw.table([{"Demo": f"{when(g):%a %-d %b, %-I:%M %p}" if when(g) else "–", "Gym": g["name"],
                   "Owner": g["owner"] or "–", "WhatsApp": g.get("phone") or g.get("signup_phone") or "–",
                   "Members": (g.get("onboarding") or {}).get("members") or "–",
                   "Uses today": ", ".join((g.get("onboarding") or {}).get("software") or []) or "–",
                   "Check-ins": (g.get("onboarding") or {}).get("checkins") or "–",
                   "Main worry": (g.get("onboarding") or {}).get("worry") or "–"} for g in wait])
        with st.expander("Their answers in full"):
            for g in wait:
                answers = g.get("onboarding") or {}
                st.markdown(f"**{g['name']}** ({g['owner'] or 'owner'}, {g['email']})")
                st.text(answers_text(answers) or "No answers (signed up before the questions existed).")
        names = {str(g["gym"]["id"]): g["name"] for g in wait}
        with st.form("onb_done"):
            c1, c2 = st.columns([2, 1], vertical_alignment="bottom")
            gid = c1.selectbox("Gym", list(names), format_func=names.get, key="onb_gym")
            go = c2.form_submit_button("Set-up done: start their 30 days", type="primary", use_container_width=True)
        if go:
            g = next(x for x in wait if str(x["gym"]["id"]) == gid)
            welcome_sent = mark_done(sc, gid, entry=g)
            audit(sc, "setup_done", g, {"founder_welcome_sent": bool(welcome_sent)})
            st.session_state["adm_flash"] = (f"{names[gid]} is set up. The app is open and their 30 free days start today."
                                             + (" Emmanuel's personal welcome email was sent." if welcome_sent else
                                                " The founder welcome email is pending; you can retry below."))
            st.rerun()

    if pending:
        st.markdown(f"**Founder welcome email pending** ({len(pending)})")
        st.caption("The gym is already set up. Retry the personal email if the earlier send failed.")
        pick = st.selectbox("Gym", [str(g["gym"]["id"]) for g in pending],
                            format_func=lambda gid: next(g["name"] for g in pending if str(g["gym"]["id"]) == gid),
                            key="founder_welcome_retry_gym")
        if st.button("Send founder welcome email", type="primary", key="founder_welcome_retry"):
            g = next(x for x in pending if str(x["gym"]["id"]) == pick)
            sent = send_founder_welcome(sc, pick, g.get("owner"), g.get("email"), g.get("name") or "your gym")
            if sent:
                audit(sc, "founder_welcome_sent", g, {})
                st.session_state["adm_flash"] = f"Emmanuel's personal welcome email was sent to {g['email']}."
            else:
                st.session_state["adm_flash"] = "The welcome email could not be sent. Check RESEND_API_KEY and the Resend logs."
            st.rerun()


# ------------------------------------------------------------------ the "Get started" page (?start=1)
START_PARAM = "start"
MEMBERS = ["Under 100", "100 to 300", "300 to 700", "700 to 1,500", "Over 1,500"]
BRANCHES = ["One gym", "2 to 3 branches", "4 or more"]
SOFTWARE = ["Another gym management system", "Excel or Google Sheets", "Paper register", "Another app", "Nothing yet"]
CHECKINS = ["Front desk writes it down", "QR code or card scan", "In our gym software", "We don't record visits"]
WORRIES = ["Members stop coming", "Late or missed renewals", "Too much admin", "Getting new members",
           "Something else"]


def answers_text(a):
    """The owner's answers as short lines, for the booking email and Admin."""
    rows = [("Area", a.get("area")), ("Members", a.get("members")), ("Branches", a.get("branches")),
            ("Uses today", ", ".join(a.get("software") or [])), ("Check-ins", a.get("checkins")),
            ("Main worry", a.get("worry")), ("Notes", a.get("notes"))]
    return "\n".join(f"{k}: {v}" for k, v in rows if v)


def render_start(supabase):
    """usegympulseai.com/?start=1: create the account and book the set-up demo, with a few questions that
    prepare the founder for the call. The page stays behind the loading screen until the form is complete."""
    hold()
    _style()
    try:
        _render_start(supabase)
    finally:
        done()


def _render_start(supabase):
    import gympulse_agents as gag
    import gympulse_booking as gb
    import gympulse_legal as gl
    gb._header()
    col = gw.center("start", 640)
    with col:
        done = st.session_state.get("start_done")
        if done:
            gw._md('<div class="st-eyebrow">You\'re in</div>'
                   f'<div class="st-title">Your set-up call is booked, {gw._esc(done["first"])}.</div>'
                   + (f'<div class="st-when">{gw._esc(done["when"])}, Lagos time</div>' if done.get("when") else "")
                   + '<div class="st-sub">We\'ve emailed you the details. Open the confirmation link in that email '
                     '(check spam), then sign in. On the call we set up your gym together, and your 30 free days '
                     'start then.</div>')
            st.link_button("Go to sign in", "./", type="primary", use_container_width=True)
            return
        gw._md('<div class="st-eyebrow">Get started</div>'
               '<div class="st-title">Book your set-up call</div>'
               f'<div class="st-sub">A {gb.config()["length"]}-minute call to show you around and set up your gym together. Your 30 free '
               'days start after the call. A few quick questions first, so we can make the call about your gym.</div>')
        slots, cfg = slot_options(supabase)
        with st.form("start_form", border=False):
            gw._md('<div class="st-sec st-first">You</div>')
            name = st.text_input("Full name")
            c1, c2 = st.columns(2)
            email = c1.text_input("Work email")
            phone = c2.text_input("WhatsApp number", placeholder="e.g. 0803 000 0000")
            c3, c4 = st.columns(2)
            pw = c3.text_input("Create a password", type="password", help="At least 8 characters.")
            pw2 = c4.text_input("Confirm password", type="password")

            gw._md('<div class="st-sec">Your gym</div>')
            c5, c6 = st.columns(2)
            gym = c5.text_input("Gym name", placeholder="Your gym's name")
            area = c6.text_input("Area and city", placeholder="e.g. Lekki, Lagos")
            c7, c8 = st.columns(2)
            members = c7.selectbox("How many members?", MEMBERS, index=None, placeholder="Choose")
            branches = c8.selectbox("Branches", BRANCHES, index=0)
            software = st.multiselect("What do you use to manage members today?", SOFTWARE, placeholder="Choose any")
            checkins = st.selectbox("How do you record visits now?", CHECKINS, index=None, placeholder="Choose")
            worry = st.selectbox("What worries you most?", WORRIES, index=None, placeholder="Choose (optional)")

            gw._md('<div class="st-sec">Your demo</div>')
            if slots:
                pick = st.selectbox("Pick a time (Lagos time)", slots, index=None, format_func=slot_label,
                                    placeholder="Choose a time")
            else:
                pick = None
                gw._md('<div class="st-sub">We\'ll WhatsApp you within one working day to agree a time '
                       'for your demo.</div>')
            notes = st.text_input("Anything else we should know? (optional)",
                                  placeholder="e.g. we're opening a second branch in January")
            ref = st.text_input("Referral code (optional)", value=st.session_state.get("ref_code", ""),
                                help="If someone from GymPulse AI introduced you, enter their code.")
            agree = st.checkbox("I agree to the Terms of Service, Privacy Policy and Data Processing Agreement")
            consent = st.checkbox(gl.CONSENT_TEXT)
            go = st.form_submit_button("Book my set-up call", type="primary", use_container_width=True)
        st.caption("Already have an account? Sign in on the main page.")
        if not go:
            return
        full = " ".join(name.split())
        problems = [m for ok, m in [
            (len(full.split()) >= 2, "your full name"),
            ("@" in email and "." in email.split("@")[-1], "a valid email"),
            (len(gw.whatsapp_digits(phone)) >= 10, "your WhatsApp number"),
            (len(pw) >= 8, "a password of at least 8 characters"),
            (pw == pw2, "matching passwords"),
            (gym.strip(), "your gym's name"),
            (members, "how many members you have"),
            (checkins, "how you record visits"),
            (slots is None or pick, "a call time"),
            (agree and consent, "a tick in both boxes")] if not ok]
        if problems:
            st.error("Please add " + ", ".join(problems) + ".")
            return
        a = {"area": area.strip(), "members": members, "branches": branches, "software": software,
             "checkins": checkins, "worry": worry, "notes": notes.strip()}
        booking, err = (None, None)
        if pick:
            booking, err = book(supabase, cfg, full, email.strip(), phone.strip(), gym.strip(), pick,
                                notes=answers_text(a), members=members)
            if err:
                st.error(err)
                return
        try:
            result = supabase.auth.sign_up({
                "email": email.strip(), "password": pw,
                "options": {"email_redirect_to": "https://usegympulseai.com",
                            "data": {"full_name": full, "business_name": gym.strip(), "account_type": "gym_owner",
                                     "phone": phone.strip(), "referral_code": gag.clean_code(ref) or None,
                                     "sales_ref": str(st.query_params.get("sales_ref") or "").strip()[:80] or None,
                                     "demo_first": True, "demo_at": pick.isoformat() if pick else None,
                                     "demo_meet_url": (booking or {}).get("meeting_url"),
                                     "demo_calendar_url": (booking or {}).get("calendar_url"),
                                     "onboarding": a, "legal": gl.acceptance(email.strip())}}})
        except Exception as error:
            reason = str(error).lower()
            st.error("Too many tries. Please wait a few minutes." if "rate" in reason else
                     "This email is already registered. Sign in on the main page instead." if "already" in reason
                     else "We couldn't create your account. Please check your details and try again.")
            return
        if result.user and not (result.user.identities or []):
            st.error("This email is already registered. Sign in on the main page instead.")
            return
        when = (f"{pick:%A %-d %B} at {pick:%-I:%M %p}") if pick else ""
        if result.session and result.user:              # no email confirmation needed: straight in
            st.session_state.auth_user = {"id": str(result.user.id), "email": result.user.email}
            st.session_state.user_profile = {"full_name": full, "business_name": gym.strip()}
            st.query_params.clear()
            st.rerun()
        st.session_state["pending_confirm_email"] = email.strip()
        st.session_state["start_done"] = {"first": full.split()[0], "when": when}
        st.rerun()


def _style():
    gw._md("""<style>
@import url('https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500;600;700&display=swap');
html body .stApp label, html body .stApp label p, html body .stApp input, html body .stApp textarea,
html body .stApp [data-baseweb="select"] div, html body .stApp button p, html body .stApp [data-testid="stCaptionContainer"],
html body .stApp .st-sub, html body .stApp .st-eyebrow, html body .stApp .st-sec { font-family:'Instrument Sans',sans-serif !important; }
.st-sec.st-first{border-top:0;padding-top:0;margin-top:4px}
.st-eyebrow{color:var(--gp-muted,#8A96AB);font-size:14px;margin:22px 0 6px}
.st-title{font-family:'Instrument Sans',sans-serif;font-weight:500;letter-spacing:-0.035em;font-size:clamp(32px,5vw,46px);
 line-height:1.06;color:var(--gp-text,#F4F6FA)}
.st-when{margin-top:10px;font-size:17px;color:#B7F34A;font-weight:600}
.st-sub{margin:12px 0 8px;color:var(--gp-muted,#AAB4C3);font-size:15px;line-height:1.6;max-width:560px}
.st-sec{margin:22px 0 2px;padding-top:14px;border-top:1px solid var(--gp-line,rgba(255,255,255,.08));
 font-weight:600;font-size:15px;color:var(--gp-text,#E6EAF0)}
html body .stApp [data-testid="stBaseLinkButton-primary"], html body .stApp [data-testid="stBaseLinkButton-primary"] *{
 color:#0B1220 !important;font-weight:700 !important}
</style>""")
