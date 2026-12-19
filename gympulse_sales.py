"""GymPulse AI · Sales Partner workspace.
Separate from gym staff and every gym's operational records.
"""
from datetime import datetime, date, time, timedelta
from zoneinfo import ZoneInfo
import secrets
import html
import streamlit as st
import pandas as pd

TZ = ZoneInfo("Africa/Lagos")
STAGE_TONES = {"Identified": "grey", "Contacted": "grey", "Conversation": "cyan", "Demo booked": "cyan",
               "Demo completed": "cyan", "Trial active": "amber", "Won": "lime", "Not now": "grey", "Lost": "red"}


def _gw():
    import gympulse_workspaces as gw
    return gw


def _naira(x):
    return f"₦{float(x or 0):,.0f}"


def _when(value):
    """'12 Dec 2026' from a date or timestamp, or '–'."""
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime("%-d %b %Y")
    except Exception:
        return "–"


def _activity_rows(m):
    return [{"Activity": k.replace("_", " ").capitalize(), "Count": v} for k, v in m.items()]
STAGES = ["Identified", "Contacted", "Conversation", "Demo booked", "Demo completed", "Trial active", "Won", "Not now", "Lost"]


def _today():
    return datetime.now(TZ).date()


def _safe(rows):
    return rows or []


def _log_activity(db, partner_id, prospect_id, kind, notes=""):
    db.table("sales_activities").insert({
        "partner_user_id": partner_id, "prospect_id": prospect_id,
        "activity_date": _today().isoformat(), "activity_type": kind, "notes": notes or None
    }).execute()


def _metric(db, partner_id, kind, start, end):
    rows = _safe(db.table("sales_activities").select("id")
                 .eq("partner_user_id", partner_id).eq("activity_type", kind)
                 .gte("activity_date", start.isoformat()).lte("activity_date", end.isoformat())
                 .execute().data)
    return len(rows)


def weekly_metrics(db, partner_id, start=None, end=None):
    end = end or _today()
    start = start or (end - timedelta(days=end.weekday()))
    prospects = _safe(db.table("sales_prospects").select("id,status,created_at")
                      .eq("partner_user_id", partner_id)
                      .gte("created_at", datetime.combine(start, time.min, TZ).isoformat())
                      .lte("created_at", datetime.combine(end, time.max, TZ).isoformat()).execute().data)
    return {
        "gyms_identified": len(prospects),
        "gyms_contacted": _metric(db, partner_id, "outreach", start, end),
        "meaningful_conversations": _metric(db, partner_id, "meaningful_conversation", start, end),
        "demos_booked": _metric(db, partner_id, "demo_booked", start, end),
        "demos_completed": _metric(db, partner_id, "demo_completed", start, end),
        "trials_activated": _metric(db, partner_id, "trial_activated", start, end),
        "conversions": _metric(db, partner_id, "conversion", start, end),
    }




def _render_partner_milestones(db, pid):
    """Weekly activity targets; separate from cumulative equity-linked milestones."""
    rows = _safe(db.table('sales_partner_settings').select('*').eq('partner_user_id', pid).limit(1).execute().data)
    settings = rows[0] if rows else {}
    targets = settings.get('milestone_targets') or {'gyms_identified':30,'gyms_contacted':25,'demos_completed':0,'trials_activated':0,'conversions':0}
    today = _today()
    start = today - timedelta(days=today.weekday())
    metrics = weekly_metrics(db, pid, start, today)
    st.markdown('#### Weekly milestones')
    items = [('Gyms identified','gyms_identified'),('Gyms contacted','gyms_contacted'),('Demos completed','demos_completed'),('Trials started','trials_activated'),('Paying conversions','conversions')]
    cols = st.columns(2)
    for i, (label, key) in enumerate(items):
        target = int(targets.get(key, 0))
        with cols[i % 2]:
            if target > 0:
                st.markdown(f'**{label}** · {metrics.get(key, 0)} / {target}')
                st.progress(min(metrics.get(key, 0) / target, 1.0))
            else:
                st.markdown(f'**{label}** · {metrics.get(key, 0)}')
                st.caption('No target set')


def _render_partner_commissions(db, pid):
    commissions = _safe(db.table('sales_commissions').select('*').eq('partner_user_id', pid).eq('payment_verified', True).execute().data)
    first = sum(float(x.get('commission_amount') or 0) for x in commissions if x.get('payment_sequence') == 1)
    recurring = sum(float(x.get('commission_amount') or 0) for x in commissions if x.get('payment_sequence', 1) > 1)
    _gw().kpi_row([('First-payment commission', _naira(first), 'cyan', 'From first payments'),
                   ('Recurring commission', _naira(recurring), 'cyan', 'From renewals'),
                   ('Total earned', _naira(first + recurring), 'lime', 'Verified payments only')])


def _render_sales_checkin(db, pid):
    today = _today()
    now = datetime.now(TZ)
    rows = _safe(db.table("sales_daily_checkins").select("*").eq("partner_user_id", pid)
                 .eq("checkin_date", today.isoformat()).limit(1).execute().data)
    row = rows[0] if rows else {}
    clock_in = row.get("clock_in_at")
    clock_out = row.get("clock_out_at")
    st.markdown("### Today's check-in")
    st.caption("Clock in when you start work and clock out when you finish. Your workday record is visible to GymPulse AI management.")
    status = "Clocked out" if clock_out else ("Clocked in" if clock_in else "Not clocked in")
    st.markdown(f"**Work status:** {status}")
    if clock_in:
        st.caption("Clock-in: " + str(clock_in).replace("T", " ")[:19])
    if clock_out:
        st.caption("Clock-out: " + str(clock_out).replace("T", " ")[:19])
    if not clock_in:
        if st.button("Clock in for today", type="primary", use_container_width=True, key="sales_clock_in"):
            payload = {"partner_user_id": pid, "checkin_date": today.isoformat(),
                       "clock_in_at": now.isoformat(), "clock_out_at": None,
                       "work_status": "clocked_in", "updated_at": now.isoformat()}
            try:
                db.table("sales_daily_checkins").upsert(payload, on_conflict="partner_user_id,checkin_date").execute()
                st.success("You're clocked in. Have a productive day.")
                st.rerun()
            except Exception as error:
                st.error("Clock-in could not be saved. " + str(error)[:160])
    elif not clock_out:
        if st.button("Clock out for today", type="primary", use_container_width=True, key="sales_clock_out"):
            try:
                db.table("sales_daily_checkins").update({
                    "clock_out_at": now.isoformat(), "work_status": "clocked_out",
                    "updated_at": now.isoformat()
                }).eq("partner_user_id", pid).eq("checkin_date", today.isoformat()).is_("clock_out_at", "null").execute()
                st.success("You're clocked out. Your workday has been recorded.")
                st.rerun()
            except Exception as error:
                st.error("Clock-out could not be saved. " + str(error)[:160])
    else:
        st.success("Your workday is complete.")

    st.divider()
    st.markdown("#### Daily work notes")
    with st.form("sales_daily_checkin_notes", border=True):
        focus = st.text_area("What are you focusing on today?", value=row.get("start_note") or "",
                             placeholder="e.g. Contact gyms in Lekki and follow up on yesterday's demos.")
        wins = st.text_area("Progress or wins", value=row.get("wins") or "", height=75)
        blockers = st.text_area("Anything slowing you down?", value=row.get("blockers") or "", height=75)
        end_note = st.text_area("End-of-day note", value=row.get("end_note") or "", height=75)
        save = st.form_submit_button("Save daily notes", type="primary", use_container_width=True)
    if save:
        payload = {"partner_user_id": pid, "checkin_date": today.isoformat(),
                   "start_note": focus, "wins": wins, "blockers": blockers,
                   "end_note": end_note, "updated_at": datetime.now(TZ).isoformat()}
        try:
            db.table("sales_daily_checkins").upsert(payload, on_conflict="partner_user_id,checkin_date").execute()
            st.success("Daily notes saved.")
            st.rerun()
        except Exception as error:
            st.error("Notes could not be saved. " + str(error)[:160])


def _render_partner_pipeline(db, pid):
    today = _today()
    prospects = _safe(db.table("sales_prospects").select("*").eq("partner_user_id", pid)
                      .order("updated_at", desc=True).execute().data)
    st.markdown("### Gym pipeline")
    st.caption("Keep every gym, conversation and next step in one place.")
    due = [p for p in prospects if p.get("next_follow_up_at") and str(p["next_follow_up_at"])[:10] <= today.isoformat()
           and p.get("status") not in ("Won", "Lost")]
    if due:
        st.warning(f"{len(due)} follow-up(s) due or overdue. Start with these prospects.")
        for p in due[:5]:
            st.markdown(f"- **{p.get('gym_name')}** · {p.get('next_follow_up_at')[:10]}")
    with st.expander("＋ Add a gym to your pipeline", expanded=not prospects):
        with st.form("sales_add_prospect", border=True):
            gym = st.text_input("Gym name *")
            city = st.text_input("Location / city")
            contact = st.text_input("Who did you speak with?")
            role = st.text_input("Their role")
            phone = st.text_input("Phone number")
            email = st.text_input("Email")
            source = st.selectbox("How did you find this gym?", ["Instagram", "Google", "Referral", "Walk-in", "Existing contact", "Other"])
            status = st.selectbox("Current stage", STAGES)
            pain = st.text_area("What is the gym struggling with?", placeholder="Write what they actually told you.")
            ideal = st.text_area("What would their ideal solution look like?", placeholder="Capture their own words where possible.")
            next_action = st.text_input("Next action", placeholder="e.g. Call the owner to discuss the demo")
            follow = st.date_input("Next follow-up date", value=None)
            notes = st.text_area("Conversation notes")
            add = st.form_submit_button("Add gym", type="primary", use_container_width=True)
        if add:
            if not gym.strip():
                st.error("Add the gym's name first.")
            else:
                row = {"partner_user_id": pid, "gym_name": gym.strip(), "city": city.strip() or None,
                       "contact_name": contact.strip() or None, "contact_role": role.strip() or None,
                       "phone": phone.strip() or None, "email": email.strip() or None,
                       "source": source, "status": status, "pain_points": pain.strip() or None,
                       "ideal_solution": ideal.strip() or None, "next_action": next_action.strip() or None,
                       "next_follow_up_at": datetime.combine(follow, time(9), TZ).isoformat() if follow else None,
                       "conversation_notes": notes.strip() or None}
                try:
                    created = db.table("sales_prospects").insert(row).execute().data or []
                    if created:
                        prospect_id = created[0]["id"]
                        if status != "Identified":
                            _log_activity(db, pid, prospect_id, "outreach", "Initial gym contact recorded.")
                        stage_event = {"Conversation": "meaningful_conversation", "Demo booked": "demo_booked",
                                       "Demo completed": "demo_completed", "Trial active": "trial_activated",
                                       "Won": "conversion"}.get(status)
                        if stage_event:
                            _log_activity(db, pid, prospect_id, stage_event, notes)
                    st.success(f"{gym.strip()} added to your pipeline.")
                    st.rerun()
                except Exception as error:
                    st.error("Gym could not be added. " + str(error)[:180])

    with st.expander("＋ Record an activity"):
        choices = {f'{p["gym_name"]} · {p["status"]}': p for p in prospects}
        if choices:
            with st.form("sales_activity", border=True):
                chosen = st.selectbox("Gym", list(choices))
                kind = st.selectbox("What happened?", [
                    ("outreach", "Contacted the gym"), ("meaningful_conversation", "Meaningful conversation"),
                    ("demo_booked", "Demo booked"), ("demo_completed", "Demo completed"),
                    ("trial_activated", "30-day trial activated"), ("follow_up", "Follow-up completed"),
                    ("conversion", "Became a paying customer")], format_func=lambda x: x[1])
                detail = st.text_area("What happened / next step?")
                record = st.form_submit_button("Save activity", type="primary", use_container_width=True)
            if record:
                p = choices[chosen]
                try:
                    _log_activity(db, pid, p["id"], kind[0], detail)
                    st.success("Activity recorded.")
                    st.rerun()
                except Exception as error:
                    st.error("Activity could not be recorded. " + str(error)[:160])
        else:
            st.caption("Add a gym first. Activities must be linked to a prospect.")

    search, stage_filter = st.columns([1.5, 1])
    term = search.text_input("Search gyms or contacts", key="sales_pipeline_search")
    stage = stage_filter.selectbox("Filter by stage", ["All stages"] + STAGES, key="sales_pipeline_stage")
    filtered = prospects
    if stage != "All stages":
        filtered = [p for p in filtered if p.get("status") == stage]
    if term.strip():
        q = term.strip().casefold()
        filtered = [p for p in filtered if q in " ".join(str(p.get(k) or "") for k in
                    ("gym_name", "city", "contact_name", "contact_role", "email", "phone")).casefold()]
    st.markdown(f"#### Prospects · {len(filtered)}")
    for p in filtered:
        with st.container(border=True):
            a, b = st.columns([2, 1])
            a.markdown("**" + str(p.get("gym_name") or "Unnamed gym") + "**")
            a.caption(" · ".join(x for x in (p.get("city"), p.get("contact_name"), p.get("contact_role")) if x))
            b.markdown("**" + str(p.get("status") or "Identified") + "**")
            if p.get("phone"):
                digits = "".join(ch for ch in str(p["phone"]) if ch.isdigit() or ch == "+")
                st.markdown(f"[WhatsApp / call](https://wa.me/{digits.lstrip('+')})")
            if p.get("email"):
                st.markdown(f"[Email](mailto:{p['email']})")
            if p.get("pain_points"):
                st.markdown("**Their challenge:** " + str(p["pain_points"]))
            if p.get("ideal_solution"):
                st.markdown("**Desired outcome:** " + str(p["ideal_solution"]))
            with st.expander("Update prospect and next step"):
                with st.form("sales_update_" + str(p["id"])):
                    new_stage = st.selectbox("Pipeline stage", STAGES,
                        index=STAGES.index(p.get("status", "Identified")) if p.get("status") in STAGES else 0)
                    next_action = st.text_input("Next action", value=p.get("next_action") or "")
                    default_date = pd.to_datetime(p["next_follow_up_at"]).date() if p.get("next_follow_up_at") else None
                    next_date = st.date_input("Next follow-up date", value=default_date)
                    new_notes = st.text_area("Conversation notes", value=p.get("conversation_notes") or "")
                    update = st.form_submit_button("Save changes", type="primary")
                if update:
                    patch = {"status": new_stage, "next_action": next_action.strip() or None,
                             "conversation_notes": new_notes.strip() or None,
                             "next_follow_up_at": datetime.combine(next_date, time(9), TZ).isoformat() if next_date else None,
                             "updated_at": datetime.now(TZ).isoformat()}
                    try:
                        db.table("sales_prospects").update(patch).eq("id", p["id"]).eq("partner_user_id", pid).execute()
                        if new_stage != p.get("status"):
                            event = {"Contacted": "outreach", "Conversation": "meaningful_conversation",
                                     "Demo booked": "demo_booked", "Demo completed": "demo_completed",
                                     "Trial active": "trial_activated", "Won": "conversion"}.get(new_stage)
                            if event:
                                _log_activity(db, pid, p["id"], event, f"Pipeline moved to {new_stage}.")
                        st.success("Gym record updated.")
                        st.rerun()
                    except Exception as error:
                        st.error("Could not update prospect. " + str(error)[:160])
            history = _safe(db.table("sales_activities").select("activity_date,activity_type,notes,created_at")
                            .eq("prospect_id", p["id"]).order("created_at", desc=True).limit(5).execute().data)
            if history:
                with st.expander("Conversation history"):
                    for item in history:
                        st.markdown(f"- **{item.get('activity_type','Activity').replace('_',' ').title()}** · {item.get('activity_date','')} — {item.get('notes') or 'No notes'}")
    if not prospects:
        st.info("Your pipeline is empty. Add the first gym you want to speak with.")



def _month_window(start_date, offset):
    """Calendar-month anniversary window, clamped for short months."""
    import calendar
    month_index = start_date.month - 1 + offset
    year = start_date.year + month_index // 12
    month = month_index % 12 + 1
    day = min(start_date.day, calendar.monthrange(year, month)[1])
    start = date(year, month, day)
    next_index = month_index + 1
    next_year = start_date.year + next_index // 12
    next_month = next_index % 12 + 1
    next_day = min(start_date.day, calendar.monthrange(next_year, next_month)[1])
    return start, date(next_year, next_month, next_day)


def _render_monthly_gym_growth(db, partner, pid):
    """Five trial gyms in month one, five conversions in month two, then +2 net paying gyms monthly."""
    raw_start = partner.get("created_at")
    if not raw_start:
        st.info("Monthly gym-growth targets will appear once your sales start date is available.")
        return
    try:
        start_date = datetime.fromisoformat(str(raw_start).replace("Z", "+00:00")).date()
    except Exception:
        try:
            start_date = date.fromisoformat(str(raw_start)[:10])
        except Exception:
            st.info("Monthly gym-growth targets are temporarily unavailable because the start date could not be read.")
            return

    today = _today()
    month_number = 0
    while month_number < 120:
        period_start, period_end = _month_window(start_date, month_number)
        if period_start <= today < period_end:
            break
        if today < period_start:
            break
        month_number += 1
    month_number += 1
    period_start, period_end = _month_window(start_date, month_number - 1)
    period_end = min(period_end, today + timedelta(days=1))
    if period_end <= period_start:
        period_end = today + timedelta(days=1)

    try:
        activity_rows = _safe(db.table("sales_activities").select("prospect_id,activity_type,activity_date")
            .eq("partner_user_id", pid).gte("activity_date", period_start.isoformat())
            .lt("activity_date", period_end.isoformat()).execute().data)
        commission_rows = _safe(db.table("sales_commissions").select("prospect_id,payment_sequence,paid_at,payment_verified")
            .eq("partner_user_id", pid).eq("payment_verified", True).execute().data)
    except Exception as error:
        st.warning("Monthly gym-growth progress could not be loaded: " + str(error)[:140])
        return

    trials_this_month = len({x.get("prospect_id") for x in activity_rows
        if x.get("activity_type") == "trial_activated" and x.get("prospect_id")})
    conversions_this_month = len({x.get("prospect_id") for x in commission_rows
        if x.get("prospect_id") and x.get("payment_sequence") == 1 and x.get("paid_at")
        and period_start.isoformat() <= str(x.get("paid_at"))[:10] < period_end.isoformat()})
    latest_paid = {}
    for item in commission_rows:
        prospect_id = item.get("prospect_id")
        paid_at = str(item.get("paid_at") or "")[:10]
        if prospect_id and paid_at and (prospect_id not in latest_paid or paid_at > latest_paid[prospect_id]):
            latest_paid[prospect_id] = paid_at
    active_paying = sum(1 for paid_at in latest_paid.values()
        if (today - date.fromisoformat(paid_at)).days <= 45 and date.fromisoformat(paid_at) <= today)

    st.markdown("#### Monthly gym growth")
    st.caption("Your first two months establish the initial five gyms. From month three, grow the active paying-gym base by at least two net gyms each month.")
    if month_number == 1:
        target, actual = 5, trials_this_month
        title, unit = "30-day trial gyms", "trial gyms"
        st.caption("Month 1 · Build the starting pipeline")
    elif month_number == 2:
        target, actual = 5, conversions_this_month
        title, unit = "Paying-gym conversions", "paying gyms"
        st.caption("Month 2 · Convert the first five trial gyms")
    else:
        target, actual = 5 + (2 * (month_number - 2)), active_paying
        title, unit = "Active paying gyms", "paying gyms"
        st.caption(f"Month {month_number} · Retain subscribers and add two net paying gyms")
    needed = max(0, target - actual)
    _gw().kpi_row([("Monthly target", f"{target} gyms", "cyan", "This month"),
                   (title, actual, "lime", "So far"),
                   ("Still needed", needed, "amber" if needed else "lime", unit.capitalize())])
    st.progress(min(actual / target, 1.0) if target else 0.0)
    if month_number >= 3:
        st.caption(f"Latest verified payments within 45 days: {active_paying}. Renewals keep gyms in the active count; lapsed payments drop out.")
    elif month_number == 1:
        st.caption("Only gyms with a recorded '30-day trial activated' activity count toward this target. Free trials are not paying subscribers.")
    else:
        st.caption("Only verified first payments recorded for this partner count as conversions. Free trials do not count as paying gyms.")



def render_partner(db, partner):
    pid = partner["user_id"]
    name = partner.get("full_name") or "Sales partner"
    # Navigation is provided by the app's shared main hamburger menu.
    page = st.session_state.get("sales_partner_page", "Dashboard")
    if page not in ("Dashboard", "Sales assistant", "Today's check-in", "Gym pipeline", "Equity & milestones", "Profile"):
        page = "Dashboard"
        st.session_state["sales_partner_page"] = page

    if page == "Dashboard":
        # Keep the full sales identity and earnings summary on the dashboard only.
        _gw().page_header("Good work starts with good conversations.", f"Your sales workspace, {name}.", "Sales")
        _render_partner_commissions(db, pid)
        _render_monthly_gym_growth(db, partner, pid)
        _render_partner_milestones(db, pid)
        today = _today()
        start = today - timedelta(days=today.weekday())
        metrics = weekly_metrics(db, pid, start, today)
        st.markdown("#### This week's activity")
        labels = [("Gyms identified", "gyms_identified"), ("Gyms contacted", "gyms_contacted"),
                  ("Meaningful conversations", "meaningful_conversations"), ("Demos booked", "demos_booked"),
                  ("Demos completed", "demos_completed"), ("Trials activated", "trials_activated"),
                  ("Paying conversions", "conversions")]
        _gw().table([{"Activity": label, "This week": metrics[key]} for label, key in labels])
        due = _safe(db.table("sales_prospects").select("id,gym_name,status,next_follow_up_at,next_action")
                    .eq("partner_user_id", pid).not_.is_("next_follow_up_at", "null")
                    .lte("next_follow_up_at", datetime.now(TZ).isoformat()).order("next_follow_up_at").limit(8).execute().data)
        st.markdown("#### Follow-ups needing attention")
        if due:
            _gw().table([{"Gym": item.get("gym_name"), "Next step": item.get("next_action") or "Follow up with this gym",
                          "Due": _when(item.get("next_follow_up_at"))} for item in due], wide=("Next step",))
        else:
            st.caption("No follow-ups are due right now.")
    elif page == "Sales assistant":
        import gympulse_sales_coach as coach
        coach.render(db, pid, name)
    elif page == "Today's check-in":
        _render_sales_checkin(db, pid)
    elif page == "Gym pipeline":
        _render_partner_pipeline(db, pid)
    elif page == "Equity & milestones":
        st.markdown("### Equity & milestones")
        st.caption("Track cumulative milestone progress. Contractual equity records remain private to GymPulse AI management.")
        import gympulse_milestones as gm
        gm.render_partner(db, pid, weekly_metrics(db, pid))
    else:
        st.markdown("### Profile")
        st.caption("Keep your login secure. GymPulse AI administrators cannot see your password.")
        with st.form("sales_partner_change_password", border=True):
            current_password = st.text_input("Current password", type="password")
            new_password = st.text_input("New password", type="password")
            confirm_password = st.text_input("Confirm new password", type="password")
            change_password = st.form_submit_button("Update password", type="primary")
        if change_password:
            if not current_password or not new_password or not confirm_password:
                st.error("Complete all password fields.")
            elif len(new_password) < 8:
                st.error("Use at least 8 characters.")
            elif new_password != confirm_password:
                st.error("The new passwords do not match.")
            else:
                try:
                    db.auth.sign_in_with_password({"email": partner.get("email"), "password": current_password})
                    db.auth.update_user({"password": new_password,
                                         "data": {"password_setup_complete": True}})
                    st.success("Your password has been updated.")
                    st.rerun()
                except Exception:
                    st.error("Could not update your password. Check your current password and try again.")


def _send_password_setup_email(sc, email):
    """Send Supabase's password-recovery OTP; the app already supports this secure flow."""
    try:
        sc.auth.reset_password_for_email(email)
        return True
    except Exception:
        return False


def create_partner(sc, name, email):
    """Create an isolated sales login and email a one-time password setup link/code."""
    name, email = name.strip(), email.strip().lower()
    if not name or "@" not in email:
        return False, "Enter a name and valid email address.", None
    password = "GP-" + secrets.token_urlsafe(24)
    user = None
    try:
        created = sc.auth.admin.create_user({"email": email, "password": password, "email_confirm": True,
                                             "user_metadata": {"full_name": name, "gympulse_role": "sales_partner",
                                                               "password_setup_complete": False}})
        user = getattr(created, "user", None)
        if not user:
            return False, "Supabase did not return a new user.", None
        sc.table("sales_partners").insert({"user_id": str(user.id), "full_name": name, "email": email}).execute()
    except Exception as e:
        if user is not None:
            try:
                sc.auth.admin.delete_user(str(user.id))
            except Exception:
                pass
        return False, f"Could not create the sales login: {str(e)[:240]}", None
    sent = _send_password_setup_email(sc, email)
    return True, ("Account created. A password setup email has been sent." if sent else
                  "Account created, but the setup email could not be sent. Use 'Send password setup email' below."), None


def _verify_paystack_payment(reference, expected_ngn):
    import requests
    import gympulse_admin as gadm
    secret = gadm._env("PAYSTACK_SECRET_KEY")
    if not secret:
        return False, "PAYSTACK_SECRET_KEY is not configured on the app server."
    try:
        response = requests.get("https://api.paystack.co/transaction/verify/"+reference.strip(),
            headers={"Authorization":"Bearer "+secret}, timeout=15)
        payload = response.json()
        data = payload.get("data") or {}
        if response.status_code >= 300 or not payload.get("status"):
            return False, payload.get("message") or "Paystack could not verify this reference."
        if data.get("status") != "success":
            return False, "Paystack does not show this transaction as successful."
        if str(data.get("currency") or "").upper() != "NGN":
            return False, "This transaction is not in NGN."
        if int(data.get("amount") or 0) != int(round(float(expected_ngn)*100)):
            return False, "The Paystack amount does not match the amount entered."
        return True, "Verified"
    except Exception as error:
        return False, "Paystack verification failed: "+str(error)[:120]


def _render_gym_attribution(sc):
    """Founder-only matching of existing GymPulse gym accounts to sales prospects."""
    st.markdown("#### Gym attribution")
    st.caption("Match existing gym accounts to the partner who originally brought them in. Verify the gym identity before linking; each gym can be attributed once.")
    try:
        prospects = _safe(sc.table("sales_prospects").select("id,gym_name,city,partner_user_id,gym_id,referral_token").order("created_at", desc=True).execute().data)
        gyms = _safe(sc.table("gyms").select("id,business_name,owner_id,created_at").order("business_name").execute().data)
        partners = _safe(sc.table("sales_partners").select("user_id,full_name").execute().data)
    except Exception as error:
        st.warning("Attribution records could not be loaded: " + str(error)[:160])
        return
    partner_names = {p["user_id"]: p.get("full_name") or "Sales partner" for p in partners}
    linked = [p for p in prospects if p.get("gym_id")]
    if linked:
        _gw().table([{"Gym / prospect": p.get("gym_name"), "Sales partner": partner_names.get(p.get("partner_user_id"), "Unknown"),
                      "Gym account ID": str(p.get("gym_id"))[:8]} for p in linked])
    unlinked = [p for p in prospects if not p.get("gym_id")]
    available_gyms = [g for g in gyms if not any(p.get("gym_id") == g.get("id") for p in linked)]
    if not unlinked:
        st.caption("All sales prospects are linked.")
        return
    if not available_gyms:
        st.caption("There are no unlinked gym accounts to match.")
        return
    prospect_labels = {f'{p.get("gym_name")} · {partner_names.get(p.get("partner_user_id"), "Sales partner")}': p for p in unlinked}
    gym_labels = {f'{g.get("business_name") or "Unnamed gym"} · {str(g.get("id"))[:8]}': g for g in available_gyms}
    with st.form("sales_manual_gym_attribution", border=True):
        prospect_label = st.selectbox("Sales prospect", list(prospect_labels))
        gym_label = st.selectbox("Existing GymPulse account", list(gym_labels))
        confirmed = st.checkbox("I have verified that this gym account belongs to the prospect selected above.")
        link = st.form_submit_button("Link gym account", type="primary")
    if link:
        if not confirmed:
            st.error("Confirm the gym identity before linking.")
        else:
            p, g = prospect_labels[prospect_label], gym_labels[gym_label]
            try:
                sc.table("sales_prospects").update({
                    "gym_id": g["id"], "attributed_at": datetime.now(TZ).isoformat(),
                    "attribution_method": "admin_manual", "updated_at": datetime.now(TZ).isoformat()
                }).eq("id", p["id"]).is_("gym_id", "null").execute()
                st.success(f'{g.get("business_name") or "Gym"} linked to {partner_names.get(p.get("partner_user_id"), "the sales partner")}.')
                st.rerun()
            except Exception as error:
                st.error("The gym could not be linked. It may already be attributed. " + str(error)[:180])


def render_admin(sc):
    if sc is None:
        st.warning("The server-side Supabase key is not configured, so sales administration is unavailable.")
        return
    _gw().page_header("Sales performance",
                      "A clear view of the conversations and follow-through building the pipeline.", "Internal sales")
    import gympulse_sales_coach as coach
    _me = ((st.session_state.get("user_profile") or {}).get("full_name") or "").split()
    st.markdown("## Sales assistant")
    coach.render(sc, None, _me[0] if _me else "")
    coach.render_pitch_editor(sc)
    import gympulse_sales_planner as planner
    planner.render(sc)
    import gympulse_sales_crm as sales_crm
    sales_crm.render_admin_crm(sc)
    partners = _safe(sc.table("sales_partners").select("*").order("created_at", desc=True).execute().data)
    with st.expander("Add a sales partner", expanded=not partners):
        with st.form("sales_create_partner", border=True):
            name = st.text_input("Full name")
            email = st.text_input("Work email")
            submit = st.form_submit_button("Create sales account", type="primary")
        if submit:
            ok, msg, password = create_partner(sc, name, email)
            st.session_state["sales_partner_create_result"] = (ok, msg, email.strip().lower(), password)
            st.rerun()
    invite_result = st.session_state.pop("sales_partner_create_result", None)
    if invite_result:
        ok, msg, invited_email, _ = invite_result
        (st.success if ok else st.error)(msg)
    if not partners:
        st.info("No sales partners have been added yet.")
        return
    active = [p for p in partners if p.get("status") == "active"]
    _gw().kpi_row([("Active sales partners", len(active), "lime", f"{len(partners)} added in total")])
    selected = st.selectbox("Review partner", [p["user_id"] for p in partners],
                            format_func=lambda uid: next(p["full_name"] for p in partners if p["user_id"] == uid))
    partner = next(p for p in partners if p["user_id"] == selected)
    with st.expander("Gym attribution", expanded=True):
        _render_gym_attribution(sc)
    st.markdown("### Milestones, commission and account access")
    setting_rows = _safe(sc.table("sales_partner_settings").select("*").eq("partner_user_id",selected).limit(1).execute().data)
    settings = setting_rows[0] if setting_rows else {}
    targets = settings.get("milestone_targets") or {"gyms_identified":30,"gyms_contacted":25,"demos_completed":0,"trials_activated":0,"conversions":0}
    with st.expander("Set weekly milestones and commission rates"):
        with st.form("sales_rates_"+selected,border=True):
            first_rate = st.number_input("First successful payment commission (%)",0.0,100.0,float(settings.get("first_payment_rate",100.0)),1.0)
            recurring_rate = st.number_input("Recurring payment commission (%)",0.0,100.0,float(settings.get("recurring_rate",20.0)),1.0)
            vals = {}
            for label,key,default in [("Gyms identified per week","gyms_identified",30),("Gyms contacted per week","gyms_contacted",25),("Demos completed per week","demos_completed",0),("Trials started per week","trials_activated",0),("Paying conversions per week","conversions",0)]:
                vals[key] = st.number_input(label,0,10000,int(targets.get(key,default)),1,key="sales_target_"+selected+"_"+key)
            save = st.form_submit_button("Save milestones and rates",type="primary")
        if save:
            sc.table("sales_partner_settings").upsert({"partner_user_id":selected,"first_payment_rate":first_rate,"recurring_rate":recurring_rate,"milestone_targets":vals,"updated_at":datetime.now(TZ).isoformat()},on_conflict="partner_user_id").execute()
            st.success("Milestones and commission rates saved.")
            st.rerun()
    st.markdown("#### Record a verified subscription payment")
    sales_prospects = _safe(sc.table("sales_prospects").select("id,gym_name,status").eq("partner_user_id",selected).order("gym_name").execute().data)
    if sales_prospects:
        with st.form("sales_payment_"+selected,border=True):
            choices = {p["gym_name"]+" · "+p["status"]:p for p in sales_prospects}
            choice = st.selectbox("Gym",list(choices))
            amount = st.number_input("Successful payment amount (NGN)",min_value=0.01,value=10000.0,step=1000.0)
            reference = st.text_input("Unique Paystack transaction reference")
            paid_date = st.date_input("Payment date",value=_today())
            record = st.form_submit_button("Record payment and calculate commission",type="primary")
        if record:
            prospect = choices[choice]
            if not reference.strip():
                st.error("Enter the Paystack reference.")
            else:
                payment_ok, payment_message = _verify_paystack_payment(reference, amount)
                if not payment_ok:
                    st.error(payment_message)
                else:
                    previous = _safe(sc.table("sales_commissions").select("id").eq("partner_user_id",selected).eq("prospect_id",prospect["id"]).eq("payment_verified",True).execute().data)
                    sequence = len(previous)+1
                    rate = float(settings.get("first_payment_rate",100.0) if sequence==1 else settings.get("recurring_rate",20.0))
                    try:
                        sc.table("sales_commissions").insert({"partner_user_id":selected,"prospect_id":prospect["id"],"gym_name":prospect["gym_name"],"payment_reference":reference.strip(),"payment_amount":float(amount),"commission_rate":rate,"commission_amount":round(float(amount)*rate/100,2),"payment_sequence":sequence,"payment_verified":True,"paid_at":datetime.combine(paid_date,time(12),TZ).isoformat()}).execute()
                        if prospect.get("status")!="Won":
                            sc.table("sales_prospects").update({"status":"Won","updated_at":datetime.now(TZ).isoformat()}).eq("id",prospect["id"]).eq("partner_user_id",selected).execute()
                        st.success("Payment recorded. Commission: NGN "+format(amount*rate/100,",.2f"))
                        st.rerun()
                    except Exception as error:
                        st.error("Payment not recorded. Check that the Paystack reference is unique. "+str(error)[:160])
    st.markdown("#### Partner account")
    st.caption("Passwords are private. You can send a secure setup/reset email, but you cannot view or set the partner's password.")
    account_cols = st.columns([1, 1.5])
    try:
        auth_user = sc.auth.admin.get_user_by_id(selected)
        auth_user = getattr(auth_user, "user", None) or auth_user
        meta = getattr(auth_user, "user_metadata", {}) or {}
        last_sign_in = getattr(auth_user, "last_sign_in_at", None)
        setup_done = bool(meta.get("password_setup_complete"))
        account_cols[0].markdown(f"Password setup: **{'Complete' if setup_done else 'Pending'}**")
        account_cols[1].caption("Last sign-in: " + (str(last_sign_in).replace("T", " ")[:19] if last_sign_in else "No sign-in recorded"))
    except Exception:
        account_cols[0].markdown("Password setup: **Status unavailable**")
        account_cols[1].caption("Supabase account metadata could not be loaded.")
    if st.button("Send password setup / reset email", key="sales_reset_"+selected, type="secondary"):
        if _send_password_setup_email(sc, partner.get("email", "")):
            st.success("Password setup/reset email sent to "+partner.get("email", "the partner")+".")
        else:
            st.error("Could not send the password email. Check Supabase Auth email configuration.")
    commission_rows = _safe(sc.table("sales_commissions").select("*").eq("partner_user_id",selected).eq("payment_verified",True).order("paid_at",desc=True).execute().data)
    first_earned = sum(float(x.get("commission_amount") or 0) for x in commission_rows if x.get("payment_sequence")==1)
    recurring_earned = sum(float(x.get("commission_amount") or 0) for x in commission_rows if x.get("payment_sequence",1)>1)
    total_earned = first_earned + recurring_earned
    _gw().kpi_row([("First-payment commission", _naira(first_earned), "cyan", "From first payments"),
                   ("Recurring commission", _naira(recurring_earned), "cyan", "From renewals"),
                   ("Total commission earned", _naira(total_earned), "lime", "Verified payments only")])
    if commission_rows:
        _gw().table([{"Gym": x.get("gym_name"), "Payment reference": x.get("payment_reference"),
                      "Payment amount": _naira(x.get("payment_amount")), "Commission": _naira(x.get("commission_amount")),
                      "Type": "First payment" if x.get("payment_sequence") == 1 else "Recurring",
                      "Date": _when(x.get("paid_at"))} for x in commission_rows],
                    pills={"Type": {"First payment": "lime", "Recurring": "cyan"}})
    today = _today()
    start = today - timedelta(days=today.weekday())
    m = weekly_metrics(sc, selected, start, today)
    import gympulse_milestones as gm
    gm.render_founder(sc, partner, m)
    _gw().kpi_row([("Gyms identified", m["gyms_identified"], "cyan", "This week"),
                   ("Gyms contacted", m["gyms_contacted"], "cyan", "This week"),
                   ("Conversations", m["meaningful_conversations"], "cyan", "This week"),
                   ("Demos completed", m["demos_completed"], "lime", "This week")])
    st.markdown(f"#### {partner['full_name']}: this week")
    _gw().table(_activity_rows(m))
    st.markdown("#### Monthly history")
    months = []
    cursor = today.replace(day=1)
    for _ in range(6):
        months.append(cursor)
        cursor = (cursor - timedelta(days=1)).replace(day=1)
    month_start = st.selectbox("Reporting month", months, format_func=lambda d: d.strftime("%B %Y"),
                               key=f"sales_month_{selected}")
    month_end = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    monthly = weekly_metrics(sc, selected, month_start, month_end)
    _gw().table(_activity_rows(monthly))
    checkins = _safe(sc.table("sales_daily_checkins").select("*").eq("partner_user_id", selected)
                     .order("checkin_date", desc=True).limit(180).execute().data)
    st.markdown("#### Attendance & daily work log")
    if checkins:
        attendance_rows = []
        for item in checkins:
            cin = item.get("clock_in_at")
            cout = item.get("clock_out_at")
            duration = "—"
            if cin and cout:
                try:
                    seconds = (datetime.fromisoformat(cout.replace("Z", "+00:00")) -
                               datetime.fromisoformat(cin.replace("Z", "+00:00"))).total_seconds()
                    duration = f"{max(0, seconds) / 3600:.1f} hrs"
                except Exception:
                    pass
            attendance_rows.append({"Date": item.get("checkin_date"), "Status": item.get("work_status") or ("Clocked out" if cout else "Clocked in" if cin else "No clock record"),
                                    "Clock in": str(cin).replace("T", " ")[:19] if cin else "—",
                                    "Clock out": str(cout).replace("T", " ")[:19] if cout else "—", "Duration": duration})
        _gw().table(attendance_rows, pills={"Status": {"Clocked out": "lime", "Clocked in": "cyan",
                                                       "No clock record": "grey"}})
        for item in checkins:
            with st.expander("Workday · " + str(item.get("checkin_date"))):
                for label, key in [("Focus", "start_note"), ("Wins", "wins"), ("Blockers", "blockers"), ("End of day", "end_note")]:
                    if item.get(key):
                        st.markdown(f"**{label}:** {item[key]}")
    else:
        st.caption("No attendance or daily work records yet.")

    st.markdown("#### Logged sales activities")
    activity_rows = _safe(sc.table("sales_activities").select("activity_date,activity_type,notes,created_at,prospect_id")
                          .eq("partner_user_id", selected).order("created_at", desc=True).limit(250).execute().data)
    if activity_rows:
        activity_prospects = {p.get("id"): p.get("gym_name") for p in _safe(sc.table("sales_prospects").select("id,gym_name").eq("partner_user_id", selected).execute().data)}
        _gw().table([{"Date": _when(a.get("activity_date")), "Time": str(a.get("created_at") or "")[11:16],
                      "Gym": activity_prospects.get(a.get("prospect_id"), "–"),
                      "Activity": str(a.get("activity_type") or "").replace("_", " ").capitalize(),
                      "Notes / next step": a.get("notes") or "–"} for a in activity_rows],
                    wide=("Notes / next step",))
    else:
        st.caption("No sales activities have been logged yet.")
    st.markdown("#### Gym pipeline and discovery notes")
    prospects = _safe(sc.table("sales_prospects").select("*").eq("partner_user_id", selected)
                      .order("updated_at", desc=True).execute().data)
    if prospects:
        _gw().table([{"Gym": p["gym_name"], "Location": p.get("city"), "Contact": p.get("contact_name"),
                      "Stage": p.get("status"), "Pain points": p.get("pain_points"),
                      "Ideal solution": p.get("ideal_solution"), "Next follow-up": _when(p.get("next_follow_up_at"))}
                     for p in prospects],
                    pills={"Stage": STAGE_TONES}, wide=("Pain points", "Ideal solution"))
    else:
        st.caption("No gyms in this partner's pipeline yet.")
