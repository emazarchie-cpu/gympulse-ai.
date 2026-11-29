"""GymPulse AI · Plan builder: the gym's own plans (sql/phase71_plan_builder.sql).

Each plan has a name ("Monthly Premium", "Weekend only", "10-class pack"), a length that renews like the
standard plans (Monthly, Quarterly, ...), a price, when the member may come in (any time, weekdays, weekends,
or off-peak hours: the door enforces it through door_verdict), an optional class pack (credits used one booking
at a time in the member app, refilled each time they pay), and whether it's valid at every branch.

Settings → Plans: create and edit. Member profile → Membership: give the member a plan.
"""
from datetime import time

import streamlit as st

import gympulse_workspaces as gw

ACCESS = {"any": "Any time", "weekdays": "Weekdays only (Mon to Fri)", "weekends": "Weekends only (Sat and Sun)",
          "offpeak": "Off-peak hours only"}
LENGTHS = ["Daily", "Weekly", "2 weeks", "Monthly", "2 months", "Quarterly", "6 months", "Yearly"]


def load(client, gym_id, active=True):
    try:
        q = client.table("gym_plans").select("*").eq("gym_id", gym_id)
        if active:
            q = q.eq("active", True)
        return q.order("price").execute().data or []
    except Exception:
        return None


def get(client, plan_id):
    if not plan_id:
        return None
    try:
        return (client.table("gym_plans").select("*").eq("id", plan_id).limit(1).execute().data or [None])[0]
    except Exception:
        return None


def describe(p):
    bits = [p["length"].lower() if p["length"] != "Daily" else "day pass", f"₦{float(p['price']):,.0f}"]
    if p["access"] == "offpeak" and p.get("offpeak_start") and p.get("offpeak_end"):
        a = time.fromisoformat(str(p["offpeak_start"])[:8])
        b = time.fromisoformat(str(p["offpeak_end"])[:8])
        bits.append(f"{a:%-I:%M%p}–{b:%-I:%M%p}".lower())
    elif p["access"] != "any":
        bits.append(ACCESS[p["access"]].split(" (")[0].lower())
    if p.get("class_credits"):
        bits.append(f"{p['class_credits']} classes")
    if p.get("all_branches"):
        bits.append("all branches")
    return ", ".join(bits)


def refill_credits(client, member_id):
    """After a payment: a class-pack member gets their classes back."""
    try:
        m = (client.table("members").select("plan_id").eq("id", member_id).limit(1).execute().data or [{}])[0]
        p = get(client, m.get("plan_id"))
        if p and p.get("class_credits"):
            client.table("members").update({"class_credits": int(p["class_credits"])}).eq("id", member_id).execute()
    except Exception:
        pass


def assign(client, gym_id, member_id, p):
    """Give a member a plan: their plan type and fee follow it, and a class pack starts full."""
    client.table("members").update({"plan_id": p["id"] if p else None,
                                    "class_credits": int(p["class_credits"]) if p and p.get("class_credits") else None}) \
        .eq("id", member_id).eq("gym_id", gym_id).execute()
    if p:
        try:
            client.table("member_activity").update({
                "membership_type": p["length"],
                "monthly_fee": round(float(p["price"]) / gw.PLAN_MONTHS[p["length"]], 2)}).eq("member_id", member_id) \
                .execute()
        except Exception:
            pass


# ------------------------------------------------------------------ Settings → Plans
def render_settings(supabase, gym_id):
    plans = load(supabase, gym_id)
    if plans is None:
        st.info("The plan builder needs a one-time database update: sql/phase71_plan_builder.sql.")
        return
    st.markdown("**Your plans**")
    st.caption("Your own plans, prices and rules. The door lets members in only on their plan's days and hours, "
               "and class packs count down as members book.")
    for p in plans:
        c1, c2 = st.columns([5, 1], vertical_alignment="center")
        c1.markdown(f"**{gw._esc(p['name'])}**  \n<span style='color:#93A1B8'>{gw._esc(describe(p))}</span>",
                    unsafe_allow_html=True)
        if c2.button("Remove", key=f"pl_rm_{p['id']}", type="tertiary", use_container_width=True,
                     help="Members on it keep it until they change plan; new members can't choose it."):
            supabase.table("gym_plans").update({"active": False}).eq("id", p["id"]).execute()
            st.rerun()
    if not plans:
        st.caption("No plans yet. Add your first one below, for example Monthly, Weekend only or a 10-class pack.")
    try:
        import gympulse_branches as gbr
        many = len(gbr.load(supabase, (st.session_state.get("auth_user") or {}).get("id"))) > 1
    except Exception:
        many = False
    with st.expander("Add a plan", expanded=not plans, icon=":material/add:"):
        with st.form("pl_add", clear_on_submit=True):
            name = st.text_input("Plan name", placeholder="e.g. Monthly Premium, Weekend only, 10-class pack")
            c1, c2 = st.columns(2)
            length = c1.selectbox("Length", LENGTHS, index=LENGTHS.index("Monthly"),
                                  help="How long each payment lasts before it renews.")
            price = c2.number_input("Price (₦)", min_value=0.0, step=1000.0, format="%.0f")
            access = st.radio("When they can come in", list(ACCESS), format_func=ACCESS.get, horizontal=False)
            c3, c4 = st.columns(2)
            a = c3.time_input("Off-peak from", value=time(10, 0), step=900)
            b = c4.time_input("Off-peak until", value=time(16, 0), step=900)
            credits = st.number_input("Class pack: classes included (0 = not a pack)", 0, 200, 0, 1,
                                      help="Each class booked in the member app uses one. They're topped up "
                                           "every time the member pays.")
            allb = st.checkbox("Valid at all my branches", disabled=not many,
                               help="Members on this plan can check in at any of your branches.")
            go = st.form_submit_button("Add the plan", type="primary", use_container_width=True)
        if go:
            if not name.strip():
                st.error("Give the plan a name.")
            elif access == "offpeak" and b <= a:
                st.error("Off-peak 'until' must be after 'from'.")
            else:
                supabase.table("gym_plans").insert({
                    "gym_id": gym_id, "name": name.strip()[:60], "length": length, "price": float(price),
                    "access": access, "offpeak_start": a.strftime("%H:%M") if access == "offpeak" else None,
                    "offpeak_end": b.strftime("%H:%M") if access == "offpeak" else None,
                    "class_credits": int(credits) or None, "all_branches": bool(allb and many)}).execute()
                st.session_state["settings_flash"] = f"{name.strip()} added. Give it to members on their profile."
                st.rerun()


# ------------------------------------------------------------------ member profile → Membership
def render_profile(supabase, gym_id, member_id, name):
    plans = load(supabase, gym_id)
    if not plans:
        return
    try:
        m = (supabase.table("members").select("plan_id, class_credits").eq("id", member_id).limit(1)
             .execute().data or [{}])[0]
    except Exception:
        return
    st.markdown('<div class="section-label">Plan</div>', unsafe_allow_html=True)
    by_id = {p["id"]: p for p in plans}
    opts = [None] + list(by_id)
    cur = m.get("plan_id") if m.get("plan_id") in by_id else None
    pick = st.selectbox("Their plan", opts, index=opts.index(cur), key=f"pl_pick_{member_id}",
                        format_func=lambda i: "Standard (no named plan)" if i is None
                        else f"{by_id[i]['name']}: {describe(by_id[i])}")
    if pick != cur:
        assign(supabase, gym_id, member_id, by_id.get(pick))
        gw.bump_data_version()
        st.session_state["profile_flash"] = (f"{name.split(' ')[0]} is now on {by_id[pick]['name']}." if pick
                                             else f"{name.split(' ')[0]} is back on a standard plan.")
        st.rerun()
    p = by_id.get(cur)
    if p and p.get("class_credits"):
        left = int(m.get("class_credits") or 0)
        st.caption(f"Class pack: {left} of {p['class_credits']} classes left. It's topped up when they pay.")


def credits_left(sc, member_id):
    """Classes left for a class-pack member, or None when they aren't on a pack."""
    try:
        m = (sc.table("members").select("plan_id, class_credits").eq("id", member_id).limit(1).execute().data
             or [{}])[0]
    except Exception:
        return None
    p = get(sc, m.get("plan_id"))
    if not p or not p.get("class_credits"):
        return None
    return int(m.get("class_credits") or 0)


def use_credit(sc, member_id, n=-1):
    left = credits_left(sc, member_id)
    if left is None:
        return
    sc.table("members").update({"class_credits": max(0, left + (1 if n > 0 else -1))}).eq("id", member_id).execute()
