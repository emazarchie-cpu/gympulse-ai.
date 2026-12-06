"""Shared sales milestone tracker. Equity records are founder-only and never returned to partners."""
from datetime import datetime
import pandas as pd
import streamlit as st

METRICS = {
    "gyms_identified": "Gyms identified",
    "gyms_contacted": "Gyms contacted",
    "meaningful_conversations": "Meaningful conversations",
    "demos_booked": "Demos booked",
    "demos_completed": "Demos completed",
    "trials_activated": "Trials activated",
    "conversions": "Paying conversions",
}


def _rows(query):
    return query.execute().data or []


def _lifetime_metrics(db, partner_id, fallback):
    try:
        result = db.rpc("sales_partner_lifetime_metrics", {"p_partner_user_id": partner_id}).execute().data
        return result if isinstance(result, dict) else fallback
    except Exception:
        return fallback


def render_partner(db, partner_id, weekly_metrics):
    """Partner sees only progress and approval status; no equity table is queried."""
    st.markdown("### Your milestone tracker")
    st.caption("Progress is cumulative across your time with GymPulse AI.")
    weekly_metrics = _lifetime_metrics(db, partner_id, weekly_metrics)
    try:
        rows = _rows(db.table("sales_partner_milestones").select(
            "id,milestone_key,title,description,metric_key,target_value,display_order,status"
        ).eq("partner_user_id", partner_id).order("display_order").order("created_at"))
    except Exception:
        st.info("Your milestone tracker is being set up. Your sales activity continues to be recorded.")
        return
    if not rows:
        st.caption("Your founder has not published any milestones yet.")
        return
    cols = st.columns(2)
    for index, row in enumerate(rows):
        metric = row.get("metric_key")
        current = int(weekly_metrics.get(metric, 0) or 0)
        target = int(row.get("target_value") or 1)
        ratio = min(current / target, 1.0)
        status = row.get("status") or "in_progress"
        if current >= target and status != "approved":
            badge = "Awaiting founder review"
        elif status == "approved":
            badge = "Verified achievement"
        else:
            badge = "In progress"
        with cols[index % 2]:
            with st.container(border=True):
                st.markdown("**" + str(row.get("title") or "Milestone") + "**")
                if row.get("description"):
                    st.caption(row["description"])
                st.markdown(f"**{current:,} / {target:,}** · {METRICS.get(metric, metric)}")
                st.progress(ratio)
                st.caption(badge)


def render_founder(sc, partner, weekly_metrics):
    """Founder-only management. sc must be the server-side service-role client."""
    partner_id = partner["user_id"]
    st.markdown("### Shared milestone tracker")
    st.caption("The combined founder-only option records are capped at 10%. Enter only percentages supported by the signed agreement.")
    st.caption("Progress is cumulative from recorded sales activity. Reaching a target requests review; it does not grant equity or issue options.")
    weekly_metrics = _lifetime_metrics(sc, partner_id, weekly_metrics)
    try:
        rows = _rows(sc.table("sales_partner_milestones").select("*")
                     .eq("partner_user_id", partner_id).order("display_order").order("created_at"))
    except Exception as error:
        st.error("Could not load milestones. Run sql/phase77_sales_milestones.sql first. " + str(error)[:160])
        return

    with st.expander("Create a milestone", expanded=not rows):
        with st.form("founder_create_sales_milestone_" + partner_id, border=True):
            title = st.text_input("Milestone title")
            description = st.text_area("What must be achieved?")
            metric = st.selectbox("Measure progress using", list(METRICS), format_func=lambda x: METRICS[x])
            target = st.number_input("Target", min_value=1, max_value=100000, value=5, step=1)
            order = st.number_input("Display order", min_value=0, max_value=1000, value=len(rows), step=1)
            create = st.form_submit_button("Add milestone", type="primary")
        if create:
            if not title.strip():
                st.error("Enter a milestone title.")
            else:
                key = "".join(ch.lower() if ch.isalnum() else "_" for ch in title.strip()).strip("_")
                key = "_".join(x for x in key.split("_") if x)
                try:
                    sc.table("sales_partner_milestones").insert({
                        "partner_user_id": partner_id, "milestone_key": key,
                        "title": title.strip(), "description": description.strip() or None,
                        "metric_key": metric, "target_value": int(target),
                        "display_order": int(order), "status": "in_progress"
                    }).execute()
                    st.success("Milestone published to the partner workspace.")
                    st.rerun()
                except Exception as error:
                    st.error("Could not create milestone. Check that its title/key is unique. " + str(error)[:180])

    if not rows:
        return
    st.markdown("#### Milestone progress and verification")
    for row in rows:
        current = int(weekly_metrics.get(row.get("metric_key"), 0) or 0)
        target = int(row.get("target_value") or 1)
        reached = current >= target
        with st.container(border=True):
            left, right = st.columns([2, 1])
            left.markdown("**" + row["title"] + "**")
            left.caption(f"{METRICS.get(row.get('metric_key'), row.get('metric_key'))}: {current:,} / {target:,}")
            left.progress(min(current / target, 1.0))
            status = row.get("status") or "in_progress"
            if reached and status == "in_progress":
                right.warning("Target reached · review")
            elif status == "approved":
                right.success("Founder verified")
            elif status == "pending_review":
                right.info("Pending review")
            else:
                right.caption("In progress")
            with st.expander("Founder controls · " + row["title"]):
                with st.form("founder_review_milestone_" + row["id"]):
                    next_status = st.selectbox(
                        "Verification status", ["in_progress", "pending_review", "approved"],
                        index=["in_progress", "pending_review", "approved"].index(status)
                        if status in ["in_progress", "pending_review", "approved"] else 0
                    )
                    save = st.form_submit_button("Save verification")
                if save:
                    sc.table("sales_partner_milestones").update({
                        "status": next_status,
                        "updated_at": datetime.now().astimezone().isoformat()
                    }).eq("id", row["id"]).eq("partner_user_id", partner_id).execute()
                    st.success("Milestone status updated.")
                    st.rerun()

                # Equity percentages are written to a separate table that has no
                # authenticated-user policy and is never queried by render_partner.
                equity = _rows(sc.table("sales_partner_equity_milestones").select(
                    "id,option_percentage,agreement_reference,founder_only_note"
                ).eq("milestone_id", row["id"]).limit(1))
                current_equity = equity[0] if equity else {}
                with st.form("founder_equity_record_" + row["id"]):
                    pct = st.number_input("Contractual option percentage (founder only)", 0.0, 10.0,
                                          float(current_equity.get("option_percentage") or 0.0), 0.1,
                                          format="%.3f")
                    agreement = st.text_input("Agreement / clause reference",
                                              value=current_equity.get("agreement_reference") or "")
                    private_note = st.text_area("Founder-only equity note",
                                                value=current_equity.get("founder_only_note") or "")
                    save_equity = st.form_submit_button("Save founder-only equity record")
                if save_equity:
                    payload = {
                        "milestone_id": row["id"], "partner_user_id": partner_id,
                        "option_percentage": pct if pct > 0 else None,
                        "agreement_reference": agreement.strip() or None,
                        "founder_only_note": private_note.strip() or None,
                        "updated_at": datetime.now().astimezone().isoformat()
                    }
                    sc.table("sales_partner_equity_milestones").upsert(
                        payload, on_conflict="milestone_id"
                    ).execute()
                    st.success("Founder-only equity record saved. It is not visible in the partner workspace.")
                    st.rerun()
