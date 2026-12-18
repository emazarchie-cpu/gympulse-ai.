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


def recommend_audience(roster, purpose):
    """Return explainable, purpose-led audience segments from the live scored roster.

    Segment membership is mutually exclusive within a purpose so displayed counts
    can be added without double-counting members.
    """
    if roster is None or not isinstance(roster, pd.DataFrame) or roster.empty:
        return [], pd.DataFrame()

    frame = roster.copy()
    for col in ("days_since_last_visit", "visits_last_30_days",
                "visits_previous_30_days", "attendance_change", "renewal_due_days"):
        if col not in frame:
            frame[col] = pd.NA
        frame[col] = pd.to_numeric(frame[col], errors="coerce")

    def mask(condition):
        return condition.fillna(False) if hasattr(condition, "fillna") else pd.Series(False, index=frame.index)

    used = pd.Series(False, index=frame.index)
    segments = []

    def add(label, reason, condition):
        nonlocal used
        selected = mask(condition) & ~used
        group = frame.loc[selected].copy()
        used = used | selected
        if not group.empty:
            segments.append({"name": label, "reason": reason, "count": len(group), "members": group})

    if purpose == "Win-back":
        add("Inactive for 14+ days", "No recorded visit for at least 14 days.",
            frame["days_since_last_visit"] >= 14)
        decline = ((frame["attendance_change"] <= -3) |
                   ((frame["visits_previous_30_days"] >= 3) &
                    (frame["visits_last_30_days"] <= frame["visits_previous_30_days"] * 0.65)))
        add("Declining attendance", "Visits have fallen materially versus the previous 30 days.", decline)
        add("Previously consistent, now inactive",
            "Previously attended at least 6 times in 30 days and has not visited in the last 7 days.",
            (frame["visits_previous_30_days"] >= 6) &
            (frame["visits_last_30_days"] <= 1) &
            (frame["days_since_last_visit"] >= 7))
    elif purpose == "Consistency recognition":
        add("Attendance milestone", "At least 12 visits in the last 30 days.",
            frame["visits_last_30_days"] >= 12)
        add("Consistent attendance", "At least 8 visits in the last 30 days.",
            frame["visits_last_30_days"].between(8, 11))
        add("Improving consistency", "Attendance increased by at least 3 visits.",
            frame["attendance_change"] >= 3)
    elif purpose == "Seasonal greeting":
        add("Current members", "Members in the current scored roster.", pd.Series(True, index=frame.index))
    elif purpose == "Promotion":
        add("Members with an active membership", "Members in the current scored roster; tailor the offer before approval.",
            pd.Series(True, index=frame.index))
    elif purpose == "Newsletter":
        has_email = frame.get("email", pd.Series("", index=frame.index)).fillna("").astype(str).str.contains("@")
        add("Members with an email address", "Email address is available; unsubscribe and marketing safeguards are checked at send time.",
            has_email)
    else:
        add("All current members", "General purpose audience from the current scored roster.",
            pd.Series(True, index=frame.index))

    selected = frame.loc[used].copy()
    return segments, selected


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
    """Queue an approved campaign for each recipient. The worker sends it and records what
    happened; nothing is logged as sent here, so the 7-day marketing limit isn't tripped early."""
    import gympulse_communications as comms
    gym = _clean(campaign.get("gym_name")) or "your gym"
    items, skipped = [], 0
    for _, member in recipients.iterrows():
        md = member.to_dict()
        if not _clean(md.get("id")) or "@" not in _clean(md.get("email")):
            skipped += 1
            continue
        first = (_clean(md.get("full_name") or md.get("name")) or "there").split()[0]
        items.append({"member": md,
                      "subject": _clean(campaign.get("subject")).replace("{first}", first).replace("{gym}", gym),
                      "body": _clean(campaign.get("body")).replace("{first}", first).replace("{gym}", gym),
                      "key": comms.idempotency_key("campaign", campaign["id"], md.get("id"), "email")})
    try:
        queued = comms.queue_emails(supabase, gym_id, items, category=campaign["category"],
                                    purpose=campaign.get("purpose") or "Campaign", campaign_id=campaign["id"])
        return queued, skipped, 0
    except Exception:
        return 0, skipped, len(items)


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
                "Scheduled Messages", "Message History", "Communication Settings", "Newsletters"]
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

    if selected == "Newsletters":
        import gympulse_newsletter as gnews
        members = roster
        if callable(assess_fn):
            try:
                members, _missing = gw.load_roster(supabase, gym_id, assess_fn)
            except Exception as exc:
                st.error("Couldn't load member data for newsletters.")
                with st.expander("Technical details"):
                    st.code(str(exc))
                return
        gnews.render(supabase, gym_id, members if isinstance(members, pd.DataFrame) else pd.DataFrame(),
                     owner_id=owner_id, gym_name=gym_name)
        return

    campaigns = _campaigns(supabase, gym_id)
    events, messages, queue_rows = [], [], []
    queue_available = True
    member_names = {}
    try:
        events = (supabase.table(EVENT_TABLE).select("*").eq("gym_id", gym_id)
                  .order("created_at", desc=True).limit(200).execute().data or [])
    except Exception:
        pass
    try:
        messages = (supabase.table("messages").select("*").eq("gym_id", gym_id)
                    .order("created_at", desc=True).limit(500).execute().data or [])
    except Exception:
        pass
    try:
        queue_rows = (supabase.table("communication_queue").select("*").eq("gym_id", gym_id)
                      .order("created_at", desc=True).limit(200).execute().data or [])
    except Exception:
        queue_available = False
    try:
        member_rows = (supabase.table("members").select("id,full_name").eq("gym_id", gym_id)
                       .limit(2000).execute().data or [])
        member_names = {str(m["id"]): _clean(m.get("full_name")) for m in member_rows}
    except Exception:
        member_names = {}

    if selected == "Overview":
        queue_sent = sum(1 for q in queue_rows if q.get("status") == "sent")
        queue_failed = sum(1 for q in queue_rows if q.get("status") == "failed")
        queue_pending = sum(1 for q in queue_rows if q.get("status") in ("queued", "processing"))
        scheduled = sum(1 for q in queue_rows if q.get("status") == "queued")
        pending = sum(1 for c in campaigns if c.get("status") in ("draft", "approved"))
        if not queue_available:
            st.warning("The background queue is not available yet. Run sql/smart_communications.sql followed by sql/smart_communications_queue.sql in Supabase.")
        cols = st.columns(4)
        cols[0].metric("Messages logged", len(messages))
        cols[1].metric("Queued / processing", queue_pending)
        cols[2].metric("Sent by queue", queue_sent)
        cols[3].metric("Failed by queue", queue_failed)
        st.markdown("#### Recent communication activity")
        combined = []
        for row in messages:
            meta = row.get("meta") if isinstance(row.get("meta"), dict) else {}
            combined.append({"created_at": row.get("created_at"), "member_id": row.get("member_id"),
                             "member": member_names.get(str(row.get("member_id")), "Member"),
                             "category": meta.get("category", "operational"), "channel": row.get("channel"),
                             "status": row.get("status") or "sent", "detail": row.get("subject") or row.get("body") or "",
                             "source": "Member message log"})
        for row in events:
            if row.get("status") == "sent":
                continue
            combined.append({"created_at": row.get("created_at"), "member_id": row.get("member_id"),
                             "member": member_names.get(str(row.get("member_id")), "Member"),
                             "category": row.get("category"), "channel": row.get("channel"),
                             "status": row.get("status"), "detail": row.get("detail") or "",
                             "source": row.get("source") or "Smart Communications"})
        combined.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
        if combined:
            frame = pd.DataFrame(combined[:100])
            st.dataframe(frame, use_container_width=True, hide_index=True)
        else:
            st.info("No outbound member messages have been recorded yet.")
        st.caption(f"{scheduled} queued message(s) · {pending} draft or approved campaign(s).")
        return

    if selected == "Scheduled Messages":
        if not queue_available:
            st.warning("Run sql/smart_communications.sql followed by sql/smart_communications_queue.sql in Supabase to enable background delivery.")
        scheduled_rows = [q for q in queue_rows if q.get("status") in ("queued", "processing")]
        if not scheduled_rows:
            st.info("There are no queued or scheduled member messages.")
        for item in scheduled_rows:
            with st.container(border=True):
                payload = item.get("payload") or {}
                st.markdown(f"**{_clean(item.get('purpose'))}** · {_clean(item.get('status')).upper()}")
                st.caption(f"{_clean(item.get('scheduled_for'))} · {_clean(item.get('channel')).upper()} · {_clean(item.get('category')).title()}")
                st.write(_clean(payload.get("subject") or payload.get("template_name") or payload.get("body")))
                if item.get("status") == "queued" and st.button("Cancel message", key=f"cancel_queue_{item['id']}"):
                    supabase.table("communication_queue").update({"status": "cancelled", "updated_at": _now().isoformat()}).eq("id", item["id"]).eq("gym_id", gym_id).eq("status", "queued").execute()
                    st.rerun()
        return

    if selected == "Message History":
        combined = []
        for row in messages:
            meta = row.get("meta") if isinstance(row.get("meta"), dict) else {}
            combined.append({"created_at": row.get("created_at"), "member_id": row.get("member_id"),
                             "member": member_names.get(str(row.get("member_id")), "Member"),
                             "category": meta.get("category", "operational"), "channel": row.get("channel"),
                             "direction": row.get("direction"), "status": row.get("status") or "sent",
                             "subject": row.get("subject") or "", "message": row.get("body") or "",
                             "provider_id": row.get("provider_id"), "source": "Unified member message log"})
        for row in events:
            if row.get("status") == "sent":
                continue
            combined.append({"created_at": row.get("created_at"), "member_id": row.get("member_id"),
                             "member": member_names.get(str(row.get("member_id")), "Member"),
                             "category": row.get("category"), "channel": row.get("channel"),
                             "direction": "out", "status": row.get("status"),
                             "subject": "", "message": row.get("detail") or "",
                             "provider_id": row.get("provider_id"), "source": row.get("source") or "Smart Communications"})
        combined.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
        if combined:
            st.dataframe(pd.DataFrame(combined[:500]), use_container_width=True, hide_index=True)
        else:
            st.info("No member communication has been recorded yet.")
        st.caption("History combines the existing member inbox log (email, WhatsApp and SMS) with Smart Communications delivery events.")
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
    # Load the same scored roster used by Risk Radar and Payments & Renewals.
    if callable(assess_fn):
        try:
            roster, _missing_members = gw.load_roster(supabase, gym_id, assess_fn)
        except Exception as exc:
            st.error("Couldn't load member data for Smart Communications.")
            with st.expander("Technical details"):
                st.code(str(exc))
            return
    if roster is None or not isinstance(roster, pd.DataFrame) or roster.empty:
        st.info("Add members before creating a campaign.")
        return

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

        st.markdown("#### Who should receive this?")
        st.caption("GymPulse AI analyses the current member roster and recommends an audience based on the communication purpose.")
        segments, recommended_group = recommend_audience(roster, purpose)
        if segments:
            segment_rows = [{"Recommended segment": item["name"], "Members": item["count"]} for item in segments]
            st.dataframe(pd.DataFrame(segment_rows), use_container_width=True, hide_index=True)
            st.write(f"**Recommended audience: {len(recommended_group)} members**")
            with st.expander("Why these members?"):
                for item in segments:
                    st.markdown(f"**{item['name']} · {item['count']} members**")
                    st.caption(item["reason"])
            audience_mode = st.radio("Audience selection", ["Use recommended audience", "Adjust audience"], horizontal=True)
        else:
            st.info("No members currently match this purpose.")
            audience_mode = "Adjust audience"
        if audience_mode == "Adjust audience":
            manual_options = {
                "All current members": roster,
                "Members away 14+ days": roster[pd.to_numeric(roster.get("days_since_last_visit"), errors="coerce").fillna(0) >= 14],
                "High retention risk": roster[roster.get("risk_category", pd.Series("", index=roster.index)).astype(str).str.lower() == "high"],
                "Renewal due within 14 days": roster[pd.to_numeric(roster.get("renewal_due_days"), errors="coerce").fillna(999).between(0, 14)],
            }
            audience_name = st.selectbox("Adjust recipient group", list(manual_options))
            group = manual_options[audience_name].copy()
        else:
            group = recommended_group.copy()
            audience_name = "AI recommended · " + purpose
        if category == MARKETING:
            group = group[group.get("email", pd.Series("", index=group.index)).fillna("").astype(str).str.contains("@")]
        st.write(f"**{len(group)}** matching member(s) will be included before final delivery safeguards.")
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

        next_steps = ["Save draft", "Approve for sending"] + (["Schedule for later"] if channel == "Email" else [])
        schedule_choice = st.radio("Next step", next_steps, horizontal=True)
        if channel == "WhatsApp":
            st.caption("WhatsApp sends are handled only through approved Meta templates and existing opt-out rules. Scheduled WhatsApp campaigns are disabled until template mapping is configured.")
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
                    if status == "scheduled" and channel.lower() == "email":
                        import gympulse_communications as comms
                        queued = 0
                        queue_errors = []
                        for _, recipient in group.iterrows():
                            md = recipient.to_dict()
                            try:
                                comms.queue_email(
                                    supabase, gym_id, md,
                                    _clean(subject).replace("{first}", member_intelligence(md)["first"]).replace("{gym}", gym_name),
                                    _clean(body).replace("{first}", member_intelligence(md)["first"]).replace("{gym}", gym_name),
                                    category=category, purpose=purpose, scheduled_for=scheduled_for,
                                    key=comms.idempotency_key("campaign", saved["id"], md.get("id"), "email"),
                                    campaign_id=saved["id"])
                                queued += 1
                            except Exception as queue_error:
                                queue_errors.append(str(queue_error))
                        if queue_errors:
                            st.warning(f"Campaign saved, but {len(queue_errors)} recipient(s) could not be queued. Check the queue before relying on this schedule.")
                        st.success(f"Saved and queued for {queued} member(s). The background worker checks every five minutes.")
                    elif status == "scheduled" and channel.lower() == "whatsapp":
                        st.warning("WhatsApp campaigns are not automatically queued: only approved Meta templates can be sent outside the 24-hour service window. Save as a draft or schedule an email campaign.")
                    else:
                        st.success(f"Saved as {status}.")
                    st.rerun()
                st.error("The campaign was not saved. Check the Smart Communications database migration.")
            except Exception as exc:
                st.error(f"Could not save this communication: {exc}")

    with t_queue:
        flash = st.session_state.pop("smart_flash", None)
        if flash:
            st.info(flash)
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
                        audience_key = item.get("audience") or ""
                        if str(audience_key).startswith("AI recommended"):
                            _segments, group = recommend_audience(roster, item.get("purpose") or "")
                        elif audience_key == "Members away 14+ days":
                            group = group[pd.to_numeric(group.get("days_since_last_visit"), errors="coerce").fillna(0) >= 14]
                        elif audience_key == "High retention risk":
                            group = group[group.get("risk_category", pd.Series("", index=group.index)).astype(str).str.lower() == "high"]
                        elif audience_key == "Renewal due within 14 days":
                            group = group[pd.to_numeric(group.get("renewal_due_days"), errors="coerce").fillna(999).between(0, 14)]
                        with_email = group[group.get("email", pd.Series("", index=group.index)).fillna("").astype(str).str.contains("@")]
                        queued, skipped, failed = _send_email_campaign(supabase, gym_id, item, with_email)
                        if queued:
                            try:
                                supabase.table(CAMPAIGN_TABLE).update({
                                    "status": "scheduled", "scheduled_for": _now().isoformat(),
                                    "updated_at": _now().isoformat()}).eq("id", item["id"]).eq("gym_id", gym_id).execute()
                            except Exception:
                                pass
                            st.session_state["smart_flash"] = (
                                f"Queued for {queued} member(s). It usually starts within 5 to 15 minutes."
                                + (f" {skipped} had no email address." if skipped else ""))
                        elif failed:
                            st.session_state["smart_flash"] = "The campaign couldn't be queued. Check the communication queue setup."
                        else:
                            st.session_state["smart_flash"] = "Nobody new to send to: these members are already queued or have no email."
                        st.rerun()
                elif item.get("status") == "scheduled":
                    st.caption("Scheduled campaign recipients are placed into the background delivery queue when saved.")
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


__all__ = ["render", "member_intelligence", "draft_message", "recommend_channel", "recommend_audience"]
