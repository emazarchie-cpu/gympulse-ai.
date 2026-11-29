"""GymPulse AI · Weekly timetable: classes that repeat, a public timetable link, and a poster
(sql/phase69_weekly_timetable.sql).

  * Weekly classes: set up "HIIT, Mon and Wed, 8:00-9:00am, 12 places" once (class_series). GymPulse fills in
    the real classes for the next 3 weeks by itself, so members can always book ahead.
  * Public timetable: usegympulseai.com/?timetable=<gym code>. No login. Members book in their member app;
    visitors are invited for a free visit.
  * Poster: a phone-sized picture of the week in the gym's colour, with a "Scan to book" QR code, for the wall,
    WhatsApp groups and Instagram. It's made fresh each time, so it always matches the timetable.
"""
import io
import os
from datetime import date, datetime, time, timedelta
from urllib.parse import quote

import pandas as pd
import streamlit as st

import gympulse_workspaces as gw

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
WEEKS_AHEAD = 3


def _clock(t):
    h, m = t.hour, t.minute
    return f"{h % 12 or 12}{':%02d' % m if m else ''}{'am' if h < 12 else 'pm'}"


def time_range(start, minutes):
    end = (datetime.combine(date.today(), start) + timedelta(minutes=int(minutes or 60))).time()
    a, b = _clock(start), _clock(end)
    if a[-2:] == b[-2:]:                                 # 8-9am, not 8am-9am
        a = a[:-2]
    return f"{a}–{b}"


def timetable_url(code):
    return f"{gw.APP_URL}/?timetable={quote(str(code))}"


# ------------------------------------------------------------------ data
def load_series(client, gym_id):
    try:
        return (client.table("class_series").select("*").eq("gym_id", gym_id).eq("active", True)
                .order("start_time").execute().data or [])
    except Exception:
        return None


def ensure_classes(client, gym_id, force=False):
    """Fill in the next 3 weeks of classes from the weekly timetable (at most every 10 minutes per session)."""
    key = ("tt_filled", gym_id)
    if not force and st.session_state.get(key, 0) > datetime.now().timestamp() - 600:
        return 0
    st.session_state[key] = datetime.now().timestamp()
    series = load_series(client, gym_id) or []
    if not series:
        return 0
    today = gw.today_local()
    end = today + timedelta(days=7 * WEEKS_AHEAD)
    try:
        have = (client.table("classes").select("series_id, starts_at").eq("gym_id", gym_id)
                .in_("series_id", [s["id"] for s in series])
                .gte("starts_at", datetime.combine(today, time.min).replace(tzinfo=gw.APP_TZ).isoformat())
                .execute().data or [])
    except Exception:
        return 0
    seen = {(h["series_id"], pd.Timestamp(h["starts_at"]).tz_convert(gw.APP_TZ).strftime("%Y-%m-%d %H:%M"))
            for h in have}
    rows, now = [], datetime.now(gw.APP_TZ)
    d = today
    while d <= end:
        for s in series:
            if d.weekday() not in (s.get("days") or []):
                continue
            st_ = time.fromisoformat(str(s["start_time"])[:8])
            at = datetime.combine(d, st_).replace(tzinfo=gw.APP_TZ)
            if at <= now or (s["id"], at.strftime("%Y-%m-%d %H:%M")) in seen:
                continue
            rows.append({"gym_id": gym_id, "name": s["name"], "starts_at": at.isoformat(), "series_id": s["id"],
                         "minutes": s.get("minutes") or 60, "capacity": s.get("capacity"), "note": s.get("note")})
        d += timedelta(days=1)
    if rows:
        try:
            client.table("classes").insert(rows).execute()
        except Exception:
            for r in rows:                                   # one clash shouldn't stop the rest
                try:
                    client.table("classes").insert(r).execute()
                except Exception:
                    pass
        try:
            gw.bump_data_version(gym_id)
        except Exception:
            pass
    return len(rows)


def stop_series(client, gym_id, sid):
    """Stop a weekly class: no more are added, and its future classes are removed."""
    client.table("class_series").update({"active": False}).eq("id", sid).eq("gym_id", gym_id).execute()
    fut = (client.table("classes").select("id").eq("series_id", sid)
           .gte("starts_at", datetime.now(gw.APP_TZ).isoformat()).execute().data or [])
    ids = [str(r["id"]) for r in fut]
    if ids:
        try:
            client.table("class_bookings").delete().in_("class_id", ids).execute()
        except Exception:
            pass
        client.table("classes").delete().in_("id", ids).execute()


def week(client, gym_id, start=None):
    """{date: [class rows]} for the 7 days from `start` (today), in time order, with _start and _end."""
    start = start or gw.today_local()
    out = {start + timedelta(days=i): [] for i in range(7)}
    for c in gw._fetch_classes(client, gym_id):
        d = c["_start"].date()
        if d in out:
            c["_end"] = c["_start"] + timedelta(minutes=int(c.get("minutes") or 60))
            out[d].append(c)
    return out


# ------------------------------------------------------------------ the poster
def poster_png(gym, accent, days, url):
    """A 1080 x 1920 picture of the week: one row per class, and a Scan to book QR code."""
    from PIL import Image, ImageDraw, ImageFont
    import qrcode
    W, H = 1080, 1920
    bg, text, muted, line = (11, 16, 32), (244, 247, 251), (147, 161, 184), (38, 48, 72)
    try:
        acc = tuple(int(accent.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        acc = (183, 243, 74)
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "fonts")

    def font(bold, size):
        try:
            return ImageFont.truetype(os.path.join(base, "InstrumentSans-Bold.ttf" if bold else
                                                   "InstrumentSans-Regular.ttf"), size)
        except Exception:
            return ImageFont.load_default()
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    x = 80
    d.text((x, 96), (gym or "Your gym")[:32], font=font(False, 40), fill=muted)
    d.text((x, 150), "Class timetable", font=font(True, 96), fill=text)
    first = min(days) if days else gw.today_local()
    d.text((x, 270), f"Week of {first:%-d %B}", font=font(False, 36), fill=muted)
    y = 360
    rows = [(dd, c) for dd in sorted(days) for c in days[dd]]
    n = max(1, len(rows))
    nd = len([dd for dd in days if days[dd]])
    row_h = max(30, min(64, int((1190 - nd * 26) / (n + nd * 0.95))))   # the whole week always fits
    f_day, f_t, f_n, f_note = font(True, int(row_h * 0.62)), font(False, int(row_h * 0.5)), \
        font(True, int(row_h * 0.52)), font(False, int(row_h * 0.4))
    for dd in sorted(days):
        if not days[dd]:
            continue
        d.line((x, y, W - x, y), fill=line, width=2)
        y += 18
        d.text((x, y), DAYS[dd.weekday()], font=f_day, fill=acc)
        y += int(row_h * 0.95)
        for c in days[dd]:
            d.text((x, y), time_range(c["_start"].time(), c.get("minutes") or 60), font=f_t, fill=muted)
            nx = x + 330
            d.text((nx, y), str(c.get("name") or "Class")[:26], font=f_n, fill=text)
            if c.get("note"):
                w = d.textlength(str(c.get("name") or "Class")[:26], font=f_n)
                d.text((nx + w + 18, y + int(row_h * 0.1)), str(c["note"])[:28], font=f_note, fill=muted)
            y += row_h
        y += 8
    qr = qrcode.QRCode(border=1, box_size=8)
    qr.add_data(url)
    qr.make(fit=True)
    q = qr.make_image(fill_color="black", back_color="white").convert("RGB").resize((240, 240))
    im.paste(q, (W - x - 240, H - 300))
    d.text((x, H - 270), "Scan to book", font=font(True, 56), fill=text)
    d.text((x, H - 195), "Book in your member app.", font=font(False, 34), fill=muted)
    d.text((x, H - 150), "New here? Come for a free visit.", font=font(False, 34), fill=muted)
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()


# ------------------------------------------------------------------ staff: Check-in -> Classes
def render_staff(supabase, gym_id):
    series = load_series(supabase, gym_id)
    if series is None:
        st.info("The weekly timetable needs a one-time database update: sql/phase69_weekly_timetable.sql.")
        return
    ensure_classes(supabase, gym_id)
    st.markdown('<div class="section-label">Weekly timetable</div>', unsafe_allow_html=True)
    st.caption("Set each class up once. GymPulse adds it to the timetable every week, 3 weeks ahead, so members "
               "can always book.")
    by_day = {i: [] for i in range(7)}
    for s in series:
        for dd in s.get("days") or []:
            by_day[int(dd)].append(s)
    for i in range(7):
        if not by_day[i]:
            continue
        st.markdown(f"**{DAYS[i]}**")
        for s in sorted(by_day[i], key=lambda x: str(x["start_time"])):
            c1, c2 = st.columns([5, 1], vertical_alignment="center")
            t = time.fromisoformat(str(s["start_time"])[:8])
            c1.markdown(f"{time_range(t, s.get('minutes'))} · **{gw._esc(s['name'])}**"
                        + (f" · {gw._esc(s['note'])}" if s.get("note") else "")
                        + (f" · {s['capacity']} places" if s.get("capacity") else ""), unsafe_allow_html=True)
            if c2.button("Stop", key=f"tt_stop_{s['id']}_{i}", type="tertiary", use_container_width=True,
                         help="Stops this class on every day it runs, and removes its future classes."):
                stop_series(supabase, gym_id, s["id"])
                st.session_state["ck_flash"] = f"{s['name']} stopped."
                st.rerun()
    with st.expander("Add a weekly class", expanded=not series, icon=":material/event_repeat:"):
        with st.form("tt_add", clear_on_submit=True):
            name = st.text_input("Class name", placeholder="e.g. HIIT")
            days = st.multiselect("Days", list(range(7)), format_func=lambda i: DAYS[i], placeholder="Choose the days")
            c1, c2 = st.columns(2)
            start = c1.time_input("Starts", value=time(8, 0), step=900)
            end = c2.time_input("Ends", value=time(9, 0), step=900)
            c3, c4 = st.columns(2)
            cap = c3.number_input("Places (0 = no limit)", 0, 500, 0, 1)
            note = c4.text_input("Note (optional)", placeholder="e.g. Ladies only, Paid class", max_chars=40)
            go = st.form_submit_button("Add to the timetable", type="primary", use_container_width=True)
        if go:
            mins = int((datetime.combine(date.today(), end) - datetime.combine(date.today(), start)).total_seconds() // 60)
            if not name.strip() or not days:
                st.error("Give the class a name and choose at least one day.")
            elif mins < 10:
                st.error("The end time must be after the start time.")
            else:
                supabase.table("class_series").insert({
                    "gym_id": gym_id, "name": name.strip()[:60], "days": sorted(int(x) for x in days),
                    "start_time": start.strftime("%H:%M"), "minutes": mins, "capacity": int(cap) or None,
                    "note": note.strip() or None}).execute()
                ensure_classes(supabase, gym_id, force=True)
                st.session_state["ck_flash"] = (f"{name.strip()} added: every {', '.join(DAYS[i] for i in sorted(days))}, "
                                                f"{time_range(start, mins)}. Members can book it now.")
                st.rerun()

    # share: link and poster
    try:
        code = (supabase.table("gyms").select("join_code").eq("id", gym_id).limit(1).execute().data
                or [{}])[0].get("join_code")
    except Exception:
        code = None
    if not code:
        return
    url = timetable_url(code)
    st.markdown('<div class="section-label">Share the timetable</div>', unsafe_allow_html=True)
    st.caption("One link and one poster, always up to date. Members book from it; visitors are invited for a free "
               "visit.")
    st.code(url, language=None)
    c1, c2 = st.columns(2)
    c1.link_button("Open the timetable", url, use_container_width=True)
    prof = st.session_state.get("user_profile") or {}
    try:
        import gympulse_campaigns as gcamp
        accent = gcamp.brand(prof)["color"]
    except Exception:
        accent = "#B7F34A"
    gym = gw._text(prof.get("business_name"), "Your gym")
    png = poster_png(gym, accent, week(supabase, gym_id), url)
    c2.download_button("Download the poster", png, "class-timetable.png", "image/png", use_container_width=True,
                       icon=":material/download:")
    st.caption("Print it for the wall, or post it on WhatsApp and Instagram. Download it again after changes.")


# ------------------------------------------------------------------ the public page (?timetable=<code>)
def render_public(code):
    import gympulse_booking as gb
    import gympulse_memberpay as gmp
    import gympulse_shopqr as gsq
    import gympulse_portal as gp
    gb._header()
    col = gw.center("timetable", 620)
    with col:
        sc = gmp._service()
        g, settings = gsq._gym(sc, code) if sc else (None, {})
        if not g:
            gw._md('<div class="bk-title">Timetable not found</div>'
                   '<div class="bk-sub">Ask the gym for their timetable link.</div>')
            return
        ensure_classes(sc, g["id"])
        gym = g.get("business_name") or "The gym"
        days = week(sc, g["id"])
        gw._md(f'<div class="bk-sub">{gw._esc(gym)}</div><div class="bk-title">Class timetable</div>')
        now = datetime.now(gw.APP_TZ).replace(tzinfo=None)
        any_cls = False
        for dd in sorted(days):
            cls = [c for c in days[dd] if c["_end"] > now]
            if not cls:
                continue
            any_cls = True
            label = "Today" if dd == gw.today_local() else "Tomorrow" if dd == gw.today_local() + timedelta(days=1) \
                else f"{DAYS[dd.weekday()]} {dd.day}"
            st.markdown(f"**{label}**")
            for c in cls:
                st.markdown(f"<div style='display:flex;gap:14px;padding:8px 0;border-bottom:1px solid "
                            f"rgba(255,255,255,.07)'><span style='min-width:104px;color:#93A1B8;"
                            f"font-variant-numeric:tabular-nums'>{time_range(c['_start'].time(), c.get('minutes'))}"
                            f"</span><span><b>{gw._esc(c.get('name') or 'Class')}</b>"
                            + (f" <span style='color:#93A1B8'>· {gw._esc(c['note'])}</span>" if c.get("note") else "")
                            + "</span></div>", unsafe_allow_html=True)
        if not any_cls:
            st.caption("No classes on the timetable this week yet.")
        st.write("")
        c1, c2 = st.columns(2)
        c1.link_button("Book in the member app", gp.login_url(), type="primary", use_container_width=True)
        phone = gw.whatsapp_digits(settings.get("biz_phone") or "")
        if phone:
            c2.link_button("Come for a free visit", f"https://wa.me/{phone}?text="
                           + quote(f"Hi {gym}, I saw your class timetable and I'd like to come for a free visit."),
                           use_container_width=True)
        st.caption("Members: sign in with your email to book. Classes fill up, so book early.")
