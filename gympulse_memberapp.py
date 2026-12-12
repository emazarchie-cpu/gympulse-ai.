"""GymPulse AI · Member app extras: door pass on the phone, freeze it yourself, "How was your workout?",
class waitlists, and Add to calendar (sql/phase68_member_app.sql).

Door pass on the phone
  The rotating door code is made in the member's browser every 30 seconds (JavaScript, no server round trip),
  so it keeps working when the signal drops inside the gym, as long as the app was opened with signal.
  The phone holds only the member's own key, HMAC(device_key, "P" + member code); the gym's door key never
  leaves the server. door_check accepts these "P" codes (sql/phase68).

Freeze it yourself
  Owners set the yearly allowance (Grow → Freeze). Members pick a start date and length in their app; the
  freeze is saved, their plan end moves forward by those days, and the gym gets a message in the Inbox.

"How was your workout?"
  After a visit today, one tap from 1 to 5 (and an optional note). A 1 or 2 shows on the owner's Dashboard
  straight away, so the gym can fix it before the member quits.
"""
import hashlib
import hmac
import json
import os
from datetime import date, timedelta
from urllib.parse import quote, urlencode

import pandas as pd
import streamlit as st

import gympulse_workspaces as gw

_QR_JS = None


def _qr_js():
    global _QR_JS
    if _QR_JS is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "js", "qrcode.js")
        try:
            with open(path, encoding="utf-8") as f:
                _QR_JS = f.read()
        except OSError:
            _QR_JS = ""
    return _QR_JS


# ------------------------------------------------------------------ 1 · door pass made on the phone
def member_key(member_id, device_key):
    """The member's own signing key: knowing it lets you make only this member's codes."""
    return hmac.new(str(device_key).encode(), ("P" + gw.member_code(member_id)).encode(), hashlib.sha256).hexdigest()


def phone_code(member_id, device_key, at):
    """The same code the phone makes (for tests and the desk): P + member code + window + 6-hex signature."""
    mem = gw.member_code(member_id)
    win = f"{int(at // 30):08d}"
    sig = hmac.new(member_key(member_id, device_key).encode(), (mem + win).encode(), hashlib.sha256).hexdigest()
    return f"P{mem}{win}{sig[:6].upper()}"


def render_phone_pass(m, device_key):
    """The live door QR, made in the browser: keeps changing with no signal."""
    import streamlit.components.v1 as components
    mem = gw.member_code(m["id"])
    cfg = json.dumps({"k": member_key(m["id"], device_key), "m": mem})
    html = """<!doctype html><html><head><meta charset="utf-8"><style>
body{margin:0;font-family:'Instrument Sans',system-ui,sans-serif;background:transparent;color:#F4F7FB}
.c{display:flex;gap:14px;align-items:center;justify-content:space-between;background:#10172A;
  border:1px solid rgba(255,255,255,.08);border-radius:16px;padding:14px 16px}
.t b{display:block;font-size:16px;font-weight:600} .t span{display:block;color:#93A1B8;font-size:13px;margin-top:4px;line-height:1.4}
.code{font-variant-numeric:tabular-nums;color:#B7F34A;font-weight:600;font-size:13px;margin-top:8px;letter-spacing:.5px}
.q{background:#fff;border-radius:12px;padding:6px;width:184px;height:184px;flex:none}
.q img,.q svg{width:100%;height:100%;display:block}
.bar{height:3px;background:rgba(255,255,255,.1);border-radius:2px;margin-top:10px;overflow:hidden}
.bar i{display:block;height:100%;background:#B7F34A;width:100%}
</style></head><body><div class="c"><div class="t"><b>Door access credential</b>
<span>Show this live credential at your gym's connected QR Door Station. It changes every 30 seconds and works with no signal.</span>
<div class="code" id="cd">MEMBER</div><div class="bar"><i id="br"></i></div></div><div class="q" id="q"></div></div>
<script>QRJS</script><script>
const C = CFG; const enc = new TextEncoder();
document.getElementById('cd').textContent = C.m;
let keyP = crypto.subtle.importKey('raw', enc.encode(C.k), {name:'HMAC', hash:'SHA-256'}, false, ['sign']);
let last = '';
async function tick(){
  const now = Date.now()/1000, w = Math.floor(now/30), win = String(w).padStart(8,'0');
  document.getElementById('br').style.width = (100 - ((now % 30)/30)*100) + '%';
  if (win === last) return; last = win;
  const sig = await crypto.subtle.sign('HMAC', await keyP, enc.encode(C.m + win));
  const hex = Array.from(new Uint8Array(sig)).map(b=>b.toString(16).padStart(2,'0')).join('').slice(0,6).toUpperCase();
  const qr = qrcode(0, 'M'); qr.addData('P' + C.m + win + hex); qr.make();
  document.getElementById('q').innerHTML = qr.createSvgTag({cellSize:4, margin:3, scalable:true});
}
tick(); setInterval(tick, 500);
</script></body></html>""".replace("QRJS", _qr_js()).replace("CFG", cfg)
    components.html(html, height=236)


# ------------------------------------------------------------------ 2 · freeze it yourself
def freeze_rules(prof):
    r = dict((dict((prof or {}).get("settings") or {})).get("self_freeze") or {})
    return {"on": r.get("on", True) is not False, "max_days": int(r.get("max_days") or 30)}


def freeze_days_used(sc, member_id, year):
    try:
        rows = (sc.table("member_freezes").select("starts_on, ends_on, status").eq("member_id", member_id)
                .gte("starts_on", f"{year}-01-01").lte("starts_on", f"{year}-12-31").execute().data or [])
    except Exception:
        return 0
    return sum((date.fromisoformat(r["ends_on"]) - date.fromisoformat(r["starts_on"])).days + 1
               for r in rows if r.get("status") != "cancelled")


def render_self_freeze(sc, m, prof, gym_name):
    import gympulse_grow as gg
    rules = freeze_rules(prof)
    if not rules["on"]:
        return
    today = gw.today_local()
    end = pd.to_datetime(m.get("membership_end"), errors="coerce")
    end = None if pd.isna(end) else end.date()
    if not end or end < today:
        return
    left = max(0, rules["max_days"] - freeze_days_used(sc, m["id"], today.year))
    with st.expander("Freeze my membership", icon=":material/pause_circle:"):
        if left < 7:
            st.caption(f"You've used your freeze days for {today.year}. Message the gym if you need more time.")
            return
        st.caption(f"Travelling, unwell or busy? Pause your plan and keep every day you paid for: your plan end "
                   f"moves forward by the days you freeze. You have {left} freeze days left this year.")
        c1, c2 = st.columns(2)
        start = c1.date_input("From", today + timedelta(days=1), min_value=today, max_value=today + timedelta(days=60),
                              key="sf_start")
        weeks = [w for w in (1, 2, 3, 4) if w * 7 <= left]
        n = c2.selectbox("For", weeks, format_func=lambda w: f"{w} week{'s' if w > 1 else ''}", key="sf_len")
        reason = st.selectbox("Why", gg.FREEZE_REASONS, key="sf_reason")
        stop = start + timedelta(days=n * 7 - 1)
        st.caption(f"Frozen {start:%a %-d %b} to {stop:%a %-d %b}. Your plan will then end on "
                   f"{end + timedelta(days=n * 7):%-d %B %Y}.")
        if st.button("Freeze my membership", type="primary", use_container_width=True, key="sf_go"):
            ok = gg.create_freeze(sc, m["gym_id"], {**m, "end": end}, start, stop, reason, extend=True)
            if ok:
                try:
                    sc.table("messages").insert({"gym_id": m["gym_id"], "member_id": m["id"], "channel": "portal",
                                                 "direction": "in", "status": "received", "is_read": False,
                                                 "body": f"I've frozen my membership from {start:%-d %b} to "
                                                         f"{stop:%-d %b} ({reason.lower()})."}).execute()
                except Exception:
                    pass
                try:
                    import gympulse_qcache as qc
                    qc.clear("members")
                except Exception:
                    pass
                st.session_state["mp_flash"] = (f"Done. Your membership is frozen from {start:%-d %b} to "
                                                f"{stop:%-d %b}, and {gym_name} has been told.")
                st.rerun()
            st.error("We couldn't freeze it just now. Please message the gym.")


# ------------------------------------------------------------------ 3 · how was your workout?
def render_rating(sc, m, visit_days):
    today = gw.today_local()
    if today not in visit_days:
        return
    try:
        done = (sc.table("workout_ratings").select("id").eq("member_id", m["id"]).eq("day", today.isoformat())
                .limit(1).execute().data or [])
    except Exception:
        return
    if done or st.session_state.get("wr_done") == today.isoformat():
        return
    gw._md('<div class="mp2-cap">How was your workout today?</div>')
    pick = st.segmented_control("Your rating", [1, 2, 3, 4, 5], key="wr_seg", label_visibility="collapsed",
                                format_func=lambda n: f"{n}")
    if pick:
        st.session_state["wr_pick"] = pick
    pick = st.session_state.get("wr_pick")
    if not pick:
        st.caption("1 is poor, 5 is great. Only the gym sees it.")
        return
    note = ""
    if pick <= 3:
        note = st.text_input("What could have been better? (optional)", key="wr_note", max_chars=300)
    if st.button("Send", type="primary", key="wr_send", use_container_width=True):
        try:
            sc.table("workout_ratings").upsert({"gym_id": m["gym_id"], "member_id": m["id"], "day": today.isoformat(),
                                                "score": int(pick), "comment": note.strip() or None},
                                               on_conflict="member_id,day").execute()
        except Exception:
            pass
        st.session_state["wr_done"] = today.isoformat()
        st.session_state.pop("wr_pick", None)
        st.session_state["mp_flash"] = "Thanks. The gym reads every answer."
        st.rerun()


def render_low_ratings(supabase, gym_id):
    """Owner's Dashboard: ratings of 1 or 2 in the last 7 days."""
    since = (gw.today_local() - timedelta(days=7)).isoformat()
    try:
        rows = (supabase.table("workout_ratings").select("member_id, day, score, comment").eq("gym_id", gym_id)
                .lte("score", 2).gte("day", since).order("day", desc=True).limit(20).execute().data or [])
    except Exception:
        return
    if not rows:
        return
    try:
        ms = supabase.table("members").select("id, full_name").in_("id", [r["member_id"] for r in rows]).execute().data
        names = {x["id"]: x["full_name"] for x in ms or []}
    except Exception:
        names = {}
    with st.container(border=True, key="low_ratings"):
        st.markdown(f"**{len(rows)} poor workout rating{'s' if len(rows) != 1 else ''} this week**")
        for r in rows:
            nm = gw._text(names.get(r["member_id"]), "A member")
            c1, c2 = st.columns([4, 1.2], vertical_alignment="center")
            c1.markdown(f"**{gw._esc(nm)}** rated {r['score']} of 5 on {date.fromisoformat(r['day']):%a %-d %b}"
                        + (f": \"{gw._esc(r['comment'])}\"" if r.get("comment") else ""))
            if c2.button("Open", key=f"lr_{r['member_id']}_{r['day']}", use_container_width=True):
                gw.open_profile(r["member_id"], back_page="Dashboard")
                st.rerun()
        st.caption("Call them today. Fixing what went wrong now is how you keep them.")


# ------------------------------------------------------------------ 4 · classes: waitlist and calendar
def calendar_link(c, gym_name):
    start = pd.Timestamp(c["_start"]).tz_localize(gw.APP_TZ).tz_convert("UTC")
    end = start + pd.Timedelta(minutes=60)
    q = {"action": "TEMPLATE", "text": f"{c.get('name') or 'Class'} at {gym_name}",
         "dates": f"{start:%Y%m%dT%H%M%SZ}/{end:%Y%m%dT%H%M%SZ}", "details": "Booked in your GymPulse member app."}
    return "https://calendar.google.com/calendar/render?" + urlencode(q, quote_via=quote)


def promote_waitlist(sc, gym_id, class_id, class_name, when):
    """Someone cancelled: the first person waiting gets the place and a message."""
    try:
        cap = (sc.table("classes").select("capacity").eq("id", class_id).limit(1).execute().data or [{}])[0].get("capacity")
        rows = (sc.table("class_bookings").select("id, member_id, waitlist, created_at").eq("gym_id", gym_id)
                .eq("class_id", str(class_id)).order("created_at").execute().data or [])
    except Exception:
        return
    booked = [r for r in rows if not r.get("waitlist")]
    waiting = [r for r in rows if r.get("waitlist")]
    if not waiting or (cap and len(booked) >= int(cap)):
        return
    nxt = waiting[0]
    sc.table("class_bookings").update({"waitlist": False}).eq("id", nxt["id"]).execute()
    text = (f"Good news: a place opened up in {class_name} on {when:%a %-d %b at %H:%M}, and it's yours. "
            "If you can't make it, cancel in your member app so the next person can go.")
    try:
        sc.table("messages").insert({"gym_id": gym_id, "member_id": nxt["member_id"], "channel": "portal",
                                     "direction": "out", "status": "sent", "is_read": True, "body": text}).execute()
    except Exception:
        pass


# ------------------------------------------------------------------ "You're checked in" on the member's phone
def watch_checkin(m, gym_name):
    """While the app is open, notify the member when an entry is recorded by a connected door device."""
    import gympulse_admin as gadm
    raw = gadm.service_client()
    if raw is None:
        return
    key = f"ck_seen_{m['id']}"

    @st.fragment(run_every=5)
    def _poll():
        try:
            row = (raw.table("checkins").select("id, checked_in_at").eq("member_id", m["id"])
                   .order("checked_in_at", desc=True).limit(1).execute().data or [None])[0]
        except Exception:
            return
        if not row:
            return
        if key not in st.session_state:                    # first look: remember, don't announce old visits
            st.session_state[key] = row["id"]
            return
        if row["id"] != st.session_state[key]:
            st.session_state[key] = row["id"]
            at = pd.to_datetime(row["checked_in_at"], utc=True).tz_convert(gw.APP_TZ)
            first = (gw._text(m.get("full_name")).split() or [""])[0]
            st.toast(f"You're checked in at {gym_name}, {first}. {at:%-I:%M%p}. Have a good session!".replace("AM", "am")
                     .replace("PM", "pm"), icon=":material/check_circle:")
    _poll()
