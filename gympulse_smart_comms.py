"""Smart Communications workspace and shared policy primitives.

This first implementation adds contextual message drafting, audience selection,
approval, campaign scheduling records and guarded email dispatch. Existing
operational WhatsApp/email workflows remain intact; this module does not silently
take ownership of their delivery paths.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

import gympulse_workspaces as gw


OPERATIONAL = "operational"
MARKETING = "marketing"
CAMPAIGN_TABLE = "communication_campaigns"
EVENT_TABLE = "communication_events"


def _now():
    return datetime.now(timezone.utc)


def _clean(value):
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def member_intelligence(member):
    """Return explainable, deterministic context; never infer facts not in the roster."""
    name = _clean(member.get("full_name") or member.get("name")) or "there"
    visits = _num(member.get("visits_last_30_days"))
    previous = _num(member.get("visits_previous_30_days"))
    away = _num(member.get("days_since_last_visit"))
    renewal = _num(member.get("renewal_due_days"))
    risk = _clean(member.get("risk_category"))
    change = None
    if visits is not None and previous is not None:
        change = visits - previous
    reasons = []
    if away is not None and away >= 14 and (previous is None or previous >= 3):
        reasons.append(f"No visit recorded for {int(away)} days")
    if change is not None and previous and change <= -max(2, previous * .35):
        reasons.append("Attendance has fallen compared with the previous 30 days")
    if renewal is not None and 0 <= renewal <= 14:
        reasons.append(f"Membership renewal is due in {int(renewal)} days")
    if risk.lower() == "high":
        reasons.append("Current retention risk is marked high")
    if not reasons:
        reasons.append("No immediate engagement or renewal concern is visible")
    return {
        "name": name,
        "first": name.split()[0],
        "days_away": away,
        "visits_30": visits,
        "previous_visits_30": previous,
        "renewal_due_days": renewal,
        "risk": risk,
        "reasons": reasons,
        "membership": _clean(member.get("membership_type")),
    }


def _num(value):
    try:
        if value is None or pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def draft_message(member, purpose, gym_name):
    """Context-led starter copy. Owner must review before any send."""
    ctx = member_intelligence(member)
    first = ctx["first"]
    gym = gym_name or "the gym"
    if purpose == "Attendance check-in":
        if ctx["days_away"] is not None and ctx["days_away"] >= 14:
            body = (f"Hi {first}, we haven't seen you at {gym} for a little while. "
                    "Just checking in to see how you're doing. If there's anything "
                    "we can help with, reply and let us know.")
        elif ctx["visits_30"] is not None and ctx["previous_visits_30"] is not None and ctx["visits_30"] < ctx["previous_visits_30"]:
            body = (f"Hi {first}, we noticed your visits to {gym} have been a little "
                    "less frequent recently. Is everything going well with your training?")
        else:
            body = f"Hi {first}, just checking in from {gym}. How is your training going?"
    elif purpose == "Renewal reminder":
        due = ctx["renewal_due_days"]
        when = "is due" if due is not None and due <= 0 else f"is due in {int(due)} days" if due is not None else "is coming up"
        body = f"Hi {first}, your membership at {gym} {when}. Reply if you'd like help with your renewal."
    elif purpose == "Welcome":
        body = f"Hi {first}, welcome to {gym}. We're glad you're here. Let us know if you need help getting started."
    elif purpose == "Consistency recognition":
        body = f"Hi {first}, we wanted to recognise the effort you're putting into your training at {gym}. Keep it going!"
    else:
        body = f"Hi {first}, here's an update from {gym}. Reply if you have any questions."
    return body, ctx


def recommend_channel(category, member):
    """Channel recommendation only; sending still checks consent and configuration."""
    if category == OPERATIONAL:
        return "WhatsApp preferred for time-sensitive updates; use email if unavailable or not permitted."
    return "Email preferred for marketing and relationship communications."


def _campaigns(supabase, gym_id):
    try:
        return (supabase.table(CAMPAIGN_TABLE).select("*").eq("gym_id", gym_id)
                .order("created_at", desc=True).limit(50).execute().data or [])
    except Exception:
        return []


def _recent_marketing(supabase, gym_id, member_id, days=7):
    """Marketing cooldown; fail closed when the communication log cannot be read."""
    since = (_now() - timedelta(days=days)).isoformat()
    try:
        rows = (supabase.table(EVENT_TABLE).select("id").eq("gym_id", gym_id)
                .eq("member_id", member_id).eq("category", MARKETING)
                .gte("created_at", since).limit(1).execute().data or [])
        return bool(rows), None
    except Exception as exc:
        return True, f"Could not verify recent marketing history: {exc}"


def _already_sent(supabase, gym_id, member_id, campaign_id):
    try:
        rows = (supabase.table(EVENT_TABLE).select("id").eq("gym_id", gym_id)
                .eq("member_id", member_id).eq("campaign_id", campaign_id)
                .eq("status", "sent").limit(1).execute().data or [])
        return bool(rows)
    except Exception:
        return True


def _record_event(supabase, gym_id, member_id, campaign_id, category, channel, status, detail=""):
    row = {
        "gym_id": gym_id, "member_id": member_id, "campaign_id": campaign_id,
        "category": category, "channel": channel, "status": status,
        "detail": detail[:500], "created_at": _now().isoformat(),
    }
    supabase.table(EVENT_TABLE).insert(row).execute()


def _save_campaign(supabase, gym_id, owner_id, payload):
    row = {
        "gym_id": gym_id, "owner_id": owner_id,
        "name": payload["name"], "gym_name": payload.get("gym_name", ""), "category": payload["category"],
        "purpose": payload["purpose"], "channel": payload["channel"],
        "subject": payload["subject"], "body": payload["body"],
        "audience": payload["audience"], "status": payload["status"],
        "scheduled_for": payload.get("scheduled_for"),
        "approved_at": payload.get("approved_at"),
        "created_at": _now().isoformat(), "updated_at": _now().isoformat(),
    }
    result = supabase.table(CAMPAIGN_TABLE).insert(row).execute()
    rows = result.data or []
    return rows[0] if rows else None


def _send_email_campaign(supabase, gym_id, campaign, recipients):
    import gympulse_campaigns as gcamp
    sent = skipped = failed = 0
    for _, member in recipients.iterrows():
        mid = _clean(member.get("id"))
        if not mid:
            skipped += 1
            continue
        if _already_sent(supabase, gym_id, mid, campaign["id"]):
            skipped += 1
            continue
        if not _clean(member.get("email")):
            _record_event(supabase, gym_id, mid, campaign["id"], campaign["category"], "email", "skipped", "No email address")
            skipped += 1
            continue
        if campaign["category"] == MARKETING:
            blocked, reason = _recent_marketing(supabase, gym_id, mid)
            if blocked:
                _record_event(supabase, gym_id, mid, campaign["id"], MARKETING, "email", "skipped",
                              reason or "Marketing cooldown: another marketing message was sent in the last 7 days")
                skipped += 1
                continue
        try:
            member_name = _clean(member.get("full_name") or member.get("name")) or "there"
            first = member_name.split()[0]
            subject = _clean(campaign.get("subject")).replace("{first}", first).replace("{gym}", _clean(campaign.get("gym_name")) or "your gym")
            body = _clean(campaign.get("body")).replace("{first}", first).replace("{gym}", _clean(campaign.get("gym_name")) or "your gym")
            ok, detail = gcamp.email_member(
                supabase, gym_id, member.to_dict(), subject, body
            )
            if ok:
                _record_event(supabase, gym_id, mid, campaign["id"], campaign["category"], "email", "sent", detail)
                sent += 1
            else:
                _record_event(supabase, gym_id, mid, campaign["id"], campaign["category"], "email", "skipped", detail)
                skipped += 1
        except Exception as exc:
            try:
                _record_event(supabase, gym_id, mid, campaign["id"], campaign["category"], "email", "failed", str(exc))
            except Exception:
                pass
            failed += 1
    return sent, skipped, failed


def render(supabase, gym_id, roster, owner_id=None, gym_name="your gym", initial_section=None):
    st.markdown('<div class="section-label">SMART COMMUNICATIONS</div>', unsafe_allow_html=True)
    gw.page_header(
        "Smart Communications",
        "Relevant messages for each member, with clear rules for operational updates and marketing.",
        "Member relationships"
    )
    if not gym_id:
        st.warning("No gym workspace is connected to this account.")
        return

    assess_fn = roster if callable(roster) else None
    sections = ["Overview", "Automation", "Follow-ups", "Templates", "Campaigns", "Gym updates",
                "Scheduled Messages", "Message History", "Communication Settings"]
    if initial_section in sections:
        st.session_state["smart_comms_section"] = initial_section
    st.session_state.setdefault("smart_comms_section", "Overview")
    selected = st.segmented_control("Communications", sections,
                                    key="smart_comms_section",
                                    label_visibility="collapsed")
    selected = selected or "Overview"
    st.markdown("---")

    if selected == "Automation":
        import gympulse_loyalty as gloyalty
        gloyalty.render_auto(supabase, gym_id, owner_id)
        return
    if selected == "Follow-ups":
        import gympulse_followups as fu
        fu.render_followups(supabase, gym_id, assess_fn, st.session_state.get("user_name", ""), gym_name)
        return
    if selected == "Templates":
        import gympulse_templates as gtemplates
        gtemplates.render_templates(supabase, gym_id, assess_fn)
        return
    if selected == "Gym updates":
        import gympulse_updates as gupdates
        gupdates.render_updates(supabase, gym_id)
        return

    # app.py passes the shared assess_members scoring function, not a DataFrame.
    # Load the same scored roster used by Risk Radar and Payments & Renewals.
    if callable(roster):
        try:
            roster, _missing_members = gw.load_roster(supabase, gym_id, roster)
        except Exception as exc:
            st.error("Couldn't load member data for Smart Communications.")
            with st.expander("Technical details"):
                st.code(str(exc))
            return

    if roster is None or not isinstance(roster, pd.DataFrame) or roster.empty:
        st.info("Add members with an active membership before creating a communication.")
        return

    campaigns = _campaigns(supabase, gym_id)
    events = []
    try:
        events = (supabase.table(EVENT_TABLE).select("*").eq("gym_id", gym_id)
                  .order("created_at", desc=True).limit(200).execute().data or [])
    except Exception:
        events = []

    if selected == "Overview":
        sent = sum(1 for e in events if e.get("status") == "sent")
        failed = sum(1 for e in events if e.get("status") == "failed")
        scheduled = sum(1 for c in campaigns if c.get("status") == "scheduled")
        pending = sum(1 for c in campaigns if c.get("status") in ("draft", "approved"))
        cols = st.columns(4)
        cols[0].metric("Messages recorded", len(events))
        cols[1].metric("Sent", sent)
        cols[2].metric("Scheduled campaigns", scheduled)
        cols[3].metric("Failed", failed)
        st.markdown("#### Recent communication activity")
        if events:
            frame = pd.DataFrame(events)
            cols_to_show = [c for c in ("created_at", "member_id", "category", "channel", "status", "detail") if c in frame.columns]
            st.dataframe(frame[cols_to_show], use_container_width=True, hide_index=True)
        else:
            st.info("Communication activity will appear here as messages are recorded.")
        st.caption(f"{pending} draft or approved campaign(s) awaiting the next action.")
        return

    if selected == "Scheduled Messages":
        scheduled_rows = [c for c in campaigns if c.get("status") == "scheduled"]
        if not scheduled_rows:
            st.info("There are no scheduled campaigns saved.")
        for item in scheduled_rows:
            with st.container(border=True):
                st.markdown(f"**{_clean(item.get('name'))}**")
                st.caption(f"{_clean(item.get('scheduled_for'))} · {_clean(item.get('channel')).upper()} · {_clean(item.get('audience'))}")
                st.write(_clean(item.get("subject")))
                if st.button("Cancel scheduled campaign", key=f"cancel_schedule_{item['id']}"):
                    supabase.table(CAMPAIGN_TABLE).update({"status": "cancelled", "updated_at": _now().isoformat()}).eq("id", item["id"]).eq("gym_id", gym_id).execute()
                    st.rerun()
        st.warning("These are saved schedule records. Automatic dispatch still requires the background scheduler; saving a schedule does not send it.")
        return

    if selected == "Message History":
        if events:
            frame = pd.DataFrame(events)
            cols_to_show = [c for c in ("created_at", "member_id", "campaign_id", "category", "channel", "status", "detail") if c in frame.columns]
            st.dataframe(frame[cols_to_show], use_container_width=True, hide_index=True)
        else:
            st.info("No Smart Communications delivery events have been recorded yet.")
        st.caption("This ledger currently shows Smart Communications campaign events. Other legacy message senders are not yet fully unified into this history.")
        return

    if selected == "Communication Settings":
        st.markdown("#### Channel availability")
        st.write("Email delivery uses the gym's existing email configuration and unsubscribe controls.")
        st.write("WhatsApp delivery remains governed by the existing Meta configuration, approved templates and member opt-out controls.")
        st.markdown("#### Communication policy")
        st.write("Operational notices must remain separate from marketing frequency limits. Marketing messages should respect member consent and unsubscribe preferences.")
        st.info("Centralised channel preferences and per-member consent controls are part of the communications-engine migration; this page does not change member preferences yet.")
        return

    # Campaigns page: existing campaign builder and approval workflow.
    t_create, t_queue, t_rules, t_legacy = st.tabs(["Create communication", "Campaign history", "Communication rules", "Email campaigns"])
    with t_create:
        st.markdown("#### What do you need to communicate?")
        c1, c2 = st.columns(2)
        category_label = c1.radio("Communication type", ["Operational", "Marketing & relationship"], horizontal=True)
        category = OPERATIONAL if category_label == "Operational" else MARKETING
        purposes = (["Attendance check-in", "Renewal reminder", "Welcome", "Important gym update"]
                    if category == OPERATIONAL else
                    ["Win-back", "Seasonal greeting", "Promotion", "Newsletter", "Consistency recognition"])
        purpose = c2.selectbox("Purpose", purposes)
        st.caption(recommend_channel(category, {}))
        channel_options = ["WhatsApp", "Email"] if category == OPERATIONAL else ["Email"]
        channel = st.selectbox("Delivery channel", channel_options)
        if channel == "WhatsApp":
            st.caption("WhatsApp sends require an approved Meta template and member consent. This builder saves WhatsApp communications for review; it does not send free-form WhatsApp campaigns.")

        audiences = {
            "All active members": roster,
            "Members away 14+ days": roster[pd.to_numeric(roster.get("days_since_last_visit"), errors="coerce").fillna(0) >= 14],
            "High retention risk": roster[roster.get("risk_category", pd.Series("", index=roster.index)).astype(str).str.lower() == "high"],
            "Renewal due within 14 days": roster[pd.to_numeric(roster.get("renewal_due_days"), errors="coerce").fillna(999).between(0, 14)],
        }
        audience_name = st.selectbox("Who should receive it?", list(audiences))
        group = audiences[audience_name].copy()
        if category == MARKETING:
            group = group[group.get("email", pd.Series("", index=group.index)).fillna("").astype(str).str.contains("@")]
        st.write(f"**{len(group)}** matching member(s) in this audience.")
        if group.empty:
            st.info("No members currently match this audience.")
        sample = group.iloc[0].to_dict() if not group.empty else roster.iloc[0].to_dict()
        starter, intelligence = draft_message(sample, purpose, gym_name)
        starter_template = starter.replace(intelligence["first"], "{first}", 1).replace(gym_name, "{gym}")
        st.markdown("#### Member context")
        st.write(" · ".join(intelligence["reasons"]))
        st.markdown("#### Message")
        name = st.text_input("Campaign name", value=f"{purpose} · {datetime.now().strftime('%d %b')}")
        subject = st.text_input("Email subject", value="{first}, a message from {gym}")
        body = st.text_area("Message body", value=starter_template, height=170)
        st.caption("Personalisation tokens: {first} and {gym}. They are filled separately for each recipient.")
        st.caption("The preview uses one member as an example. Personalised starter text is generated from available member context; review it before approval.")
        with st.expander("Preview for another member"):
            if len(group) > 1:
                pick = st.selectbox("Preview member", group["full_name"].fillna("Member").astype(str).tolist())
                row = group[group["full_name"].fillna("Member").astype(str) == pick].iloc[0].to_dict()
            else:
                row = sample
            st.write(f"**{_clean(row.get('full_name'))}**")
            st.write(body.replace("{first}", member_intelligence(row)["first"]).replace("{gym}", gym_name))
            st.caption("Review all member-specific details before sending. This is a draft, not an automatically generated final message.")

        schedule_choice = st.radio("Next step", ["Save draft", "Approve for sending", "Schedule for later"], horizontal=True)
        scheduled_for = None
        if schedule_choice == "Schedule for later":
            when_date = st.date_input("Scheduled date")
            when_time = st.time_input("Scheduled time")
            scheduled_for = datetime.combine(when_date, when_time).replace(tzinfo=gw.APP_TZ).isoformat()
        if st.button("Save communication", type="primary", use_container_width=True, disabled=not name.strip() or not body.strip()):
            status = {"Save draft": "draft", "Approve for sending": "approved",
                      "Schedule for later": "scheduled"}[schedule_choice]
            try:
                saved = _save_campaign(supabase, gym_id, owner_id, {
                    "name": name.strip(), "gym_name": gym_name, "category": category, "purpose": purpose,
                    "channel": channel.lower(), "subject": subject.strip(), "body": body.strip(),
                    "audience": audience_name, "status": status, "scheduled_for": scheduled_for,
                    "approved_at": _now().isoformat() if status == "approved" else None,
                })
                if saved:
                    st.success(f"Saved as {status}.")
                    st.rerun()
                st.error("The campaign was not saved. Check the Smart Communications database migration.")
            except Exception as exc:
                st.error(f"Could not save this communication: {exc}")

    with t_queue:
        campaigns = _campaigns(supabase, gym_id)
        if not campaigns:
            st.info("Your saved communications will appear here.")
        for item in campaigns:
            with st.container(border=True):
                st.markdown(f"**{_clean(item.get('name'))}** · {_clean(item.get('status')).upper()}")
                st.caption(f"{_clean(item.get('category')).title()} · {_clean(item.get('purpose'))} · {_clean(item.get('audience'))}")
                st.write(_clean(item.get("subject")))
                st.write(_clean(item.get("body")))
                if item.get("status") == "approved" and item.get("channel") == "email":
                    if st.button("Send approved email campaign", key=f"smart_send_{item['id']}", type="primary"):
                        group = roster.copy()
                        audience_key = item.get("audience")
                        if audience_key == "Members away 14+ days":
                            group = group[pd.to_numeric(group.get("days_since_last_visit"), errors="coerce").fillna(0) >= 14]
                        elif audience_key == "High retention risk":
                            group = group[group.get("risk_category", pd.Series("", index=group.index)).astype(str).str.lower() == "high"]
                        elif audience_key == "Renewal due within 14 days":
                            group = group[pd.to_numeric(group.get("renewal_due_days"), errors="coerce").fillna(999).between(0, 14)]
                        with_email = group[group.get("email", pd.Series("", index=group.index)).fillna("").astype(str).str.contains("@")]
                        sent, skipped, failed = _send_email_campaign(supabase, gym_id, item, with_email)
                        try:
                            supabase.table(CAMPAIGN_TABLE).update({"status": "sent", "updated_at": _now().isoformat()}).eq("id", item["id"]).eq("gym_id", gym_id).execute()
                        except Exception:
                            pass
                        st.success(f"Sent: {sent} · Skipped: {skipped} · Failed: {failed}")
                        st.rerun()
                elif item.get("status") == "scheduled":
                    st.caption("Scheduled and saved. Automatic scheduled dispatch requires the scheduler worker to be enabled; this queue will not send it early.")
    with t_legacy:
        import gympulse_campaigns as gcamp
        gcamp.render_campaigns(supabase, gym_id, roster)

    with t_rules:
        st.markdown("#### Operational messages")
        st.write("Renewals, payment issues, closures and essential service updates take priority. Marketing cooldowns must never suppress these.")
        st.markdown("#### Marketing messages")
        st.write("Email-first. Respect email opt-outs, avoid sending another marketing message within seven days, and review the audience and copy before approval.")
        st.markdown("#### Member intelligence")
        st.write("Draft suggestions use available attendance, renewal and risk fields only. Missing information is not invented. The gym owner remains responsible for reviewing the final message.")
        st.markdown("#### Delivery safeguards")
        st.write("Campaign sends are recorded per member to prevent duplicate sends on retry. Existing WhatsApp STOP and email unsubscribe handling remain authoritative.")


__all__ = ["render", "member_intelligence", "draft_message", "recommend_channel"]
