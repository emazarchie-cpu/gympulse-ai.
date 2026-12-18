"""GymPulse AI · Bring-back offers (the offer ladder).

For members who have lapsed, are at risk with a renewal coming up, or told staff the price is too much, GymPulse
suggests the next offer, one step at a time, cheapest for the gym first:

  1. Parts: the member's OWN plan at the usual price, paid in weekly or monthly parts. Each part paid covers only
     its own days, so the door never lets anyone in for days that haven't been paid (gympulse_parts).
     Plans too short to split (daily, weekly, two weeks) get a plain renewal reminder instead.
  2. The same offer again, up to the number of tries the gym chooses, as many days apart as it chooses.
  3. Only then a discount on the same plan, and at most once per member in 12 months.

The ladder stops as soon as the member pays (won) or comes back in (back). Staff send each offer from the
Action Centre, or the gym switches on automatic sending and the morning job (scripts/send_auto_messages.py)
sends what's due: WhatsApp (template gp_bring_back_offer, once Meta approves it) or email.

Settings: the owner's profile settings["offer_ladder"]. Database: sql/phase79_offer_ladder.sql.
"""
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import streamlit as st

import gympulse_workspaces as gw

DEFAULTS = {"on": False, "auto": False, "tries": 3, "gap_days": 7, "split": "month", "discount_type": "percent",
            "discount": 15, "lapsed_days": 90}
AUTO_DAILY_CAP = 50                # automatic sending: at most this many offers per gym per morning
WA_TEMPLATE = "gp_bring_back_offer"
TABLE = "offer_ladder"
PURPOSE = "Bring-back offer"
DISCOUNT_EVERY_DAYS = 365          # one discount per member in 12 months
RESTART_AFTER_DAYS = 90            # a finished ladder isn't started again for 90 days
RISK_RENEW_DAYS = 14               # at-risk members with a renewal this close


# ------------------------------------------------------------------ settings and prices
def cfg(prof):
    raw = dict(((prof or {}).get("settings") or {}).get("offer_ladder") or {})
    return {**DEFAULTS, **raw}


def _num(x, default=0.0):
    try:
        v = float(x)
        return default if v != v else v
    except (TypeError, ValueError):
        return default


def _date(v):
    try:
        return date.fromisoformat(str(v)[:10]) if v not in (None, "") and str(v) not in ("NaT", "nan") else None
    except ValueError:
        return None


def plan_of(r):
    return gw.plan_name(r.get("membership_type"))


def full_price(r):
    """The member's usual price for their own plan."""
    plan = plan_of(r)
    return round(_num(r.get("monthly_fee")) * gw.PLAN_MONTHS[plan], 2)


def split(plan, prefer="month"):
    """(every, parts) for paying a plan in parts, or None when the plan is too short to split.
    A monthly plan is paid weekly; longer plans monthly, or weekly if the gym prefers."""
    days = gw.PLAN_DAYS[gw.plan_name(plan)]
    if days < 30:
        return None
    if days <= 31 or prefer == "week":
        return "week", max(2, round(days / 7))
    return "month", max(2, int(gw.PLAN_MONTHS[gw.plan_name(plan)]))


def discounted(c, full):
    """The discounted price for the member's plan, or None when the gym has no discount set."""
    v = _num(c.get("discount"))
    if v <= 0 or full <= 0:
        return None
    price = full * (1 - v / 100) if c.get("discount_type") == "percent" else full - v
    price = round(price / 100) * 100                      # a clean naira figure
    return price if 0 < price < full else None


def _naira(x):
    return f"₦{_num(x):,.0f}"


# ------------------------------------------------------------------ the ladder
def load(supabase, gym_id):
    try:
        return (supabase.table(TABLE).select("*").eq("gym_id", gym_id)
                .order("created_at", desc=True).limit(2000).execute().data or [])
    except Exception:
        return []


def latest(rows):
    """The newest ladder row per member."""
    out = {}
    for r in rows:
        out.setdefault(str(r["member_id"]), r)
    return out


def had_discount(rows, member_id, today):
    for r in rows:
        if str(r["member_id"]) == str(member_id) and r.get("discount_at"):
            when = _date(r["discount_at"])
            if when and (today - when).days < DISCOUNT_EVERY_DAYS:
                return True
    return False


def save_offered(supabase, gym_id, today):
    """Members offered the "stay with us" discount (gympulse_saveoffer) in the last 12 months: no ladder discount
    for them, so a member never gets two discounts in a year from two features."""
    since = (today - timedelta(days=DISCOUNT_EVERY_DAYS)).isoformat()
    try:
        return {str(r["member_id"]) for r in supabase.table("save_offers").select("member_id").eq("gym_id", gym_id)
                .gte("created_at", since).execute().data or [] if r.get("member_id")}
    except Exception:
        return set()


def reason_for(r, c, today):
    """Why this member belongs on the ladder now, or None."""
    end = _date(r.get("membership_end"))
    if end and end < today and (today - end).days <= int(c["lapsed_days"]):
        return "lapsed"
    renew = r.get("renewal_due_days")
    if (str(r.get("risk_category")) in ("High", "Medium") and renew is not None
            and _num(renew, 999) <= RISK_RENEW_DAYS and (end is None or end >= today)):
        return "at_risk"
    return None


def next_step(r, row, c, rows, today):
    """('parts'|'reminder'|'discount', try number) when the member's next offer is due today, else None."""
    can_split = split(plan_of(r), c["split"]) is not None
    first = "parts" if can_split else "reminder"
    if row is None or row.get("status") != "active" or not row.get("tries"):
        return first, 1
    last = _date(row.get("last_sent"))
    if row.get("tries", 0) and last and (today - last).days < int(c["gap_days"]):
        return None
    if row["step"] in ("parts", "reminder"):
        if int(row.get("tries") or 0) < int(c["tries"]):
            return row["step"], int(row.get("tries") or 0) + 1
        if (discounted(c, full_price(r)) and not had_discount(rows, r["id"], today)
                and str(r["id"]) not in c.get("_saved", ())):     # one discount a year, whichever feature gave it
            return "discount", 1
        return None
    return None


def settle(supabase, roster, rows, c, today):
    """Close ladders whose member paid, came back in, or ran out of steps. Returns rows still active."""
    by_id = {str(r["id"]): r for r in roster.to_dict("records")} if not roster.empty else {}
    stamp = datetime.now(timezone.utc).isoformat()
    for row in rows:
        if row.get("status") != "active":
            continue
        r = by_id.get(str(row["member_id"]))
        change = None
        if r is None:
            change = {"status": "ended"}
        else:
            end, start_end, last = _date(r.get("membership_end")), _date(row.get("end_at_start")), _date(row.get("last_sent"))
            step = f"{row['step']} {row.get('tries') or 1}" if row["step"] != "discount" else "discount"
            away = r.get("days_since_last_visit")
            if end and (start_end is None or end > start_end) and end >= today and row.get("tries"):
                change = {"status": "won", "won_step": step}
            elif last and away is not None and _num(away, 999) < (today - last).days:
                change = {"status": "back", "won_step": step}
            elif last and (today - last).days >= int(c["gap_days"]) and next_step(r, row, c, rows, today) is None:
                change = {"status": "ended"}
        if change:
            row.update(change)
            try:
                supabase.table(TABLE).update({**change, "updated_at": stamp}).eq("id", row["id"]).execute()
            except Exception:
                pass
    return rows


def due(roster, rows, c, today, in_parts=()):
    """Members whose next offer is due today: [(member dict, row or None, reason, (step, try))].
    in_parts: members already paying a plan in parts, who need no offer."""
    if roster is None or roster.empty:
        return []
    newest = latest(rows)
    out = []
    for r in roster.to_dict("records"):
        if full_price(r) <= 0 or str(r["id"]) in in_parts:
            continue
        row = newest.get(str(r["id"]))
        if row is not None and row.get("status") == "active":
            step = next_step(r, row, c, rows, today)
            if step:
                out.append((r, row, row.get("reason") or "lapsed", step))
            continue
        if row is not None:                                # finished recently: leave them be for a while
            when = _date(row.get("updated_at") or row.get("created_at"))
            if when and (today - when).days < RESTART_AFTER_DAYS:
                continue
        why = reason_for(r, c, today)
        if why:
            out.append((r, None, why, next_step(r, None, c, rows, today)))
    order = {"price": 0, "at_risk": 1, "lapsed": 2}
    out.sort(key=lambda x: (order.get(x[2], 3), _num(x[0].get("days_since_last_visit"), 0)))
    return out


# ------------------------------------------------------------------ the message
def _first(r):
    return (gw._text(r.get("full_name")).split() or ["there"])[0]


def message(r, step, c, gym, today, links=True):
    """subject, body, button (label, url) or None, design, whatsapp text for one member's next offer."""
    import gympulse_memberpay as gmp
    kind, n = step
    first, plan, full = _first(r), plan_of(r), full_price(r)
    phrase = gw.plan_phrase(plan)
    until = today + timedelta(days=max(int(c["gap_days"]), 3))
    button, design = None, {"style": "newsletter", "sections": []}
    if kind == "parts":
        every, parts = split(plan, c["split"])
        part = round(full / parts)
        each = "a week" if every == "week" else "a month"
        subject = (f"{first}, keep your {phrase} plan and pay in parts" if n == 1
                   else f"{first}, your {phrase} plan for {_naira(part)} {each}")
        design.update(label="An easier way to pay", headline=f"Keep your {phrase} plan, pay {_naira(part)} {each}")
        body = (f"Hi {first},\n\nWe'd love to see you back at {gym}. You can keep your {phrase} plan at the same "
                f"price and pay it in {parts} parts of {_naira(part)} {each}, instead of {_naira(full)} at once.\n\n"
                "Each payment covers the days it pays for, so you can start again today.")
        if n > 1:
            body = (f"Hi {first},\n\nJust in case you missed it: your {phrase} plan at {gym} can be paid in "
                    f"{parts} parts of {_naira(part)} {each}. Each payment covers the days it pays for.")
        if links:
            button = (f"Start with {_naira(part)}", gmp.parts_url(r["id"], plan, parts, every, until))
    elif kind == "reminder":
        subject = f"{first}, your {phrase} plan is waiting"
        design.update(label="We've missed you", headline=f"Pick up your {phrase} plan again")
        body = (f"Hi {first},\n\nWe haven't seen you at {gym} for a while. Your {phrase} plan is "
                f"{_naira(full)}, and you can start again whenever suits you.")
        if links:
            button = (f"Renew for {_naira(full)}", gmp.pay_url(r["id"]))
    else:
        price = discounted(c, full)
        save = full - price
        subject = f"{first}, {_naira(save)} off your {phrase} plan"
        design.update(label="An offer for you", headline=f"{_naira(save)} off your {phrase} plan")
        design["offer"] = {"title": "", "rows": [{"plan": f"{plan} plan", "now": price, "was": full}],
                           "until": f"{until.day} {until.strftime('%B %Y')}"}
        body = (f"Hi {first},\n\nWe'd really like to have you back at {gym}, so here's {_naira(save)} off your "
                f"{phrase} plan. The offer is for you only and ends on {until:%-d %B}.")
        if links:
            ref = f"l{str(r['id']).replace('-', '')[:6]}{today:%y%m%d}"
            button = (f"Renew now and save {_naira(save)}",
                      gmp.offer_url(r["id"], {plan: (price, full)}, until, ref))
    if not links:
        body += "\n\nReply to this message or ask at the front desk to take it up."
    wa = body + (f"\n\n{button[0]}: {button[1]}" if button else "")
    return subject, body, button, design, wa


def wa_line(r, step, c, today):
    """The offer in one sentence, for the WhatsApp template (no line breaks allowed)."""
    kind = step[0]
    plan, full = plan_of(r), full_price(r)
    phrase = gw.plan_phrase(plan)
    if kind == "parts":
        every, parts = split(plan, c["split"])
        each = "a week" if every == "week" else "a month"
        return (f"You can keep your {phrase} plan and pay {_naira(round(full / parts))} {each} "
                f"instead of {_naira(full)} at once.")
    if kind == "reminder":
        return f"Your {phrase} plan is {_naira(full)}, and you can start again whenever suits you."
    until = today + timedelta(days=max(int(c["gap_days"]), 3))
    return f"Here's {_naira(full - discounted(c, full))} off your {phrase} plan, until {until:%-d %B}."


def record(supabase, gym_id, r, row, reason, step, today):
    """Save that this step was sent."""
    kind, n = step
    stamp = datetime.now(timezone.utc).isoformat()
    change = {"step": kind, "tries": n, "last_sent": today.isoformat(), "updated_at": stamp}
    if kind == "discount":
        change["discount_at"] = stamp
    if row is not None and row.get("status") == "active":
        supabase.table(TABLE).update(change).eq("id", row["id"]).execute()
        row.update(change)
        return row
    new = {"gym_id": gym_id, "member_id": r["id"], "reason": reason, "status": "active",
           "end_at_start": (_date(r.get("membership_end")) or today).isoformat(), **change}
    return (supabase.table(TABLE).insert(new).execute().data or [new])[0]


def stop(supabase, row_or_none, gym_id, r, reason, today):
    stamp = datetime.now(timezone.utc).isoformat()
    if row_or_none is not None and row_or_none.get("status") == "active":
        supabase.table(TABLE).update({"status": "stopped", "updated_at": stamp}).eq("id", row_or_none["id"]).execute()
    else:
        supabase.table(TABLE).insert({"gym_id": gym_id, "member_id": r["id"], "reason": reason, "status": "stopped",
                                      "step": "parts", "tries": 0, "updated_at": stamp}).execute()


def mark_price(supabase, gym_id, r, rows, today):
    """Staff heard 'it's too expensive': start (or move up) the member's ladder now."""
    row = latest(rows).get(str(r["id"]))
    stamp = datetime.now(timezone.utc).isoformat()
    if row is not None and row.get("status") == "active":
        supabase.table(TABLE).update({"reason": "price", "updated_at": stamp}).eq("id", row["id"]).execute()
        return
    supabase.table(TABLE).insert({"gym_id": gym_id, "member_id": r["id"], "reason": "price", "status": "active",
                                  "step": "parts", "tries": 0, "updated_at": stamp,
                                  "end_at_start": (_date(r.get("membership_end")) or today).isoformat()}).execute()


def in_parts(supabase, gym_id):
    try:
        rows = (supabase.table("payment_plans").select("member_id").eq("gym_id", gym_id).eq("status", "active")
                .eq("kind", "membership").execute().data or [])
        return {str(r["member_id"]) for r in rows}
    except Exception:
        return set()


def send_whatsapp(supabase, gym_id, r, step, c, gym, today, subject, body, button, key):
    """Queue the offer on WhatsApp (the email goes instead if WhatsApp can't deliver)."""
    import gympulse_communications as comms
    import gympulse_memberpay as gmp
    return comms.queue_whatsapp_template(
        supabase, gym_id, r, WA_TEMPLATE, [_first(r), gym, wa_line(r, step, c, today)], category="marketing",
        purpose=PURPOSE, key=key, url_suffix=gmp.wa_suffix(button[1] if button else gmp.pay_url(r["id"])),
        subject=subject, body=body)


def wa_ready(supabase, gym_id, profile, statuses=None):
    """True when offers can go on WhatsApp: connected, template approved, gym allows WhatsApp, allowance left."""
    try:
        import gympulse_whatsapp as gwa
        if not gwa.ready() or gwa.wa_settings(profile)["mode"] == "email":
            return False
        statuses = statuses if statuses is not None else gwa.template_statuses()
        if (statuses or {}).get(WA_TEMPLATE) != "APPROVED":
            return False
        import gympulse_billing as gbill
        allow = gbill.wa_allowance(supabase, gym_id)
        used = gwa.month_usage(supabase, gym_id)
        return allow["wa_promo"] - used["marketing"] > 0
    except Exception:
        return False


def headless_roster(sc, gym_id):
    """Members for the morning job, without the risk model: plan, price, plan end, last visit."""
    import gympulse_grow as gg
    members, start = [], 0
    while True:
        rows = (sc.table("members").select("id, full_name, email, phone, membership_end, archived, whatsapp_opt_out")
                .eq("gym_id", gym_id).eq("archived", False).range(start, start + 999).execute().data or [])
        members += rows
        if len(rows) < 1000:
            break
        start += 1000
    if not members:
        return pd.DataFrame()
    act, start = {}, 0
    while True:
        rows = (sc.table("member_activity").select("member_id, membership_type, monthly_fee, days_since_last_visit")
                .eq("gym_id", gym_id).range(start, start + 999).execute().data or [])
        act.update({str(a["member_id"]): a for a in rows})
        if len(rows) < 1000:
            break
        start += 1000
    try:
        ck = gg._checkins(sc, gym_id, 120)
        last = ck.groupby("member_id")["day"].max() if len(ck) else pd.Series(dtype="datetime64[ns]")
    except Exception:
        last = pd.Series(dtype="datetime64[ns]")
    today = gw.today_local()
    out = []
    for m in members:
        a = act.get(str(m["id"]), {})
        r = {**m, "membership_type": a.get("membership_type"), "monthly_fee": a.get("monthly_fee"),
             "days_since_last_visit": a.get("days_since_last_visit")}
        if m["id"] in last.index:
            r["days_since_last_visit"] = (today - pd.Timestamp(last[m["id"]]).date()).days
        out.append(r)
    return pd.DataFrame(out)


def run_auto(sc, gym_id, profile, dry_run=False, log=print, statuses=None):
    """The morning job for one gym: settle ladders, then send every offer due today. Returns how many."""
    import gympulse_campaigns as gcamp
    c = cfg(profile)
    if not (c["on"] and c["auto"]):
        return 0
    today = gw.today_local()
    c["_saved"] = save_offered(sc, gym_id, today)
    gym = gw._text((profile or {}).get("business_name"), "our gym")
    roster = headless_roster(sc, gym_id)
    rows = settle(sc, roster, load(sc, gym_id), c, today)
    todo = [d for d in due(roster, rows, c, today, in_parts(sc, gym_id)) if d[2] != "at_risk"]
    links = _links_ready(sc, gym_id)
    wa = wa_ready(sc, gym_id, profile, statuses)
    sent = 0
    for r, row, why, step in todo:
        if sent >= AUTO_DAILY_CAP:
            break
        on_wa = wa and not r.get("whatsapp_opt_out") and bool(gw.whatsapp_digits(r.get("phone")))
        if not (on_wa or gcamp.deliverable(r.get("email"))):
            continue
        if dry_run:
            log(f"  would send {r.get('full_name')}: {step[0]} {step[1]} by {'WhatsApp' if on_wa else 'email'}")
            sent += 1
            continue
        subject, body, button, design, _ = message(r, step, c, gym, today, links)
        saved = record(sc, gym_id, r, row, why, step, today)
        key = f"ladder-{saved.get('id')}-{step[0]}-{step[1]}"
        if on_wa:
            send_whatsapp(sc, gym_id, r, step, c, gym, today, subject, body, button, key)
        else:
            send_email(sc, gym_id, [{"member": r, "subject": subject, "body": body, "button": button,
                                     "design": {**design, "signoff": f"See you soon,\n{gym}"}, "key": key}])
        sent += 1
    return sent


def send_email(supabase, gym_id, items):
    import gympulse_communications as comms
    return comms.queue_emails(supabase, gym_id, items, category="marketing", purpose=PURPOSE)


# ------------------------------------------------------------------ the Action Centre panel
STEP_TEXT = {"parts": "Pay in parts", "reminder": "Renewal reminder", "discount": "Discount"}
WHY_TEXT = {"lapsed": "Plan ended", "at_risk": "At risk, renewal soon", "price": "Said it's too expensive"}


def _links_ready(supabase, gym_id):
    try:
        import gympulse_memberpay as gmp
        gmp._secret()
        return bool(gmp.gym_account(supabase, gym_id))
    except Exception:
        return False


def results(rows):
    won = [r for r in rows if r.get("status") in ("won", "back")]
    by = {}
    for r in won:
        key = "discount" if str(r.get("won_step") or "").startswith("discount") else "parts or reminder"
        by[key] = by.get(key, 0) + 1
    return len(won), by


def render_settings(supabase, prof, c):
    import gympulse_grow as gg
    with st.form("ladder_form", border=False):
        on = st.toggle("Suggest bring-back offers", value=bool(c["on"]))
        auto = st.toggle("Send them automatically every morning", value=bool(c["auto"]),
                         help="Offers for members whose plan ended, and members who said it's too expensive, go "
                              "with today's messages, at the time and with the approval you chose. At-risk members "
                              "stay here for you to send. "
                              f"At most {AUTO_DAILY_CAP} a day.")
        a, b = st.columns(2)
        tries = a.number_input("Times to offer parts before a discount", 1, 4, int(c["tries"]))
        gap = b.number_input("Days between offers", 3, 30, int(c["gap_days"]))
        sp = st.radio("Longer plans (quarterly, yearly) are paid", ["month", "week"], horizontal=True,
                      index=0 if c["split"] == "month" else 1,
                      format_func=lambda v: "Monthly" if v == "month" else "Weekly",
                      help="Monthly plans are always paid weekly.")
        d1, d2 = st.columns(2)
        dtype = d1.radio("Discount", ["percent", "amount"], horizontal=True,
                         index=0 if c["discount_type"] == "percent" else 1,
                         format_func=lambda v: "Percent off" if v == "percent" else "Naira off")
        dval = d2.number_input("How much (0 for no discount)", 0, 1_000_000, int(_num(c["discount"])),
                               help="Percent, or naira off the member's own plan.")
        lapsed = st.number_input("Count members whose plan ended up to this many days ago", 14, 365,
                                 int(c["lapsed_days"]))
        st.caption("The discount is offered only after the parts offers, at most once per member in 12 months.")
        if st.form_submit_button("Save", type="primary"):
            if dtype == "percent" and dval > 50:
                st.error("Keep a percent discount at 50% or less.")
                return
            gg._save_settings(supabase, (prof or {}).get("id"), {"offer_ladder": {
                "on": bool(on), "auto": bool(auto), "tries": int(tries), "gap_days": int(gap), "split": sp,
                "discount_type": dtype, "discount": int(dval), "lapsed_days": int(lapsed)}},
                "Bring-back offers saved.")
            st.rerun()


def render(supabase, gym_id, roster):
    """The Bring-back offers section of the Action Centre."""
    import gympulse_campaigns as gcamp
    prof = st.session_state.get("user_profile") or {}
    c = cfg(prof)
    gym = gw._text(prof.get("business_name"), "our gym")
    today = gw.today_local()
    st.markdown('<div class="section-label">Bring-back offers</div>', unsafe_allow_html=True)
    if not c["on"]:
        st.caption("GymPulse can suggest an offer for each member who has lapsed or is about to: first their own "
                   "plan paid in parts, and only if that doesn't work, a discount on the same plan.")
        with st.expander("Set up bring-back offers"):
            render_settings(supabase, prof, c)
        return
    rows = load(supabase, gym_id)
    c = {**c, "_saved": save_offered(supabase, gym_id, today)}
    rows = settle(supabase, roster, rows, c, today)
    todo = due(roster, rows, c, today, in_parts(supabase, gym_id))
    links = _links_ready(supabase, gym_id)
    import time
    cached = st.session_state.get("ladder_wa")                 # Meta's template list, read at most every 10 min
    if not cached or time.time() - cached[0] > 600:
        cached = (time.time(), wa_ready(supabase, gym_id, prof))
        st.session_state["ladder_wa"] = cached
    wa_api = cached[1]
    flash = st.session_state.pop("ladder_flash", None)
    if flash:
        st.success(flash)
    if not links:
        st.caption("Online payments aren't switched on, so offers ask members to reply or pay at the front desk. "
                   "Switch on online payments in Payments to send each member their own payment link.")
    if c["auto"]:
        st.caption("Sending automatically every morning. Members at risk with a renewal soon stay here for you to "
                   "send, and you can send any offer early.")
    if not todo:
        st.caption("No offers due today.")
    for r, row, why, step in todo[:8]:
        subject, body, button, design, wa = message(r, step, c, gym, today, links)
        tries = (f" {step[1]} of {c['tries']}" if step[0] != "discount"
                 else f": {_naira(full_price(r) - discounted(c, full_price(r)))} off")
        with st.container(border=True):
            top = st.columns([3, 2], vertical_alignment="center")
            top[0].markdown(f"**{gw._esc(r.get('full_name'))}**  \n"
                            f"{WHY_TEXT.get(why, why)}. {plan_of(r)} plan, {_naira(full_price(r))}")
            top[1].markdown(f"{STEP_TEXT[step[0]]}{tries}")
            with st.expander("See the message"):
                st.write(f"**{subject}**")
                st.write(body)
                if button:
                    st.caption(f"Button: {button[0]}")
            b = st.columns(4)
            email = gcamp.deliverable(r.get("email"))
            if email and b[0].button("Send email", key=f"ld_e_{r['id']}", type="primary", use_container_width=True):
                saved = record(supabase, gym_id, r, row, why, step, today)
                d = {**design, "signoff": f"See you soon,\n{gym}"}
                send_email(supabase, gym_id, [{"member": r, "subject": subject, "body": body, "button": button,
                                               "design": d, "key": f"ladder-{saved.get('id')}-{step[0]}-{step[1]}"}])
                st.session_state["ladder_flash"] = f"Offer queued for {_first(r)}."
                st.rerun()
            digits = gw.whatsapp_digits(r.get("phone"))
            if digits and wa_api and not r.get("whatsapp_opt_out"):
                if b[1].button("Send WhatsApp", key=f"ld_wa_{r['id']}", use_container_width=True):
                    saved = record(supabase, gym_id, r, row, why, step, today)
                    send_whatsapp(supabase, gym_id, r, step, c, gym, today, subject, body, button,
                                  f"ladder-{saved.get('id')}-{step[0]}-{step[1]}")
                    st.session_state["ladder_flash"] = f"Offer sent to {_first(r)} on WhatsApp."
                    st.rerun()
            elif digits:
                from urllib.parse import quote
                b[1].link_button("WhatsApp", f"https://wa.me/{digits}?text={quote(wa)}", use_container_width=True)
                if b[2].button("Sent on WhatsApp", key=f"ld_w_{r['id']}", use_container_width=True):
                    record(supabase, gym_id, r, row, why, step, today)
                    st.session_state["ladder_flash"] = f"Saved. {_first(r)}'s next step comes in {c['gap_days']} days."
                    st.rerun()
            if b[3].button("Stop offers", key=f"ld_s_{r['id']}", use_container_width=True):
                stop(supabase, row, gym_id, r, why, today)
                st.rerun()
    if len(todo) > 8:
        st.caption(f"Showing 8 of {len(todo)}. Send these and the next ones appear.")
    if todo:
        st.caption("Offers for members whose plan ended and members who said it's too expensive go with today's "
                   "messages, at the time and with the approval you chose, when \"Send them automatically\" is on "
                   "in the settings below." if not c["auto"] else
                   "Offers for members whose plan ended and members who said it's too expensive go with today's "
                   "messages, at the time and with the approval you chose. At-risk members stay here for you.")

    names = {str(r["id"]): gw._text(r.get("full_name")) for r in roster.to_dict("records")}
    p1, p2 = st.columns([3, 1], vertical_alignment="bottom")
    who = p1.selectbox("A member said it's too expensive", [""] + sorted(names, key=names.get),
                       format_func=lambda i: names.get(i, "Choose a member"), key="ld_price")
    if p2.button("Offer parts", key="ld_price_go", disabled=not who, use_container_width=True):
        r = next(x for x in roster.to_dict("records") if str(x["id"]) == who)
        mark_price(supabase, gym_id, r, rows, today)
        st.session_state["ladder_flash"] = f"{names[who]} is at the top of the list with a parts offer."
        st.rerun()
    won, by = results(rows)
    if won:
        st.caption(f"{won} member{'s' if won != 1 else ''} came back after an offer: "
                   + ", ".join(f"{v} after {k}" for k, v in by.items()) + ".")
    with st.expander("Bring-back offer settings"):
        render_settings(supabase, prof, c)
