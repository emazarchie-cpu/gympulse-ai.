"""GymPulse AI · The morning brief: today's work, written and ready to send.

Every morning at about 7am (scripts/send_morning_brief.py, .github/workflows/morning-brief.yml) owners who switched
it on get one email, and one WhatsApp once Meta approves the gp_owner_morning template:

    "Good morning Emeka. Demo Fitness Lagos today: 4 to call, 2 quietly slipping, 3 renewals due this week
     (₦75,000), ₦45,000 owed, 2 stopped at the door yesterday. Yesterday: 38 visits, ₦62,000 collected."

with a link (usegympulseai.com/?go=brief) to Today's messages on the Dashboard: a message already written for each
person (their renewal link, a check-in for anyone slipping, the play the Risk Radar suggests), ticked by default.
One tap sends them all by email; WhatsApp ones open one by one on the phone, ready to send. Each send is logged and
marks the member's play contacted, as the Action Centre does.
Facts only from the gym's own records; no invented numbers.
"""
from datetime import timedelta
from urllib.parse import quote

import pandas as pd
import streamlit as st

import gympulse_workspaces as gw

TEMPLATE = "gp_owner_morning"
MAX_PEOPLE = 8


def cfg(profile):
    c = dict(dict((profile or {}).get("settings") or {}).get("morning_brief") or {})
    return {"on": bool(c.get("on")), "whatsapp": bool(c.get("whatsapp")), "phone": gw._text(c.get("phone")).strip()}


def _naira(x):
    return f"₦{float(x or 0):,.0f}"


# ------------------------------------------------------------------ what's in it
def build(supabase, gym_id):
    """Today's numbers and the people to contact, from the gym's own records."""
    import gympulse_model as gm
    today = gw.today_local()
    roster, _ = gw.load_roster(supabase, gym_id, gm.assess_members, with_photos=False)
    out = {"calls": [], "slipping": [], "new_behind": [], "renewals_n": 0, "renewals_value": 0.0, "owed": 0.0, "owed_n": 0,
           "door_stops": 0, "visits_y": 0, "collected_y": 0.0}
    if roster is None or roster.empty:
        return out
    actions = gw.load_actions(supabase, gym_id)
    need = gw.members_to_contact(roster, actions)
    if need is not None and not need.empty:
        ranked = need.assign(_urgent=(need["risk_category"] == "High") & (need["renewal_due_days"] <= 30),
                             _value=need["cancellation_probability"] * need["monthly_fee"]
                             ).sort_values(["_urgent", "_value"], ascending=False)
        out["calls"] = [r for _, r in ranked.head(MAX_PEOPLE).iterrows()]
    # quietly slipping: still on a current plan, coming much less
    try:
        ck = gw.checkins_window(supabase, gym_id, 90)
        end = pd.to_datetime(roster["membership_end"], errors="coerce") if "membership_end" in roster else None
        id_col = "member_id" if "member_id" in roster.columns else "id"
        active = set(roster.loc[end >= pd.Timestamp(today), id_col]) if end is not None else None
        by_id = {r[id_col]: r for _, r in roster.iterrows()}
        out["slipping"] = [(by_id[a["id"]], a) for a in gw.absence_alerts(ck, active)
                           if a["kind"] == "slipping" and a["id"] in by_id][:MAX_PEOPLE]
        y = pd.Timestamp(today - timedelta(days=1))
        if ck is not None and not ck.empty:
            out["visits_y"] = int(ck[ck["day"] == y]["member_id"].nunique())
    except Exception:
        pass
    try:                                   # new members falling behind in their first 60 days
        import gympulse_grow as gg
        out["new_behind"] = gg.new_members_behind(supabase, gym_id)[:MAX_PEOPLE]
    except Exception:
        pass
    try:                                   # money kept this month: payments credited to a play (real, not estimated)
        import gympulse_revenue as grev
        rs = grev.revenue_summary(supabase, gym_id, roster, days=today.day)
        if rs.get("source") == "payments":
            out["kept_month"], out["kept_n"] = float(rs["retained_by_plays"]), int(rs["credited_n"])
    except Exception:
        pass
    # renewals due in the next 7 days
    try:
        due = roster[roster["renewal_due_days"].between(0, 7)]
        out["renewals_n"] = len(due)
        out["renewals_value"] = float((due["monthly_fee"] * due["membership_type"].map(
            lambda p: gw.PLAN_MONTHS.get(gw.plan_name(p), 1))).sum())
    except Exception:
        pass
    # money owed, door stops and money collected yesterday
    try:
        import gympulse_frontdesk as gfd
        owing = gfd.balances(supabase, gym_id) or []
        out["owed"] = sum(float(r["balance_owed"]) for r in owing)
        out["owed_n"] = len(owing)
    except Exception:
        pass
    ystart = pd.Timestamp(today - timedelta(days=1)).tz_localize(gw.APP_TZ).tz_convert("UTC").isoformat()
    tstart = pd.Timestamp(today).tz_localize(gw.APP_TZ).tz_convert("UTC").isoformat()
    try:
        out["door_stops"] = len(supabase.table("door_events").select("id").eq("gym_id", gym_id)
                                .eq("allowed", False).gte("at", ystart).lt("at", tstart).execute().data or [])
    except Exception:
        pass
    try:
        pays = (supabase.table("payments").select("amount").eq("gym_id", gym_id)
                .eq("paid_on", (today - timedelta(days=1)).isoformat()).execute().data or [])
        shop = (supabase.table("shop_sales").select("total, method, voided").eq("gym_id", gym_id)
                .gte("created_at", ystart).lt("created_at", tstart).execute().data or [])
        out["collected_y"] = (sum(float(p.get("amount") or 0) for p in pays)
                              + sum(float(s.get("total") or 0) for s in shop
                                    if not s.get("voided") and s.get("method") != "account"))
    except Exception:
        pass
    return out


def summary(b):
    """One line for the WhatsApp and the email subject: only the parts that aren't zero."""
    parts = []
    people = ({r.get("member_id", r.get("id")) for r in b["calls"]}
              | {r.get("member_id", r.get("id")) for r, _ in b["slipping"]}
              | {p["m"]["id"] for p in b.get("new_behind", [])})
    if people:
        parts.append(f"{len(people)} to contact")
    if b["slipping"]:
        parts.append(f"{len(b['slipping'])} quietly slipping")
    if b.get("new_behind"):
        parts.append(f"{len(b['new_behind'])} new member{'s' if len(b['new_behind']) != 1 else ''} falling behind")
    if b["renewals_n"]:
        parts.append(f"{b['renewals_n']} renewal{'s' if b['renewals_n'] != 1 else ''} due this week "
                     f"({_naira(b['renewals_value'])})")
    if b["owed"] > 0:
        parts.append(f"{_naira(b['owed'])} owed")
    if b["door_stops"]:
        parts.append(f"{b['door_stops']} stopped at the door yesterday")
    today = ", ".join(parts) if parts else "nothing urgent"
    if b.get("kept_month"):
        today += f". Kept this month: {_naira(b['kept_month'])}"
    v = b["visits_y"]
    return f"{today}. Yesterday: {v} visit{'s' if v != 1 else ''}, {_naira(b['collected_y'])} collected"


def drafts(supabase, gym_id, b, owner="", gym=""):
    """A message for each person, ready to send: [{member_id, name, email, phone, why, subject, body}]."""
    import gympulse_followups as fu
    import gympulse_memberpay as gmp
    out, seen = [], set()
    try:
        sc = gmp._service()
        online = bool(sc and gmp.gym_account(sc, gym_id))
    except Exception:
        online = False
    for r, a in b["slipping"]:
        mid = r.get("member_id", r.get("id"))
        first = (gw._text(r.get("full_name")).split() or ["there"])[0]
        body = (f"Hi {first}, we've missed you lately. Is everything okay? If a different time or class would suit "
                "you better, reply and tell us. We'd love to help you get back into your rhythm.")
        out.append({"member_id": mid, "name": gw._text(r.get("full_name")), "email": gw._text(r.get("email")),
                    "phone": gw._text(r.get("phone")), "why": f"Quietly slipping: {a['reason'].lower()}",
                    "subject": f"We've missed you, {first}", "body": body})
        seen.add(mid)
    for p in b.get("new_behind", []):          # never mention their visit counts to the member
        m = p["m"]
        first = (gw._text(m.get("full_name")).split() or ["there"])[0]
        body = (f"Hi {first}, how are your first weeks at {gym or 'the gym'} going? The first month is when the habit "
                "forms, so we'd love to help you plan your next few sessions. Reply with the days that suit you and "
                "we'll book you in.") if not p["no_show"] else (
                f"Hi {first}, welcome again to {gym or 'the gym'}! We haven't seen you yet since you joined. Is "
                "anything stopping you? Even a short first session counts, and we'd love to help you get started.")
        why = ("New member, hasn't been in since joining" if p["no_show"]
               else f"New member, day {p['age']}: {p['target']['label'].replace(' · ', ', ')}")
        out.append({"member_id": m["id"], "name": gw._text(m.get("full_name")), "email": gw._text(m.get("email")),
                    "phone": gw._text(m.get("phone")), "why": why, "subject": f"Your first weeks, {first}",
                    "body": body})
        seen.add(m["id"])
    for r in b["calls"]:
        mid = r.get("member_id", r.get("id"))
        if mid in seen:
            continue
        name = gw._text(r.get("full_name"))
        try:
            subject, body = fu.draft_message(r.get("suggested_action") or "Personal call", name, owner, gym,
                                             r.get("fitness_goal"), member=gw.member_message_ctx(r))
        except Exception:
            first = (name.split() or ["there"])[0]
            subject, body = f"A quick hello from {gym}", f"Hi {first}, checking in from {gym}. How is training going?"
        d = r.get("renewal_due_days")
        if online and d is not None and not pd.isna(d) and int(d) <= 14:
            body += f"\n\nRenew online in a minute: {gmp.pay_url(mid)}"
        out.append({"member_id": mid, "name": name, "email": gw._text(r.get("email")), "phone": gw._text(r.get("phone")),
                    "why": gw._text(r.get("drivers"), "Flagged by the Risk Radar"), "subject": subject, "body": body})
        seen.add(mid)
    return out[:MAX_PEOPLE]


# ------------------------------------------------------------------ on the Dashboard
def _log_sent(supabase, gym_id, member_id, channel):
    row = gw.open_action_for(supabase, member_id)
    if row:
        try:
            gw.mark_contacted(supabase, row["id"], channel, play=row.get("action_type"))
        except Exception:
            pass


@st.dialog("Today's messages", width="large")
def review(supabase, gym_id, owner, gym):
    b = build(supabase, gym_id)
    items = drafts(supabase, gym_id, b, owner, gym)
    st.caption(summary(b) + ".")
    if not items:
        st.success("Nobody needs a message today.")
        return
    st.caption("Each message is written for that person. Untick anyone you'd rather call, or edit the words. "
               "Email sends from here in one tap; WhatsApp opens on your phone ready to send.")
    chosen = []
    for i, d in enumerate(items):
        with st.container(border=True, key=f"brief_item_{i}"):
            on = st.checkbox(f"**{d['name']}**", value=True, key=f"brief_on_{i}")
            st.caption(d["why"])
            body = st.text_area(f"Message to {d['name']}", value=d["body"], key=f"brief_body_{i}", height=110,
                                label_visibility="collapsed")
            digits = gw.whatsapp_digits(d["phone"])
            if len(digits) >= 10:
                st.link_button("Open in WhatsApp", f"https://wa.me/{digits}?text={quote(body)}")
            if on:
                chosen.append({**d, "body": body})
    can_email = [d for d in chosen if "@" in d["email"]]
    if st.button(f"Send {len(can_email)} by email" if can_email else "Nobody ticked has an email",
                 type="primary", use_container_width=True, disabled=not can_email, key="brief_send"):
        import gympulse_campaigns as gcamp
        sent = 0
        for d in can_email:
            ok, _ = gcamp.email_member(supabase, gym_id, {"id": d["member_id"], "email": d["email"],
                                                         "full_name": d["name"]}, d["subject"], d["body"])
            if ok:
                sent += 1
                _log_sent(supabase, gym_id, d["member_id"], "Email")
        gw.bump_data_version()
        st.session_state["cc_flash"] = ("success", f"Sent {sent} message{'s' if sent != 1 else ''} by email. "
                                                   "Replies come to your Inbox.")
        st.rerun()
    no_email = len(chosen) - len(can_email)
    if no_email:
        st.caption(f"{no_email} ticked {'person has' if no_email == 1 else 'people have'} no email: use Open in "
                   "WhatsApp for them.")


def render_card(supabase, gym_id, owner, gym):
    """Dashboard: the button that opens today's messages, and the switch for the 7am brief."""
    prof = st.session_state.get("user_profile") or {}
    c = cfg(prof)
    a, b2 = st.columns([1.4, 1], vertical_alignment="center")
    if a.button("Review today's messages", key="brief_open", icon=":material/outgoing_mail:",
                use_container_width=True) or st.query_params.get("go") == "brief":
        if st.query_params.get("go") == "brief":
            del st.query_params["go"]
        review(supabase, gym_id, owner, gym)
    import gympulse_team as gteam
    if not gteam.is_staff():
        on = b2.toggle("7am brief", value=c["on"], key="brief_toggle",
                       help="Every morning by email (and WhatsApp once approved): today's numbers and a link here.")
        if on != c["on"]:
            import gympulse_grow as gg
            gg._save_settings(supabase, prof.get("id"), {"morning_brief": {**c, "on": bool(on)}},
                              "Morning brief " + ("on." if on else "off."))
            st.rerun()


# ------------------------------------------------------------------ the 7am send
def email_body(owner, gym, b):
    first = (gw._text(owner).split() or ["there"])[0]
    lines = [f"Good morning {first}.", "", f"{gym} today:"]
    if b["calls"] or b["slipping"] or b.get("new_behind"):
        names = [gw._text(r.get("full_name")) for r, _ in b["slipping"]] + \
                [gw._text(p["m"].get("full_name")) for p in b.get("new_behind", [])] + \
                [gw._text(r.get("full_name")) for r in b["calls"]]
        names = list(dict.fromkeys(n for n in names if n))[:MAX_PEOPLE]
        if names:
            lines.append(f"- To contact: {', '.join(names)}. A message is already written for each one.")
    if b["slipping"]:
        lines.append(f"- Quietly slipping (still paying, coming much less): {len(b['slipping'])}")
    if b.get("new_behind"):
        lines.append(f"- New members falling behind in their first 60 days: {len(b['new_behind'])}")
    if b["renewals_n"]:
        lines.append(f"- Renewals due this week: {b['renewals_n']} ({_naira(b['renewals_value'])})")
    if b["owed"] > 0:
        lines.append(f"- Owed: {_naira(b['owed'])} ({b['owed_n']} member{'s' if b['owed_n'] != 1 else ''})")
    if b["door_stops"]:
        lines.append(f"- Stopped at the door yesterday: {b['door_stops']}")
    if b.get("kept_month"):
        lines.append(f"- Kept this month: {_naira(b['kept_month'])} from {b['kept_n']} renewal"
                     f"{'s' if b['kept_n'] != 1 else ''} after a follow-up")
    v = b["visits_y"]
    lines += [f"- Yesterday: {v} visit{'s' if v != 1 else ''}, {_naira(b['collected_y'])} collected", "",
              "Tap the button to review the messages and send them in one go.", "",
              "You can switch this email off on your Dashboard."]
    return "\n".join(lines)


def send_all(sc, dry_run=False, log=print, today=None):
    """Email (and WhatsApp, when approved) the brief to every owner who switched it on. Returns (sent, skipped, failed)."""
    import gympulse_admin as gadm
    import gympulse_billing as gbill
    import gympulse_campaigns as gcamp
    import gympulse_whatsapp as gwa
    today = today or gw.today_local()
    period = f"brief-{today.isoformat()}"
    done = gadm.sent_log(sc, period) or {}
    locked = gbill.locked_gyms(sc)
    wa_ok = False
    if gwa.ready():
        statuses = gwa.template_statuses() if not dry_run else {TEMPLATE: "APPROVED"}
        wa_ok = statuses is not None and statuses.get(TEMPLATE) == "APPROVED"
    sent = skipped = failed = 0
    for entry in gadm.all_gyms(sc, fresh=True):
        gid = entry["gym"]["id"]
        c = cfg(entry["profile"])
        if not c["on"] or gid in locked or gadm._is_banned(entry):
            continue
        try:
            with gadm.as_gym(entry):
                b = build(sc, gid)
            line = summary(b)
            log(f"{entry['name']}: {line}" + (" (dry run)" if dry_run else ""))
            if (gid, "email") not in done and "@" in entry.get("email", ""):
                if not dry_run:
                    gcamp.email_letter(entry["email"], f"{entry['name']} today: {line.split('. Yesterday')[0]}",
                                       email_body(entry["owner"], entry["name"], b),
                                       button=("Review and send", f"{gw.APP_URL}/?go=brief"))
                    gadm.log_sent(sc, gid, period, "email", "brief")
                sent += 1
            digits = gw.whatsapp_digits(c["phone"] or entry.get("phone"))
            if wa_ok and c["whatsapp"] and len(digits) >= 10 and (gid, "whatsapp") not in done:
                first = (gw._text(entry["owner"]).split() or ["there"])[0]
                if not dry_run:
                    gwa.send_template(digits, TEMPLATE, [first, entry["name"], line])
                    gadm.log_sent(sc, gid, period, "whatsapp", "brief")
        except Exception as error:
            log(f"{entry['name']}: failed: {str(error)[:200]}")
            failed += 1
    return sent, skipped, failed
