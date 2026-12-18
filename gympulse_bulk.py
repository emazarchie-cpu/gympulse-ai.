"""GymPulse AI · Bulk actions for the Action Centre: one tap for the whole to-do list.

* Share out: unassigned plays are shared evenly between the staff names in the automation settings.
* Plays not sent yet go out with today's messages (gympulse_autopilot.py), which the owner approves or is told
  about, so nobody sends in bulk by hand. pending() and _members() are used there.
"""

import streamlit as st

import gympulse_workspaces as gw

RENEWAL_DAYS = 14


def pending(actions):
    """Open plays not sent yet (To start / In progress without a contact)."""
    if actions is None or actions.empty:
        return []
    rows = actions.to_dict("records")
    return [a for a in rows if gw._blank(a.get("archived_at"))
            and gw.action_stage(a) in ("Started", "In progress")]


def _members(supabase, gym_id):
    """Member records with plan and end date, plus the facts a message may use (from the Action Centre)."""
    import gympulse_grow as gg
    df = gg._members(supabase, gym_id)
    facts = (st.session_state.get("_play_ctx") or {}).get("contacts") or {}
    out = {}
    for m in (df.to_dict("records") if not df.empty else []):
        f = facts.get(m["id"]) or {}
        m["days_since_last_visit"] = f.get("days_away")
        m["_ctx"] = f or gw.member_message_ctx(m)
        out[m["id"]] = m
    return out


def render_bar(supabase, gym_id, actions):
    """The bulk bar above the board."""
    plays = pending(actions)
    import gympulse_automation as ga
    staff = ga.staff_list()
    unassigned = [a for a in plays if not ga.assigned_to(a)] if staff else []
    if not plays:
        return
    if not (staff and unassigned):
        return                                       # unsent plays go with today's messages (gympulse_autopilot)
    with st.container(border=True, key="bulk_bar"):
        c1, c2 = st.columns([2, 1.2], vertical_alignment="center")
        gw._md(f'<div class="why">{len(unassigned)} play{"s" if len(unassigned) != 1 else ""} not shared out yet. '
               f'Their messages go with today\'s messages.</div>', c1)
        if staff and unassigned:
            if c2.button(f"Share {len(unassigned)} between staff", icon=":material/group:", key="bulk_share",
                         use_container_width=True):
                n = share_out(supabase, unassigned, staff)
                st.session_state["ac_flash"] = f"Shared {n} play{'s' if n != 1 else ''} between {', '.join(staff)}."
                st.rerun()


def share_out(supabase, plays, staff):
    import gympulse_automation as ga
    load = {s: 0 for s in staff}
    n = 0
    for a in plays:
        who = min(load, key=load.get)
        try:
            ga.assign(supabase, a["id"], who, gw._text(a.get("note")))
            load[who] += 1
            n += 1
        except Exception:
            continue
    gw.bump_data_version()
    return n
