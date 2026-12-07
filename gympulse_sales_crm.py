"""Founder-facing CRM for the GymPulse AI sales pipeline.

Uses the existing sales_prospects and sales_activities tables so CRM records
remain connected to partner attribution, milestones and verified commissions.
"""
from datetime import datetime, date, time, timedelta
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st

TZ = ZoneInfo("Africa/Lagos")
STAGES = ["Identified", "Contacted", "Conversation", "Demo booked", "Demo completed", "Trial active", "Won", "Not now", "Lost"]
ACTIVITIES = [
    ("outreach", "Call / message sent"),
    ("meaningful_conversation", "Meaningful conversation"),
    ("demo_booked", "Demo booked"),
    ("demo_completed", "Demo completed"),
    ("trial_activated", "30-day trial activated"),
    ("follow_up", "Follow-up completed"),
    ("conversion", "Became a paying customer"),
]


def _rows(value):
    return value or []


def _today():
    return datetime.now(TZ).date()


def _date_value(value):
    if not value:
        return None
    try:
        return pd.to_datetime(value).date()
    except Exception:
        return None


def _activity(db, partner_id, prospect_id, kind, notes):
    db.table("sales_activities").insert({
        "partner_user_id": partner_id,
        "prospect_id": prospect_id,
        "activity_date": _today().isoformat(),
        "activity_type": kind,
        "notes": (notes or "").strip() or None,
    }).execute()


def render_admin_crm(db):
    """Render a practical, founder-only CRM panel inside Internal Sales."""
    st.divider()
    st.markdown("## Sales CRM")
    st.caption("One place to review gym prospects, ownership, pipeline progress and the next action.")

    try:
        partners = _rows(db.table("sales_partners").select("user_id,full_name,email,status").order("full_name").execute().data)
        prospects = _rows(db.table("sales_prospects").select("*").order("updated_at", desc=True).execute().data)
    except Exception as error:
        st.error("The CRM could not load sales records: " + str(error)[:180])
        return

    partner_names = {p["user_id"]: p.get("full_name") or p.get("email") or "Sales partner" for p in partners}
    today = _today()
    open_rows = [p for p in prospects if p.get("status") not in ("Won", "Lost")]
    due_rows = [p for p in open_rows if _date_value(p.get("next_follow_up_at")) == today]
    overdue_rows = [p for p in open_rows if (_date_value(p.get("next_follow_up_at")) or today) < today]
    won_rows = [p for p in prospects if p.get("status") == "Won"]
    demos = [p for p in prospects if p.get("status") in ("Demo booked", "Demo completed")]
    trials = [p for p in prospects if p.get("status") == "Trial active"]

    cols = st.columns(5)
    for col, label, value in zip(cols, ["All prospects", "Open pipeline", "Demos", "Active trials", "Paying gyms"], [len(prospects), len(open_rows), len(demos), len(trials), len(won_rows)]):
        col.metric(label, value)

    task_col1, task_col2 = st.columns(2)
    with task_col1:
        st.markdown("### Follow-ups due today")
        if due_rows:
            for p in due_rows[:8]:
                st.markdown(f"**{p.get('gym_name')}** · {partner_names.get(p.get('partner_user_id'), 'Unassigned')}")
        else:
            st.caption("No follow-ups due today.")
    with task_col2:
        st.markdown("### Overdue follow-ups")
        if overdue_rows:
            for p in overdue_rows[:8]:
                due = _date_value(p.get("next_follow_up_at"))
                st.markdown(f"**{p.get('gym_name')}** · overdue since {due.strftime('%d %b') if due else 'date unavailable'}")
        else:
            st.caption("No overdue follow-ups.")

    with st.expander("Add a prospect to the CRM", expanded=False):
        if not partners:
            st.info("Create a sales partner account before assigning a prospect.")
        else:
            options = {f"{p.get('full_name') or p.get('email')} · {p['user_id'][:8]}": p for p in partners}
            with st.form("sales_crm_add_prospect", border=True):
                gym_name = st.text_input("Gym name *")
                owner_label = st.selectbox("Assign to sales partner", list(options))
                city = st.text_input("Location / city")
                contact_name = st.text_input("Contact person")
                contact_role = st.text_input("Contact role")
                phone = st.text_input("Phone / WhatsApp")
                email = st.text_input("Email")
                source = st.selectbox("Lead source", ["Founder sourced", "Instagram", "Google", "Referral", "Walk-in", "Cold outreach", "Other"])
                pain = st.text_area("Known challenge / pain point")
                notes = st.text_area("Discovery notes")
                create = st.form_submit_button("Add prospect", type="primary", use_container_width=True)
            if create:
                if not gym_name.strip():
                    st.error("Enter the gym name.")
                else:
                    duplicate = next((p for p in prospects if (p.get("gym_name") or "").strip().casefold() == gym_name.strip().casefold()
                                      and (p.get("city") or "").strip().casefold() == city.strip().casefold()), None)
                    if duplicate:
                        st.warning("A prospect with the same gym name and location already exists: " + str(duplicate.get("gym_name")) + ". Open that record instead of creating a duplicate.")
                    else:
                        owner = options[owner_label]
                        payload = {
                            "partner_user_id": owner["user_id"], "gym_name": gym_name.strip(),
                            "city": city.strip() or None, "contact_name": contact_name.strip() or None,
                            "contact_role": contact_role.strip() or None, "phone": phone.strip() or None,
                            "email": email.strip() or None, "source": source,
                            "status": "Identified", "pain_points": pain.strip() or None,
                            "conversation_notes": notes.strip() or None,
                        }
                        try:
                            created = _rows(db.table("sales_prospects").insert(payload).execute().data)
                            if created:
                                _activity(db, owner["user_id"], created[0]["id"], "outreach", "Prospect added to CRM by founder.")
                            st.success("Prospect added and assigned to " + partner_names.get(owner["user_id"], "the selected partner") + ".")
                            st.rerun()
                        except Exception as error:
                            st.error("Could not create prospect: " + str(error)[:180])

    st.markdown("### Pipeline")
    filter_cols = st.columns([1.5, 1, 1])
    search = filter_cols[0].text_input("Search gym, contact, email or phone", key="sales_crm_search")
    stage_filter = filter_cols[1].selectbox("Stage", ["All stages"] + STAGES, key="sales_crm_stage")
    owner_filter = filter_cols[2].selectbox("Owner", ["All partners"] + list(partner_names), format_func=lambda x: "All partners" if x == "All partners" else partner_names.get(x, x), key="sales_crm_owner")
    filtered = prospects
    if stage_filter != "All stages":
        filtered = [p for p in filtered if p.get("status") == stage_filter]
    if owner_filter != "All partners":
        filtered = [p for p in filtered if p.get("partner_user_id") == owner_filter]
    if search.strip():
        term = search.strip().casefold()
        filtered = [p for p in filtered if term in " ".join(str(p.get(k) or "") for k in ("gym_name", "city", "contact_name", "contact_role", "email", "phone")).casefold()]

    if filtered:
        export = pd.DataFrame([{
            "Gym": p.get("gym_name"), "Location": p.get("city"), "Contact": p.get("contact_name"),
            "Role": p.get("contact_role"), "Phone": p.get("phone"), "Email": p.get("email"),
            "Stage": p.get("status"), "Owner": partner_names.get(p.get("partner_user_id"), "Unknown"),
            "Source": p.get("source"), "Next follow-up": p.get("next_follow_up_at"),
            "Pain point": p.get("pain_points"), "Notes": p.get("conversation_notes"),
        } for p in filtered])
        st.download_button("Export filtered pipeline (CSV)", export.to_csv(index=False).encode("utf-8-sig"),
                           file_name="gympulse-sales-pipeline.csv", mime="text/csv", key="sales_crm_export")
        for p in filtered:
            owner_id = p.get("partner_user_id")
            owner_name = partner_names.get(owner_id, "Unknown partner")
            title = f"{p.get('gym_name', 'Unnamed gym')} · {p.get('status', 'Identified')} · {owner_name}"
            with st.expander(title):
                meta = " · ".join(x for x in [p.get("city"), p.get("contact_name"), p.get("contact_role"), p.get("phone"), p.get("email")] if x)
                st.caption(meta or "No contact details recorded.")
                if p.get("pain_points"):
                    st.markdown("**Challenge:** " + str(p["pain_points"]))
                if p.get("ideal_solution"):
                    st.markdown("**Desired outcome:** " + str(p["ideal_solution"]))
                if p.get("conversation_notes"):
                    st.markdown("**Discovery notes:** " + str(p["conversation_notes"]))

                with st.form("sales_crm_edit_" + str(p["id"])):
                    e1, e2 = st.columns(2)
                    new_stage = e1.selectbox("Pipeline stage", STAGES, index=STAGES.index(p["status"]) if p.get("status") in STAGES else 0)
                    owner_ids = [x["user_id"] for x in partners]
                    owner_index = owner_ids.index(owner_id) if owner_id in owner_ids else 0
                    new_owner = e2.selectbox("Assigned partner", owner_ids, index=owner_index,
                                             format_func=lambda x: partner_names.get(x, x))
                    follow_date = st.date_input("Next follow-up", value=_date_value(p.get("next_follow_up_at")) or today,
                                                key="sales_crm_due_" + str(p["id"]))
                    new_contact = st.text_input("Contact person", value=p.get("contact_name") or "")
                    new_phone = st.text_input("Phone / WhatsApp", value=p.get("phone") or "")
                    new_email = st.text_input("Email", value=p.get("email") or "")
                    new_notes = st.text_area("Conversation notes", value=p.get("conversation_notes") or "")
                    save = st.form_submit_button("Save CRM record", type="primary")
                if save:
                    patch = {
                        "status": new_stage, "partner_user_id": new_owner,
                        "next_follow_up_at": datetime.combine(follow_date, time(9), TZ).isoformat(),
                        "contact_name": new_contact.strip() or None, "phone": new_phone.strip() or None,
                        "email": new_email.strip() or None, "conversation_notes": new_notes.strip() or None,
                        "updated_at": datetime.now(TZ).isoformat(),
                    }
                    try:
                        db.table("sales_prospects").update(patch).eq("id", p["id"]).execute()
                        if new_stage != p.get("status"):
                            event = {"Contacted": "outreach", "Conversation": "meaningful_conversation",
                                     "Demo booked": "demo_booked", "Demo completed": "demo_completed",
                                     "Trial active": "trial_activated", "Won": "conversion"}.get(new_stage)
                            if event:
                                _activity(db, new_owner, p["id"], event, "Founder updated pipeline stage to " + new_stage + ".")
                        if new_owner != owner_id:
                            _activity(db, new_owner, p["id"], "follow_up", "Lead reassigned by founder from " + owner_name + ".")
                        st.success("CRM record updated.")
                        st.rerun()
                    except Exception as error:
                        st.error("Could not update this record: " + str(error)[:180])

                with st.form("sales_crm_log_" + str(p["id"])):
                    activity_kind = st.selectbox("Log an activity", ACTIVITIES, format_func=lambda x: x[1], key="sales_crm_activity_kind_" + str(p["id"]))
                    activity_note = st.text_area("Activity details / next step", key="sales_crm_activity_note_" + str(p["id"]))
                    log = st.form_submit_button("Log activity")
                if log:
                    try:
                        _activity(db, owner_id, p["id"], activity_kind[0], activity_note)
                        st.success("Activity added to the prospect timeline.")
                        st.rerun()
                    except Exception as error:
                        st.error("Could not log activity: " + str(error)[:160])

                history = _rows(db.table("sales_activities").select("activity_date,activity_type,notes,created_at")
                                .eq("prospect_id", p["id"]).order("created_at", desc=True).limit(8).execute().data)
                st.markdown("**Recent activity**")
                if history:
                    for item in history:
                        label = dict(ACTIVITIES).get(item.get("activity_type"), item.get("activity_type", "Activity"))
                        st.markdown(f"- **{label}** · {item.get('activity_date', '')}" + (f" — {item['notes']}" if item.get("notes") else ""))
                else:
                    st.caption("No activity recorded yet.")
    else:
        st.info("No prospects match these filters.")
