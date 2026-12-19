"""Founder-facing CRM for GymPulse AI sales prospects."""
from datetime import datetime, date, time, timedelta
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st

TZ = ZoneInfo("Africa/Lagos")
STAGES = ["Identified", "Contacted", "Conversation", "Demo booked", "Demo completed", "Trial active", "Won", "Not now", "Lost"]
ACTIVITIES = [
    ("outreach", "Call / message sent"), ("meaningful_conversation", "Meaningful conversation"),
    ("demo_booked", "Demo booked"), ("demo_completed", "Demo completed"),
    ("trial_activated", "30-day trial activated"), ("follow_up", "Follow-up completed"),
    ("conversion", "Became a paying customer"),
]


def _rows(value):
    return value or []


def _today():
    return datetime.now(TZ).date()


def _date(value):
    try:
        return pd.to_datetime(value).date() if value else None
    except Exception:
        return None


def _log(db, partner_id, prospect_id, kind, notes):
    db.table("sales_activities").insert({
        "partner_user_id": partner_id, "prospect_id": prospect_id,
        "activity_date": _today().isoformat(), "activity_type": kind,
        "notes": (notes or "").strip() or None,
    }).execute()


def render_admin_crm(db):
    st.divider()
    st.markdown("## Sales CRM")
    st.caption("Manage gym prospects, ownership, pipeline progress and next actions in one place.")
    try:
        partners = _rows(db.table("sales_partners").select("user_id,full_name,email,status").order("full_name").execute().data)
        prospects = _rows(db.table("sales_prospects").select("*").order("updated_at", desc=True).execute().data)
    except Exception as error:
        st.error("The CRM could not load sales records: " + str(error)[:180])
        return

    names = {p["user_id"]: p.get("full_name") or p.get("email") or "Sales partner" for p in partners}
    today = _today()
    open_rows = [p for p in prospects if p.get("status") not in ("Won", "Lost")]
    due = [p for p in open_rows if _date(p.get("next_follow_up_at")) == today]
    overdue = [p for p in open_rows if _date(p.get("next_follow_up_at")) and _date(p.get("next_follow_up_at")) < today]
    metrics = [
        ("All prospects", len(prospects)), ("Open pipeline", len(open_rows)),
        ("Demos", sum(p.get("status") in ("Demo booked", "Demo completed") for p in prospects)),
        ("Active trials", sum(p.get("status") == "Trial active" for p in prospects)),
        ("Paying gyms", sum(p.get("status") == "Won" for p in prospects)),
    ]
    import gympulse_workspaces as gw
    hints = {"All prospects": "Every gym added", "Open pipeline": "Not won or lost",
             "Demos": "Booked or done", "Active trials": "On the 30 free days", "Paying gyms": "Won"}
    tones = {"Paying gyms": "lime", "Active trials": "amber"}
    gw.kpi_row([(label, value, tones.get(label, "cyan"), hints[label]) for label, value in metrics])

    left, right = st.columns(2)
    with left:
        st.markdown("#### Follow-ups due today")
        if due:
            gw.table([{"Gym": p.get("gym_name"), "Partner": names.get(p.get("partner_user_id"), "Unknown")}
                      for p in due[:8]])
        else:
            st.caption("No follow-ups due today.")
    with right:
        st.markdown("#### Overdue follow-ups")
        if overdue:
            gw.table([{"Gym": p.get("gym_name"), "Due since": _date(p.get("next_follow_up_at")).strftime("%-d %b")}
                      for p in overdue[:8]])
        else:
            st.caption("No overdue follow-ups.")

    with st.expander("Add a prospect", expanded=False):
        if not partners:
            st.info("Create a sales partner account before assigning a prospect.")
        else:
            partner_options = {f"{p.get('full_name') or p.get('email')} · {p['user_id'][:8]}": p for p in partners}
            with st.form("sales_crm_add", border=True):
                gym = st.text_input("Gym name *")
                owner_label = st.selectbox("Assign to", list(partner_options))
                city = st.text_input("Location / city")
                contact = st.text_input("Contact person")
                role = st.text_input("Contact role")
                phone = st.text_input("Phone / WhatsApp")
                email = st.text_input("Email")
                source = st.selectbox("Lead source", ["Founder sourced", "Instagram", "Google", "Referral", "Walk-in", "Cold outreach", "Other"])
                pain = st.text_area("Known challenge / pain point")
                notes = st.text_area("Discovery notes")
                submit = st.form_submit_button("Add prospect", type="primary", use_container_width=True)
            if submit:
                if not gym.strip():
                    st.error("Enter the gym name.")
                else:
                    duplicate = next((p for p in prospects if (p.get("gym_name") or "").strip().casefold() == gym.strip().casefold()
                                      and (p.get("city") or "").strip().casefold() == city.strip().casefold()), None)
                    if duplicate:
                        st.warning(f"Possible duplicate: {duplicate.get('gym_name')} · {duplicate.get('city') or 'Location not set'}. Open the existing record instead.")
                    else:
                        owner = partner_options[owner_label]
                        row = {"partner_user_id": owner["user_id"], "gym_name": gym.strip(), "city": city.strip() or None,
                               "contact_name": contact.strip() or None, "contact_role": role.strip() or None,
                               "phone": phone.strip() or None, "email": email.strip() or None, "source": source,
                               "status": "Identified", "pain_points": pain.strip() or None,
                               "conversation_notes": notes.strip() or None}
                        try:
                            created = _rows(db.table("sales_prospects").insert(row).execute().data)
                            if created:
                                _log(db, owner["user_id"], created[0]["id"], "outreach", "Prospect added to CRM by founder.")
                            st.success("Prospect added and assigned.")
                            st.rerun()
                        except Exception as error:
                            st.error("Could not add prospect: " + str(error)[:180])

    st.markdown("### Pipeline")
    f1, f2, f3 = st.columns([1.5, 1, 1])
    term = f1.text_input("Search gym, contact, email or phone", key="sales_crm_search")
    stage = f2.selectbox("Stage", ["All stages"] + STAGES, key="sales_crm_stage")
    owner = f3.selectbox("Owner", ["All partners"] + list(names), format_func=lambda x: "All partners" if x == "All partners" else names.get(x, x), key="sales_crm_owner")
    filtered = prospects
    if stage != "All stages":
        filtered = [p for p in filtered if p.get("status") == stage]
    if owner != "All partners":
        filtered = [p for p in filtered if p.get("partner_user_id") == owner]
    if term.strip():
        q = term.strip().casefold()
        filtered = [p for p in filtered if q in " ".join(str(p.get(k) or "") for k in ("gym_name", "city", "contact_name", "contact_role", "email", "phone")).casefold()]

    if not filtered:
        st.info("No prospects match these filters.")
        return
    export = pd.DataFrame([{"Gym": p.get("gym_name"), "Location": p.get("city"), "Contact": p.get("contact_name"),
                            "Role": p.get("contact_role"), "Phone": p.get("phone"), "Email": p.get("email"),
                            "Stage": p.get("status"), "Owner": names.get(p.get("partner_user_id"), "Unknown"),
                            "Source": p.get("source"), "Next follow-up": p.get("next_follow_up_at"),
                            "Pain point": p.get("pain_points"), "Notes": p.get("conversation_notes")} for p in filtered])
    st.download_button("Export filtered pipeline (CSV)", export.to_csv(index=False).encode("utf-8-sig"),
                       file_name="gympulse-sales-pipeline.csv", mime="text/csv", key="sales_crm_export")

    for p in filtered:
        pid = p["id"]
        old_owner = p.get("partner_user_id")
        owner_name = names.get(old_owner, "Unknown partner")
        with st.expander(f"{p.get('gym_name', 'Unnamed gym')} · {p.get('status', 'Identified')} · {owner_name}"):
            contact_line = " · ".join(x for x in (p.get("city"), p.get("contact_name"), p.get("contact_role"), p.get("phone"), p.get("email")) if x)
            st.caption(contact_line or "No contact details recorded.")
            if p.get("pain_points"):
                st.markdown("**Challenge:** " + str(p["pain_points"]))
            if p.get("ideal_solution"):
                st.markdown("**Desired outcome:** " + str(p["ideal_solution"]))
            with st.form("sales_crm_edit_" + str(pid)):
                c1, c2 = st.columns(2)
                new_stage = c1.selectbox("Pipeline stage", STAGES, index=STAGES.index(p["status"]) if p.get("status") in STAGES else 0)
                owner_locked = bool(p.get("gym_id")) or p.get("status") == "Won"
                partner_ids = [old_owner] if owner_locked and old_owner else [x["user_id"] for x in partners]
                owner_index = partner_ids.index(old_owner) if old_owner in partner_ids else 0
                new_owner = c2.selectbox("Assigned partner", partner_ids, index=owner_index, format_func=lambda x: names.get(x, x), disabled=owner_locked)
                if owner_locked:
                    st.caption("Ownership is locked because this prospect is linked to a gym account or marked as converted. Use the attribution review process for any correction.")
                follow = st.date_input("Next follow-up", value=_date(p.get("next_follow_up_at")) or today, key="sales_crm_date_" + str(pid))
                new_contact = st.text_input("Contact person", value=p.get("contact_name") or "")
                new_phone = st.text_input("Phone / WhatsApp", value=p.get("phone") or "")
                new_email = st.text_input("Email", value=p.get("email") or "")
                new_notes = st.text_area("Conversation notes", value=p.get("conversation_notes") or "")
                save = st.form_submit_button("Save CRM record", type="primary")
            if save:
                if new_stage == "Won" and p.get("status") != "Won":
                    verified = _rows(db.table("sales_commissions").select("id").eq("prospect_id", pid).eq("payment_verified", True).limit(1).execute().data)
                    if not verified:
                        st.error("A prospect can only be marked Won after a successful subscription payment has been verified and recorded.")
                        st.stop()
                patch = {"status": new_stage, "partner_user_id": new_owner,
                         "next_follow_up_at": datetime.combine(follow, time(9), TZ).isoformat(),
                         "contact_name": new_contact.strip() or None, "phone": new_phone.strip() or None,
                         "email": new_email.strip() or None, "conversation_notes": new_notes.strip() or None,
                         "updated_at": datetime.now(TZ).isoformat()}
                try:
                    db.table("sales_prospects").update(patch).eq("id", pid).execute()
                    event = {"Contacted": "outreach", "Conversation": "meaningful_conversation", "Demo booked": "demo_booked",
                             "Demo completed": "demo_completed", "Trial active": "trial_activated", "Won": "conversion"}.get(new_stage)
                    if new_stage != p.get("status") and event:
                        _log(db, new_owner, pid, event, "Founder updated pipeline stage to " + new_stage + ".")
                    if new_owner != old_owner:
                        _log(db, new_owner, pid, "follow_up", "Lead reassigned by founder from " + owner_name + ".")
                    st.success("CRM record updated.")
                    st.rerun()
                except Exception as error:
                    st.error("Could not update record: " + str(error)[:180])

            with st.form("sales_crm_activity_" + str(pid)):
                kind = st.selectbox("Log an activity", ACTIVITIES, format_func=lambda x: x[1], key="sales_crm_kind_" + str(pid))
                detail = st.text_area("Activity details / next step", key="sales_crm_detail_" + str(pid))
                log = st.form_submit_button("Log activity")
            if log:
                try:
                    _log(db, old_owner, pid, kind[0], detail)
                    st.success("Activity added.")
                    st.rerun()
                except Exception as error:
                    st.error("Could not log activity: " + str(error)[:160])

            history = _rows(db.table("sales_activities").select("activity_date,activity_type,notes")
                            .eq("prospect_id", pid).order("created_at", desc=True).limit(8).execute().data)
            st.markdown("**Recent activity**")
            if history:
                for item in history:
                    label = dict(ACTIVITIES).get(item.get("activity_type"), item.get("activity_type", "Activity"))
                    st.markdown(f"- **{label}** · {item.get('activity_date', '')}" + (f" — {item['notes']}" if item.get("notes") else ""))
            else:
                st.caption("No activity recorded yet.")
