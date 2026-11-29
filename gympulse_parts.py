"""GymPulse AI · Pay in parts, and one payer for a family.

Pay in parts (payment_plans, sql/phase59_pay_parts.sql)
  A plan (say Yearly, ₦120,000) split into weekly or monthly parts. Each part paid moves the member's plan end
  forward by its share of days (365 / 12 ≈ 31 days a part), so the door lets them in for exactly what they have
  paid for, and the door rules stop them when a part is missed. Parts are paid:
    * online: the member's own pay link charges the next part (gympulse_memberpay), and a saved card or bank
      mandate is charged automatically on the due date (memberpay.charge_due);
    * at the desk: staff record a part paid by cash, transfer or POS on the member's profile.

One payer for a family (members.payer_id)
  A member can be paid for by another member (a parent, a spouse). The payer's pay link renews everyone they pay
  for in one payment (gympulse_memberpay). Companies paying for staff use Grow → Corporate.
"""
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import gympulse_workspaces as gw

EVERY = {"week": "Every week", "month": "Every month"}


# ------------------------------------------------------------------ data
def active_plan(client, member_id, kind="membership"):
    """The member's active payment plan of this kind ('membership' or 'pt'), or None."""
    try:
        rows = (client.table("payment_plans").select("*").eq("member_id", member_id).eq("status", "active")
                .eq("kind", kind).limit(1).execute().data or [])
        return rows[0] if rows else None
    except Exception:
        if kind != "membership":
            return None
        try:                                          # before sql/phase66_pt_parts.sql
            rows = (client.table("payment_plans").select("*").eq("member_id", member_id).eq("status", "active")
                    .limit(1).execute().data or [])
            return rows[0] if rows else None
        except Exception:
            return None


# ------------------------------------------------------------------ personal training in parts (pay before you train)
def pt_unlocked(p):
    """Sessions paid for so far: each part unlocks its share (12 sessions in 4 parts: 3, 6, 9, 12)."""
    total, parts, paid = int(p.get("sessions") or 0), int(p["parts"]), int(p["paid_parts"])
    return total if paid >= parts else (total * paid) // parts


def pt_used(client, p):
    """Sessions booked, done or missed since the package started (cancelled ones don't count)."""
    try:
        rows = (client.table("pt_sessions").select("id").eq("member_id", p["member_id"])
                .in_("status", ["booked", "done", "missed"]).gte("created_at", p["created_at"])
                .execute().data or [])
        return len(rows)
    except Exception:
        return 0


def pt_check(client, member_id):
    """None when the member may book another PT session, else the reason they can't (pay first)."""
    p = active_plan(client, member_id, "pt")
    if not p:
        return None
    used, unlocked = pt_used(client, p), pt_unlocked(p)
    if used < unlocked:
        return None
    if int(p["paid_parts"]) >= int(p["parts"]):
        return "Their PT package is used up. Start a new one on their profile."
    return (f"They've used the {unlocked} session{'s' if unlocked != 1 else ''} paid for so far. "
            f"The next part (₦{next_amount(p):,.0f}) unlocks more: record it on their profile, or they pay in "
            "their member app.")


def create_pt(client, gym_id, member_id, total, sessions, parts, every, trainer_id=None, by=""):
    row = {"gym_id": gym_id, "member_id": member_id, "plan": "PT package", "kind": "pt",
           "total": round(float(total), 2), "parts": int(parts), "every": every,
           "part_amount": round(float(total) / int(parts), 0), "days_each": 7 if every == "week" else 30,
           "paid_parts": 0, "next_due": gw.today_local().isoformat(), "sessions": int(sessions),
           "trainer_id": trainer_id, "created_by": by or None}
    return (client.table("payment_plans").insert(row).execute().data or [row])[0]


def pay_pt_part(client, gym_id, p, amount, method, note=""):
    """Record one PT part: payment saved, more sessions unlocked. Returns sessions unlocked now."""
    n = int(p["paid_parts"]) + 1
    try:
        client.table("payments").insert({"gym_id": gym_id, "member_id": p["member_id"], "amount": float(amount),
                                         "paid_on": gw.today_local().isoformat(), "kind": "other", "method": method,
                                         "note": ((note + " ") if note else "") + f"PT part {n} of {p['parts']}"}).execute()
    except Exception:
        pass
    done = n >= int(p["parts"])
    client.table("payment_plans").update({
        "paid_parts": n, "status": "done" if done else "active",
        "next_due": _add(date.fromisoformat(str(p["next_due"])[:10]), p["every"]).isoformat()}).eq("id", p["id"]).execute()
    return pt_unlocked({**p, "paid_parts": n})


def render_pt(supabase, gym_id, member_id, name):
    """Member profile → Membership: PT paid in parts."""
    st.markdown('<div class="section-label">Personal training in parts</div>', unsafe_allow_html=True)
    p = active_plan(supabase, member_id, "pt")
    if p:
        used, unlocked, nxt = pt_used(supabase, p), pt_unlocked(p), next_amount(p)
        due = date.fromisoformat(str(p["next_due"])[:10])
        st.markdown(f"**{p['sessions']} sessions, ₦{float(p['total']):,.0f} in {p['parts']} parts** "
                    f"({EVERY[p['every']].lower()}). Paid {p['paid_parts']} of {p['parts']}.")
        st.caption(f"Sessions paid for: {unlocked} of {p['sessions']}. Used: {used}. "
                   + (f"They can book {unlocked - used} more." if used < unlocked else
                      "Nothing left to book until the next part is paid.")
                   + f" Next part ₦{nxt:,.0f}, due {due:%A %-d %B}. Trainers can't book sessions that haven't been "
                     "paid for, so the gym is never owed for training already given.")
        c1, c2 = st.columns([1.3, 1.3], vertical_alignment="bottom")
        how = c1.selectbox("Paid by", ["Cash", "Bank transfer", "POS card"], key=f"ptp_how_{member_id}")
        if c2.button(f"Record ₦{nxt:,.0f} paid", type="primary", key=f"ptp_pay_{member_id}", use_container_width=True):
            now = pay_pt_part(supabase, gym_id, p, nxt, how)
            gw.bump_data_version()
            st.session_state["profile_flash"] = f"PT part recorded. {now} of {p['sessions']} sessions now paid for."
            st.rerun()
        if st.button("Stop the PT plan", type="tertiary", key=f"ptp_stop_{member_id}"):
            supabase.table("payment_plans").update({"status": "cancelled"}).eq("id", p["id"]).execute()
            st.session_state["profile_flash"] = "PT plan stopped. Sessions already paid for can still be used."
            st.rerun()
        return
    with st.expander("Sell personal training in parts"):
        st.caption("For members who can't pay for a PT package at once. They pay before they train: each part "
                   "unlocks its share of sessions, so if they stop paying, they've only had what they paid for.")
        c1, c2 = st.columns(2)
        sessions = c1.number_input("Sessions in the package", min_value=2, max_value=200, value=12, step=1,
                                   key=f"ptn_s_{member_id}")
        total = c2.number_input("Package price (₦)", min_value=0.0, step=5000.0, value=0.0, format="%.0f",
                                key=f"ptn_t_{member_id}")
        c3, c4 = st.columns(2)
        every = c3.radio("Parts paid", list(EVERY), format_func=EVERY.get, horizontal=True, key=f"ptn_e_{member_id}")
        parts = c4.number_input("How many parts", min_value=2, max_value=52, value=4, key=f"ptn_p_{member_id}")
        if total > 0:
            st.caption(f"{int(parts)} parts of about ₦{total / parts:,.0f}. Each unlocks about "
                       f"{sessions / parts:.0f} session{'s' if round(sessions / parts) != 1 else ''}.")
        first = st.checkbox("They're paying the first part now", value=True, key=f"ptn_f_{member_id}")
        how = st.selectbox("First part paid by", ["Cash", "Bank transfer", "POS card"], key=f"ptn_h_{member_id}",
                           disabled=not first)
        if st.button("Start PT in parts", type="primary", key=f"ptn_go_{member_id}", disabled=total <= 0):
            import gympulse_door as gdoor
            new = create_pt(supabase, gym_id, member_id, total, sessions, parts, every, by=gdoor._who())
            msg = f"PT plan started: {int(parts)} parts of ₦{float(new['part_amount']):,.0f}."
            if first:
                now = pay_pt_part(supabase, gym_id, new, next_amount(new), how)
                msg += f" First part recorded: {now} session{'s' if now != 1 else ''} can be booked."
            gw.bump_data_version()
            st.session_state["profile_flash"] = msg
            st.rerun()


def render_member_pt(sc, m):
    """Member app: PT sessions paid for and left, and paying the next part online."""
    p = active_plan(sc, m["id"], "pt")
    if not p:
        return
    used, unlocked, nxt = pt_used(sc, p), pt_unlocked(p), next_amount(p)
    left = max(0, unlocked - used)
    gw._md(f'<div class="mp2-cap">Personal training · {left} session{"s" if left != 1 else ""} ready to book</div>')
    st.caption(f"Paid {p['paid_parts']} of {p['parts']} parts: {unlocked} of {p['sessions']} sessions. "
               f"Used {used}. Next part ₦{nxt:,.0f} unlocks more.")
    try:
        import gympulse_memberpay as gmp
        if gmp.gym_account(sc, m["gym_id"]) and st.button(f"Pay the next part, ₦{nxt:,.0f}", key="pt_pay",
                                                          type="primary" if left == 0 else "secondary",
                                                          use_container_width=True):
            url, msg = gmp.start_pt(sc, m, p)
            if url:
                st.link_button("Continue to Paystack", url, type="primary", use_container_width=True)
            else:
                st.info(msg)
    except Exception:
        pass


def next_amount(p):
    """The next part: equal parts, with the last one making up the exact total."""
    left = float(p["total"]) - float(p["part_amount"]) * int(p["paid_parts"])
    return round(max(0.0, min(float(p["part_amount"]), left) if int(p["paid_parts"]) < int(p["parts"]) - 1 else left), 2)


def part_days(p, n):
    """Days part n adds: the plan's days shared out exactly (365 in 12 parts: 30 or 31 each, 365 in total)."""
    total = gw.PLAN_DAYS.get(gw.plan_name(p["plan"]), int(p["days_each"]) * int(p["parts"]))
    k = int(p["parts"])
    return max(1, round(total * n / k) - round(total * (n - 1) / k))


def _add(d, every, n=1):
    if every == "week":
        return d + timedelta(days=7 * n)
    return (pd.Timestamp(d) + pd.DateOffset(months=n)).date()


def create(client, gym_id, member_id, plan, total, parts, every, note="", by=""):
    plan = gw.plan_name(plan)
    days_each = max(1, round(gw.PLAN_DAYS[plan] / int(parts)))
    row = {"gym_id": gym_id, "member_id": member_id, "plan": plan, "total": round(float(total), 2),
           "parts": int(parts), "every": every, "part_amount": round(float(total) / int(parts), 0),
           "days_each": days_each, "paid_parts": 0, "next_due": gw.today_local().isoformat(),
           "note": note or None, "created_by": by or None}
    return (client.table("payment_plans").insert(row).execute().data or [row])[0]


def pay_part(client, gym_id, p, name, amount, method, current_end=None, note=""):
    """Record one part: payment saved, plan end moved forward by the part's days, plan advanced.
    Returns the member's new plan end."""
    import gympulse_revenue as grev
    today = gw.today_local()
    if current_end is None:
        rows = (client.table("members").select("membership_end").eq("id", p["member_id"]).limit(1)
                .execute().data or [{}])
        raw = rows[0].get("membership_end")
        current_end = date.fromisoformat(str(raw)[:10]) if raw else None
    start = current_end if current_end and current_end >= today else today
    n = int(p["paid_parts"]) + 1
    new_end = start + timedelta(days=part_days(p, n))
    grev.record_payment(client, gym_id, p["member_id"], name, float(amount), p["plan"], start, method=method,
                        current_end=current_end, act=True, end=new_end,
                        note=(note + " " if note else "") + f"Part {n} of {p['parts']}")
    done = n >= int(p["parts"])
    client.table("payment_plans").update({
        "paid_parts": n, "status": "done" if done else "active",
        "next_due": _add(date.fromisoformat(str(p["next_due"])[:10]), p["every"]).isoformat()}).eq("id", p["id"]).execute()
    return new_end


def dependants(client, payer_id):
    try:
        return (client.table("members").select("id, full_name, membership_end, archived").eq("payer_id", payer_id)
                .execute().data or [])
    except Exception:
        return []


# ------------------------------------------------------------------ the member profile (Membership tab)
def render_profile(supabase, gym_id, member_id, name, fee, plan_now, members):
    p = active_plan(supabase, member_id)
    st.markdown('<div class="section-label">Pay in parts</div>', unsafe_allow_html=True)
    if p is None:
        try:
            supabase.table("payment_plans").select("id").limit(1).execute()
        except Exception:
            st.caption("Pay in parts needs a one-time database update: sql/phase59_pay_parts.sql.")
            return
    if p:
        nxt = next_amount(p)
        due = date.fromisoformat(str(p["next_due"])[:10])
        late = due < gw.today_local()
        st.markdown(f"**{p['plan']} plan, ₦{float(p['total']):,.0f} in {p['parts']} parts** "
                    f"({EVERY[p['every']].lower()}). Paid {p['paid_parts']} of {p['parts']}.")
        st.caption(f"Next part: ₦{nxt:,.0f}, due {due:%A %-d %B}" + (" (late: the door rules apply once their plan "
                   "end passes)" if late else "") + ". Each part adds "
                   f"about {p['days_each']} days to their plan. Their own pay link charges the next part, and a saved card "
                   "or bank mandate is charged automatically on the due date.")
        c1, c2, c3 = st.columns([1.3, 1.3, 1], vertical_alignment="bottom")
        how = c1.selectbox("Paid by", ["Cash", "Bank transfer", "POS card"], key=f"pp_how_{member_id}")
        if c2.button(f"Record ₦{nxt:,.0f} paid", type="primary", key=f"pp_pay_{member_id}", use_container_width=True):
            new_end = pay_part(supabase, gym_id, p, name, nxt, how)
            gw.bump_data_version()
            st.session_state["profile_flash"] = f"Part {p['paid_parts'] + 1} recorded. Plan now runs to {new_end:%-d %B %Y}."
            st.rerun()
        if c3.button("Stop the plan", type="tertiary", key=f"pp_stop_{member_id}"):
            supabase.table("payment_plans").update({"status": "cancelled"}).eq("id", p["id"]).execute()
            st.session_state["profile_flash"] = "Payment plan stopped. Parts already paid stay on their account."
            st.rerun()
    else:
        with st.expander("Split a plan into parts"):
            st.caption("For members who can't pay a long plan at once. Each part they pay adds its share of days, so "
                       "they're only let in for what they've paid.")
            plans = [k for k in gw.PLAN_DAYS if gw.PLAN_DAYS[k] >= 60] or list(gw.PLAN_DAYS)
            c1, c2 = st.columns(2)
            plan = c1.selectbox("Plan", plans, index=plans.index("Yearly") if "Yearly" in plans else 0,
                                key=f"pp_plan_{member_id}")
            default_total = float(fee or 0) * gw.PLAN_MONTHS[gw.plan_name(plan)]
            total = c2.number_input("Total price (₦)", min_value=0.0, step=5000.0, value=default_total,
                                    format="%.0f", key=f"pp_total_{member_id}_{plan}")
            c3, c4 = st.columns(2)
            every = c3.radio("Parts paid", list(EVERY), format_func=EVERY.get, horizontal=True,
                             key=f"pp_every_{member_id}")
            max_parts = 52 if every == "week" else 12
            days = gw.PLAN_DAYS[gw.plan_name(plan)]
            natural = max(2, min(max_parts, round(days / 7) if every == "week" else round(days / 30)))
            parts = c4.number_input("How many parts", min_value=2, max_value=max_parts, value=natural,
                                    key=f"pp_parts_{member_id}_{plan}_{every}")
            if total > 0:
                st.caption(f"{int(parts)} parts of about ₦{total / parts:,.0f}, each adding "
                           f"about {round(gw.PLAN_DAYS[gw.plan_name(plan)] / parts)} days.")
            first = st.checkbox("They're paying the first part now", value=True, key=f"pp_first_{member_id}")
            how = st.selectbox("First part paid by", ["Cash", "Bank transfer", "POS card"], key=f"pp_fhow_{member_id}",
                               disabled=not first)
            if st.button("Start the payment plan", type="primary", key=f"pp_go_{member_id}", disabled=total <= 0):
                import gympulse_door as gdoor
                new = create(supabase, gym_id, member_id, plan, total, parts, every, by=gdoor._who())
                msg = f"Payment plan started: {int(parts)} parts of ₦{float(new['part_amount']):,.0f}."
                if first:
                    end = pay_part(supabase, gym_id, new, name, next_amount(new), how)
                    msg += f" First part recorded; plan runs to {end:%-d %B %Y}."
                gw.bump_data_version()
                st.session_state["profile_flash"] = msg
                st.rerun()

    render_pt(supabase, gym_id, member_id, name)

    # one payer for a family
    st.markdown('<div class="section-label">Who pays</div>', unsafe_allow_html=True)
    try:
        row = (supabase.table("members").select("payer_id").eq("id", member_id).limit(1).execute().data or [{}])[0]
    except Exception:
        st.caption("Family payers need sql/phase59_pay_parts.sql.")
        return
    others = members[members["id"] != member_id] if len(members) else members
    names = dict(zip(others["id"], others["full_name"])) if len(others) else {}
    opts = [None] + list(names)
    cur = row.get("payer_id") if row.get("payer_id") in names else None
    pick = st.selectbox("Paid for by", opts, index=opts.index(cur), key=f"pp_payer_{member_id}",
                        format_func=lambda i: "Themselves" if i is None else names.get(i, ""),
                        help="A parent or spouse who pays for them. The payer's renewal link renews everyone they "
                             "pay for in one payment.")
    if pick != cur:
        supabase.table("members").update({"payer_id": pick}).eq("id", member_id).eq("gym_id", gym_id).execute()
        gw.bump_data_version()
        st.session_state["profile_flash"] = (f"{names.get(pick)} now pays for {name.split(' ')[0]}." if pick
                                             else f"{name.split(' ')[0]} pays for themselves.")
        st.rerun()
    deps = [d for d in dependants(supabase, member_id) if not d.get("archived")]
    if deps:
        st.caption("Pays for: " + ", ".join(gw._text(d.get("full_name")) for d in deps)
                   + ". Their renewal link includes everyone renewing within 14 days.")
