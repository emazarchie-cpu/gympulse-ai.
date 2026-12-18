"""GymPulse AI · Autopilot: today's member messages go out by themselves, and the owner always knows.

Before, staff sent outreach in bulk by hand in three places (Action Centre "Start plays for all" and "Send all",
the bring-back offers "Send all by email", and the morning brief's "Today's messages"). Now there is one list,
built every morning, and one daily send at about 10am (scripts/run_autopilot.py, .github/workflows/autopilot.yml):

    * the people in the morning brief: quietly slipping, new members falling behind, members the Risk Radar flags
    * plays on the board that haven't been sent yet
    * bring-back offers due today (when the gym switched on automatic offers)

How it goes out is the owner's choice (Settings in the Action Centre, saved in profile settings["autopilot"]):
    * "approve" (default): the 7am brief lists what's ready. Nothing goes until the owner taps Approve.
    * "auto": it goes at 10am by itself; the brief says what will go, and the owner can pause today.
    * "off": nothing automatic. The list is still there to review and send.

One message per member: anyone who got an automatic message in the last 3 days, a play contact or a bring-back
offer in the last 7 days is left out, so features never double up on the same person.
The day's approval, edits, skips and the result are kept in profile settings["autopilot_day"].
"""
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

import gympulse_workspaces as gw

MODES = {"approve": "Approve first", "auto": "Send and tell me", "off": "Off"}
DEFAULTS = {"mode": "approve", "hour": 10}
SEND_HOURS = (9, 10, 11, 12, 13, 14, 15, 16, 17)
QUIET_AUTO_DAYS = 3        # an automatic message in this many days: leave them out today
QUIET_CONTACT_DAYS = 7     # a play contact or a bring-back offer in this many days: leave them out today
DAILY_CAP = 40


def cfg(profile):
    c = dict(dict((profile or {}).get("settings") or {}).get("autopilot") or {})
    mode = c.get("mode") if c.get("mode") in MODES else DEFAULTS["mode"]
    try:
        hour = int(c.get("hour", DEFAULTS["hour"]))
    except (TypeError, ValueError):
        hour = DEFAULTS["hour"]
    return {"mode": mode, "hour": hour if hour in SEND_HOURS else DEFAULTS["hour"]}


def day_state(profile, today=None):
    """Today's approval, skips, edits and result. A new day starts empty."""
    today = (today or gw.today_local()).isoformat()
    d = dict(dict((profile or {}).get("settings") or {}).get("autopilot_day") or {})
    if d.get("date") != today:
        return {"date": today, "approved": False, "paused": False, "skip": [], "edits": {}, "sent": None}
    d.setdefault("skip", [])
    d.setdefault("edits", {})
    d.setdefault("sent", None)
    return d


def will_send(c, d):
    """Whether today's list goes out at the send hour."""
    if c["mode"] == "off" or d.get("paused") or d.get("sent"):
        return False
    return c["mode"] == "auto" or bool(d.get("approved"))


def hour_label(h):
    return f"{h % 12 or 12}{'am' if h < 12 else 'pm'}"


# ------------------------------------------------------------------ the list
def recently_contacted(sc, gym_id, today=None):
    """Members who already heard from the gym lately, by any feature."""
    today = today or gw.today_local()
    now = datetime.now(timezone.utc)
    out = set()
    try:
        since = (now - timedelta(days=QUIET_AUTO_DAYS)).isoformat()
        out |= {r["member_id"] for r in sc.table("auto_messages").select("member_id").eq("gym_id", gym_id)
                .gte("sent_at", since).execute().data or [] if r.get("member_id")}
    except Exception:
        pass
    try:
        since = (now - timedelta(days=QUIET_CONTACT_DAYS)).isoformat()
        out |= {r["member_id"] for r in sc.table("retention_actions").select("member_id").eq("gym_id", gym_id)
                .gte("contacted_at", since).execute().data or [] if r.get("member_id")}
    except Exception:
        pass
    try:
        since = (today - timedelta(days=QUIET_CONTACT_DAYS)).isoformat()
        out |= {r["member_id"] for r in sc.table("offer_ladder").select("member_id").eq("gym_id", gym_id)
                .gte("last_sent", since).execute().data or [] if r.get("member_id")}
    except Exception:
        pass
    return out


def _unsent_plays(sc, gym_id, have):
    """Plays on the board nobody has sent yet, written as the board would write them."""
    import gympulse_bulk as gb
    out = []
    try:
        actions = gw.load_actions(sc, gym_id)
        plays = [a for a in gb.pending(actions) if a["member_id"] not in have]
        if not plays:
            return out
        members = gb._members(sc, gym_id)
        ctx = gw._biz_ctx()
        for a in plays:
            m = members.get(a["member_id"])
            if not m:
                continue
            details = a.get("details") if isinstance(a.get("details"), dict) else None
            out.append({"member_id": m["id"], "name": gw._text(m.get("full_name")), "email": gw._text(m.get("email")),
                        "phone": gw._text(m.get("phone")), "why": f"On the board: {a['action_type']}",
                        "subject": f"A message from {ctx['biz']}",
                        "body": gw.play_message(a["action_type"], m["_ctx"], None, ctx, details),
                        "play_id": a["id"], "play": a["action_type"], "end": m.get("end")})
    except Exception:
        pass
    return out


def todays(sc, gym_id, owner="", gym="", b=None, today=None):
    """Today's messages: [{member_id, name, email, phone, why, subject, body, play_id?}] with nobody twice."""
    import gympulse_brief as gbrief
    b = b if b is not None else gbrief.build(sc, gym_id)
    quiet = recently_contacted(sc, gym_id, today)
    items, seen = [], set(quiet)
    for d in gbrief.drafts(sc, gym_id, b, owner, gym):
        if d["member_id"] in seen:
            continue
        seen.add(d["member_id"])
        items.append(d)
    for d in _unsent_plays(sc, gym_id, seen):
        seen.add(d["member_id"])
        items.append(d)
    return items[:DAILY_CAP]


def offers_today(sc, gym_id, profile):
    """How many bring-back offers go with today's messages (0 when automatic offers are off)."""
    import gympulse_ladder as gl
    n = []
    try:
        gl.run_auto(sc, gym_id, profile, dry_run=True, log=n.append)
    except Exception:
        return 0
    return len(n)


# ------------------------------------------------------------------ sending
def _channel(sc, gym_id, d, wa):
    """WhatsApp when it's set up, allowed and there's room in the month's allowance, else email, else None."""
    import gympulse_campaigns as gcamp
    import gympulse_whatsapp as gwa
    if wa and gwa.to_digits(d.get("phone")) and d["member_id"] not in wa["opted"] and wa["left"] > 0:
        wa["left"] -= 1
        return "WhatsApp"
    if gcamp.ready() and gcamp.deliverable(d.get("email")):
        return "Email"
    return None


def _wa_room(sc, gym_id, ids):
    import gympulse_whatsapp as gwa
    try:
        wcfg = gwa.wa_settings()
        if wcfg["mode"] == "email" or not gwa.ready() or not gwa.allowed("missed", wcfg):
            return None
        import gympulse_billing as gbill
        allow = gbill.wa_allowance(sc, gym_id)
        used = gwa.month_usage(sc, gym_id)
        return {"opted": gwa.opt_outs(sc, gym_id, ids) if ids else set(),
                "left": int(allow["wa_promo"] - used["marketing"])}
    except Exception:
        return None


def _log_play(sc, gym_id, d, channel):
    """The member's play moves to Contacted (a play is added first if they had none), as the board would."""
    try:
        pid = d.get("play_id")
        play = d.get("play")
        if not pid:
            row = gw.open_action_for(sc, d["member_id"])
            if row:
                pid, play = row["id"], row.get("action_type")
            else:
                play = "Check-in message"
                res = sc.table("retention_actions").insert({
                    "gym_id": gym_id, "member_id": d["member_id"], "action_type": play,
                    "due_date": gw.today_local().isoformat(), "note": f"Autopilot: {d.get('why', '')}"[:300],
                }).execute()
                pid = (res.data or [{}])[0].get("id")
        if pid:
            gw.mark_contacted(sc, pid, channel, play=play)
    except Exception:
        pass


def send(sc, gym_id, items, profile=None, log=print, dry_run=False):
    """Send each message once. Returns {"whatsapp", "email", "call", "failed", "names"}."""
    import gympulse_campaigns as gcamp
    import gympulse_whatsapp as gwa
    out = {"whatsapp": 0, "email": 0, "call": 0, "failed": 0, "names": []}
    wa = _wa_room(sc, gym_id, [d["member_id"] for d in items])
    today = gw.today_local()
    for d in items:
        channel = _channel(sc, gym_id, d, wa)
        if channel is None:
            out["call"] += 1
            continue
        if dry_run:
            log(f"  would send {d['name']} by {channel}")
            out[channel.lower()] += 1
            continue
        ok, why = False, ""
        try:
            m = {"id": d["member_id"], "full_name": d["name"], "email": d.get("email"), "phone": d.get("phone")}
            if channel == "WhatsApp":
                end = d.get("end")
                renewing = d.get("play") == "Renewal offer" or "?pay=" in d.get("body", "")
                kind = "renewal" if renewing else "missed"
                ref = (f"end:{pd.Timestamp(end).date().isoformat()}" if renewing and end is not None and not pd.isna(end)
                       else f"autopilot:{today.isoformat()}")
                ok, why = gwa.send_member(sc, gym_id, m, kind, ref, d["subject"], d["body"], [], profile=profile)
                if not ok and gcamp.ready() and gcamp.deliverable(d.get("email")):
                    channel = "Email"
            if channel == "Email" and not ok:
                ok, why = gcamp.email_member(sc, gym_id, m, d["subject"], d["body"], profile=profile,
                                             category="marketing",
                                             idempotency_key=f"autopilot-{gym_id}-{d['member_id']}-{today.isoformat()}")
        except Exception as error:
            ok, why = False, str(error)
        if ok:
            out[channel.lower()] += 1
            out["names"].append(d["name"])
            _log_play(sc, gym_id, d, channel)
        else:
            out["failed"] += 1
            log(f"  {d['name']}: {str(why)[:120]}")
    return out


def result_line(r):
    """'Sent 6 (4 WhatsApp, 2 email). 1 to call.' from a send result."""
    if not r:
        return ""
    n = r.get("whatsapp", 0) + r.get("email", 0)
    parts = [f"{r['whatsapp']} WhatsApp" if r.get("whatsapp") else "", f"{r['email']} email" if r.get("email") else ""]
    line = (f"Sent {n} message{'s' if n != 1 else ''} ({', '.join(p for p in parts if p)})" if n
            else "No messages went by WhatsApp or email")
    if r.get("offers"):
        line += f", plus {r['offers']} bring-back offer{'s' if r['offers'] != 1 else ''}"
    line += "."
    if r.get("call"):
        line += f" {r['call']} to call (no WhatsApp or email we can use)."
    if r.get("failed"):
        line += f" {r['failed']} couldn't be sent."
    return line


def sent_at(r):
    """' at 10:07am' from a send result's time, or ''."""
    t = pd.to_datetime((r or {}).get("at"), errors="coerce", utc=True)
    if pd.isna(t):
        return ""
    t = t.tz_convert(gw.APP_TZ)
    return f" at {t.hour % 12 or 12}:{t.minute:02d}{'am' if t.hour < 12 else 'pm'}"


def _save_day(sc, profile, d):
    """Store today's state on the owner's profile (fresh settings first, so nothing else is overwritten)."""
    pid = (profile or {}).get("id")
    if not pid:
        return
    try:
        rows = sc.table("profiles").select("settings").eq("id", pid).limit(1).execute().data or []
        s = dict((rows[0].get("settings") if rows else None) or {})
    except Exception:
        s = dict((profile or {}).get("settings") or {})
    s["autopilot_day"] = d
    sc.table("profiles").update({"settings": s}).eq("id", pid).execute()
    profile["settings"] = s


def run(sc, dry_run=False, log=print, hour=None, statuses=None):
    """The daily send for every gym whose send hour has come. Returns (gyms sent, messages sent)."""
    import gympulse_admin as gadm
    import gympulse_billing as gbill
    import gympulse_ladder as gl
    hour = datetime.now(gw.APP_TZ).hour if hour is None else hour
    today = gw.today_local()
    locked = gbill.locked_gyms(sc)
    gyms = total = 0
    for entry in gadm.all_gyms(sc, fresh=True):
        gid, prof = entry["gym"]["id"], entry["profile"]
        if gid in locked or gadm._is_banned(entry) or (entry.get("email") or "").lower() == gadm.DEMO_EMAIL:
            continue
        c, d = cfg(prof), day_state(prof, today)
        if c["hour"] > hour or not will_send(c, d):
            continue
        try:
            with gadm.as_gym(entry):
                items = [{**x, "body": d["edits"].get(str(x["member_id"]), x["body"])}
                         for x in todays(sc, gid, entry["owner"], entry["name"], today=today)
                         if str(x["member_id"]) not in set(map(str, d["skip"]))]
                log(f"{entry['name']}: {len(items)} message(s), mode {c['mode']}" + (" (dry run)" if dry_run else ""))
                r = send(sc, gid, items, profile=prof, log=log, dry_run=dry_run)
                r["offers"] = gl.run_auto(sc, gid, prof, dry_run=dry_run, log=log, statuses=statuses)
            r.pop("names", None)
            total += r["whatsapp"] + r["email"] + r["offers"]
            gyms += 1
            log(f"  {result_line(r)}")
            if not dry_run:
                _save_day(sc, prof, {**d, "sent": {**r, "at": datetime.now(timezone.utc).isoformat()}})
        except Exception as error:
            log(f"{entry['name']}: failed: {str(error)[:200]}")
    return gyms, total


# ------------------------------------------------------------------ in the app
def brief_line(c, d, n, offers=0):
    """What the 7am brief says about today's send."""
    if c["mode"] == "off" or (n == 0 and offers == 0):
        return ""
    what = f"{n} message{'s' if n != 1 else ''}" + (f" and {offers} bring-back offer{'s' if offers != 1 else ''}"
                                                     if offers else "")
    at = hour_label(c["hour"])
    if d.get("sent"):
        return f"Today's messages: {result_line(d['sent'])}"
    if d.get("paused"):
        return f"Today's {what} are paused. Nothing goes unless you send them."
    if c["mode"] == "auto":
        return f"GymPulse will send {what} at {at}. Open the list to change one or pause today."
    if d.get("approved"):
        return f"You approved today's {what}. They go at {at}."
    return f"{what[0].upper() + what[1:]} {'is' if n + offers == 1 else 'are'} ready. Approve and GymPulse sends them at {at}."


def save_cfg(supabase, prof, patch):
    import gympulse_grow as gg
    c = {**cfg(prof), **patch}
    return gg._save_settings(supabase, prof.get("id"), {"autopilot": c}, "Saved.")


def set_day(supabase, prof, **changes):
    d = {**day_state(prof), **changes}
    try:
        _save_day(supabase, prof, d)
        st.session_state["user_profile"] = prof
    except Exception as error:
        st.error(f"Couldn't save that: {error}")
    return d


def status_text(c, d, n):
    """One line for the Action Centre and the Dashboard."""
    at = hour_label(c["hour"])
    if c["mode"] == "off":
        return "Automatic sending is off. Review today's messages to send them yourself."
    if d.get("sent"):
        return f"Today{sent_at(d['sent'])}: {result_line(d['sent'])}"
    if n == 0:
        return "Nobody needs a message today."
    who = f"{n} message{'s' if n != 1 else ''}"
    if d.get("paused"):
        return f"Today's {who} are paused."
    if c["mode"] == "auto":
        return f"{who[0].upper() + who[1:]} go out by themselves at {at}."
    if d.get("approved"):
        return f"Approved. {who[0].upper() + who[1:]} go out at {at}."
    return f"{who[0].upper() + who[1:]} ready. Nothing goes until you approve."


def render_status(supabase, gym_id, owner, gym, key="ap"):
    """The Autopilot line with the button that opens today's list (Action Centre and Dashboard)."""
    prof = st.session_state.get("user_profile") or {}
    c, d = cfg(prof), day_state(prof)
    items = _cached_items(supabase, gym_id, owner, gym)
    with st.container(border=True, key=f"{key}_bar"):
        a, b = st.columns([2.4, 1.2], vertical_alignment="center")
        gw._md(f'<div style="font-weight:700;font-size:16px">Today\'s messages</div>'
               f'<div class="why">{gw._esc(status_text(c, d, len(items)))}</div>', a)
        if b.button("Review" if (d.get("sent") or c["mode"] != "approve" or d.get("approved")) else "Review and approve",
                    key=f"{key}_open", type="primary" if c["mode"] == "approve" and not d.get("approved")
                    and not d.get("sent") and items else "secondary", use_container_width=True):
            review(supabase, gym_id, owner, gym)


def _cached_items(supabase, gym_id, owner, gym):
    cache = st.session_state.setdefault("_cache", {})
    k = ("autopilot_items", gym_id, gw.today_local().isoformat(), st.session_state.get("_dv"))
    if k not in cache:
        try:
            cache[k] = todays(supabase, gym_id, owner, gym)
        except Exception:
            cache[k] = []
    return cache[k]


def _cached_offers(supabase, gym_id, prof):
    cache = st.session_state.setdefault("_cache", {})
    k = ("autopilot_offers", gym_id, gw.today_local().isoformat(), st.session_state.get("_dv"))
    if k not in cache:
        cache[k] = offers_today(supabase, gym_id, prof)
    return cache[k]


@st.dialog("Today's messages", width="large")
def review(supabase, gym_id, owner, gym):
    import gympulse_team as gteam
    prof = st.session_state.get("user_profile") or {}
    c, d = cfg(prof), day_state(prof)
    items = _cached_items(supabase, gym_id, owner, gym)
    offers = _cached_offers(supabase, gym_id, prof) if c["mode"] != "off" else 0
    at = hour_label(c["hour"])
    if d.get("sent"):
        st.success(f"Today{sent_at(d['sent'])}: {result_line(d['sent'])}")
        return
    if offers:
        st.caption(f"Also going: {offers} bring-back offer{'s' if offers != 1 else ''} from the Action Centre.")
    if not items and not offers:
        st.success("Nobody needs a message today. Members who heard from you lately are left out, so nobody "
                   "gets two messages.")
        return
    owner_view = not gteam.is_staff()
    st.caption(status_text(c, d, len(items)) + " Each message is written for that person. Untick anyone you'd "
               "rather call, or change the words. Anyone who heard from you lately is already left out.")
    skip, edits = set(map(str, d["skip"])), dict(d["edits"])
    for i, x in enumerate(items):
        mid = str(x["member_id"])
        with st.container(border=True, key=f"ap_item_{i}"):
            on = st.checkbox(f"**{x['name']}**", value=mid not in skip, key=f"ap_on_{mid}")
            st.caption(x["why"])
            body = st.text_area(f"Message to {x['name']}", value=edits.get(mid, x["body"]), key=f"ap_body_{mid}",
                                height=110, label_visibility="collapsed")
            (skip.discard if on else skip.add)(mid)
            if body != x["body"]:
                edits[mid] = body
            else:
                edits.pop(mid, None)
    n = len([x for x in items if str(x["member_id"]) not in skip])
    if not owner_view:
        st.caption("Only the owner can approve or pause today's messages.")
        return
    a, b = st.columns(2)
    late = datetime.now(gw.APP_TZ).hour >= c["hour"]       # the send hour has passed: send from here instead
    if late or c["mode"] == "off" or d.get("paused"):
        if a.button(f"Send {n + offers} now", type="primary", disabled=not (n or offers), use_container_width=True,
                    key="ap_now"):
            chosen = [{**x, "body": edits.get(str(x["member_id"]), x["body"])} for x in items
                      if str(x["member_id"]) not in skip]
            with st.spinner("Sending…"):
                r = send(supabase, gym_id, chosen, profile=prof, log=lambda *_: None)
                r.pop("names", None)
                try:
                    import gympulse_ladder as gl
                    r["offers"] = gl.run_auto(supabase, gym_id, prof, log=lambda *_: None) if offers else 0
                except Exception:
                    r["offers"] = 0
            set_day(supabase, prof, sent={**r, "at": datetime.now(timezone.utc).isoformat()}, skip=sorted(skip),
                    edits=edits)
            gw.bump_data_version()
            st.session_state["ac_flash"] = result_line(r)
            st.rerun()
    elif c["mode"] == "approve" and not d.get("approved"):
        if a.button(f"Approve {n + offers}, send at {at}", type="primary", disabled=not (n or offers),
                    use_container_width=True, key="ap_approve"):
            set_day(supabase, prof, approved=True, paused=False, skip=sorted(skip), edits=edits)
            st.session_state["ac_flash"] = f"Approved. They go out at {at}."
            st.rerun()
    else:
        if a.button("Save changes", type="primary", use_container_width=True, key="ap_save"):
            set_day(supabase, prof, skip=sorted(skip), edits=edits)
            st.rerun()
    if c["mode"] != "off" and not d.get("paused") and not late and (c["mode"] == "auto" or d.get("approved")):
        if b.button("Pause today", use_container_width=True, key="ap_pause"):
            set_day(supabase, prof, paused=True, approved=False, skip=sorted(skip), edits=edits)
            st.session_state["ac_flash"] = "Paused. Nothing goes today unless you send it."
            st.rerun()


def render_settings(supabase, prof):
    """How today's messages go out (owner only)."""
    c = cfg(prof)
    with st.form("ap_form", border=False):
        mode = st.radio("How today's messages go out", list(MODES), index=list(MODES).index(c["mode"]),
                        format_func=MODES.get, horizontal=True,
                        help="Approve first: the 7am brief shows what's ready and nothing goes until you approve. "
                             "Send and tell me: they go by themselves and the brief tells you what went. "
                             "Off: nothing automatic.")
        hour = st.selectbox("Send at", SEND_HOURS, index=SEND_HOURS.index(c["hour"]), format_func=hour_label)
        if st.form_submit_button("Save", type="primary"):
            save_cfg(supabase, prof, {"mode": mode, "hour": int(hour)})
            st.rerun()
    st.caption("Bring-back offers you set to send automatically go at the same time and follow the same choice.")
