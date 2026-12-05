"""GymPulse AI · Sales Partner workspace.
Separate from gym staff and every gym's operational records.
"""
from datetime import datetime, date, time, timedelta
from zoneinfo import ZoneInfo
import secrets
import streamlit as st
import pandas as pd

TZ = ZoneInfo("Africa/Lagos")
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
    rows = _safe(db.table('sales_partner_settings').select('*').eq('partner_user_id', pid).limit(1).execute().data)
    settings = rows[0] if rows else {}
    targets = settings.get('milestone_targets') or {'gyms_identified':30,'gyms_contacted':25,'demos_completed':0,'trials_activated':0,'conversions':0}
    today = _today()
    metrics = weekly_metrics(db, pid, today-timedelta(days=today.weekday()), today)
    st.markdown('#### Milestones')
    cols = st.columns(2)
    for i, item in enumerate([('Gyms identified','gyms_identified'),('Gyms contacted','gyms_contacted'),('Demos completed','demos_completed'),('Trials started','trials_activated'),('Paying conversions','conversions')]):
        label,key=item
        target=int(targets.get(key,0))
        with cols[i%2]:
            if target > 0:
                st.markdown(f'**{label}** · {metrics.get(key,0)} / {target}')
                st.progress(min(metrics.get(key,0)/target,1.0))
            else:
                st.markdown(f'**{label}** · {metrics.get(key,0)}')
                st.caption('No target set')
    commissions = _safe(db.table('sales_commissions').select('*').eq('partner_user_id',pid).eq('payment_verified',True).execute().data)
    first=sum(float(x.get('commission_amount') or 0) for x in commissions if x.get('payment_sequence')==1)
    recurring=sum(float(x.get('commission_amount') or 0) for x in commissions if x.get('payment_sequence',1)>1)
    c1,c2,c3=st.columns(3)
    c1.metric('First-payment commission',f'NGN {first:,.2f}')
    c2.metric('Recurring commission',f'NGN {recurring:,.2f}')
    c3.metric('Total earned',f'NGN {first+recurring:,.2f}')

def render_partner(db, partner):
    pid = partner["user_id"]
    name = partner.get("full_name") or "Sales partner"
    st.markdown('<div class="section-label">GYMPULSE AI · SALES</div>', unsafe_allow_html=True)
    st.title("Good work starts with good conversations.")
    st.caption(f"Your sales workspace · {name}")
    with st.expander("Profile & password"):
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
    _render_partner_milestones(db, pid)
    st.divider()
    today = _today()
    week_start = today - timedelta(days=today.weekday())
    m = weekly_metrics(db, pid, week_start, today)
    cols = st.columns(4)
    for c, label, key in zip(cols, ["Gyms identified", "Gyms contacted", "Real conversations", "Demos completed"],
                             ["gyms_identified", "gyms_contacted", "meaningful_conversations", "demos_completed"]):
        c.metric(label, m[key])
    target_a, target_b = st.columns(2)
    target_a.markdown(f"**Gym discovery** · {m['gyms_identified']} / 30 this week")
    target_a.progress(min(m["gyms_identified"] / 30, 1.0))
    target_b.markdown(f"**Gym outreach** · {m['gyms_contacted']} / 25 this week")
    target_b.progress(min(m["gyms_contacted"] / 25, 1.0))
    st.markdown("#### Today's check-in")
    existing = _safe(db.table("sales_daily_checkins").select("*").eq("partner_user_id", pid)
                     .eq("checkin_date", today.isoformat()).limit(1).execute().data)
    old = existing[0] if existing else {}
    with st.form("sales_daily_checkin", border=True):
        start_note = st.text_area("What are you focusing on today?", value=old.get("start_note") or "",
                                  placeholder="e.g. Reach out to gyms in Lekki and follow up with yesterday's demos.")
        wins = st.text_area("Progress or wins", value=old.get("wins") or "", height=75)
        blockers = st.text_area("Anything slowing you down?", value=old.get("blockers") or "", height=75)
        end_note = st.text_area("End-of-day note", value=old.get("end_note") or "", height=75)
        save = st.form_submit_button("Save today's check-in", type="primary", use_container_width=True)
    if save:
        payload = {"partner_user_id": pid, "checkin_date": today.isoformat(), "start_note": start_note,
                   "wins": wins, "blockers": blockers, "end_note": end_note, "updated_at": datetime.now(TZ).isoformat()}
        db.table("sales_daily_checkins").upsert(payload, on_conflict="partner_user_id,checkin_date").execute()
        st.success("Today's check-in is saved.")
        st.rerun()

    st.divider()
    left, right = st.columns([1.15, .85])
    with left:
        st.markdown("#### Add a gym to your pipeline")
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
                       "ideal_solution": ideal.strip() or None, "conversation_notes": notes.strip() or None}
                created = db.table("sales_prospects").insert(row).execute().data or []
                if created:
                    prospect_id = created[0]["id"]
                    if status != "Identified":
                        _log_activity(db, pid, prospect_id, "outreach", "Initial gym contact recorded with prospect.")
                    stage_event = {"Conversation": "meaningful_conversation", "Demo booked": "demo_booked",
                                   "Demo completed": "demo_completed", "Trial active": "trial_activated",
                                   "Won": "conversion"}.get(status)
                    if stage_event:
                        _log_activity(db, pid, prospect_id, stage_event, notes)
                    st.success(f"{gym.strip()} added to your pipeline.")
                    st.rerun()
    with right:
        st.markdown("#### Record an activity")
        prospects = _safe(db.table("sales_prospects").select("id,gym_name,status")
                          .eq("partner_user_id", pid).order("gym_name").execute().data)
        if prospects:
            labels = {f'{p["gym_name"]} · {p["status"]}': p for p in prospects}
            with st.form("sales_activity", border=True):
                chosen = st.selectbox("Gym", list(labels))
                kind = st.selectbox("What happened?", [
                    ("outreach", "Contacted the gym"), ("meaningful_conversation", "Meaningful conversation"),
                    ("demo_booked", "Demo booked"), ("demo_completed", "Demo completed"),
                    ("trial_activated", "30-day trial activated"), ("follow_up", "Follow-up completed"),
                    ("conversion", "Became a paying customer")], format_func=lambda x: x[1])
                detail = st.text_area("What happened / next step?")
                record = st.form_submit_button("Save activity", type="primary", use_container_width=True)
            if record:
                p = labels[chosen]
                _log_activity(db, pid, p["id"], kind[0], detail)
                st.success("Activity recorded.")
                st.rerun()
        else:
            st.caption("Add a gym first. Activities are always linked to a real prospect.")

    st.divider()
    st.markdown("#### Your pipeline")
    prospects = _safe(db.table("sales_prospects").select("*").eq("partner_user_id", pid)
                      .order("updated_at", desc=True).execute().data)
    if prospects:
        for p in prospects:
            with st.container(border=True):
                h, stage_col, delete_col = st.columns([1.5, 1, .55])
                h.markdown(f"**{p['gym_name']}**")
                h.caption(" · ".join(x for x in [p.get("city"), p.get("contact_name"), p.get("contact_role")] if x))
                if p.get("referral_token"):
                    referral_url = "https://usegympulseai.com/?start=1&sales_ref=" + str(p["referral_token"])
                    st.caption("Prospect-specific sign-up link")
                    st.code(referral_url, language=None)
                stage_col.markdown(f"**{p.get('status','Identified')}**")
                delete_key = f"sales_delete_confirm_{p['id']}"
                if delete_col.button("Delete", key=f"sales_delete_open_{p['id']}", type="secondary"):
                    st.session_state[delete_key] = False
                    st.session_state["sales_delete_target"] = p["id"]
                    st.rerun()
                if st.session_state.get("sales_delete_target") == p["id"]:
                    if p.get("gym_id"):
                        st.warning("This prospect is linked to a registered GymPulse gym account and cannot be deleted. This protects signup attribution.")
                        if st.button("Close", key=f"sales_delete_close_{p['id']}"):
                            st.session_state.pop("sales_delete_target", None)
                            st.rerun()
                    else:
                        commission_rows = _safe(db.table("sales_commissions").select("id").eq("prospect_id", p["id"]).limit(1).execute().data)
                        if commission_rows:
                            st.warning("This prospect has commission/payment history and cannot be deleted. Keep it for accurate records.")
                            if st.button("Close", key=f"sales_delete_close_{p['id']}"):
                                st.session_state.pop("sales_delete_target", None)
                                st.rerun()
                        else:
                            st.warning(f"Delete {p['gym_name']} permanently? This cannot be undone.")
                            confirm_delete = st.checkbox("Yes, permanently delete this prospect.", key=delete_key)
                            confirm_col, cancel_col = st.columns(2)
                            if confirm_col.button("Confirm delete", key=f"sales_delete_confirm_btn_{p['id']}", type="primary", disabled=not confirm_delete):
                                try:
                                    db.table("sales_prospects").delete().eq("id", p["id"]).eq("partner_user_id", pid).is_("gym_id", "null").execute()
                                    st.session_state.pop("sales_delete_target", None)
                                    st.success("Prospect deleted.")
                                    st.rerun()
                                except Exception as error:
                                    st.error("Could not delete this prospect: " + str(error)[:160])
                            if cancel_col.button("Cancel", key=f"sales_delete_cancel_{p['id']}"):
                                st.session_state[delete_key] = False
                                st.session_state.pop("sales_delete_target", None)
                                st.rerun()
                if p.get("pain_points"):
                    st.markdown(f"**Their challenge:** {p['pain_points']}")
                if p.get("ideal_solution"):
                    st.markdown(f"**What they want:** {p['ideal_solution']}")
                with st.expander("Update stage, notes and follow-up"):
                    with st.form(f"sales_update_{p['id']}"):
                        new_stage = st.selectbox("Stage", STAGES, index=STAGES.index(p.get("status","Identified")) if p.get("status") in STAGES else 0)
                        next_date = st.date_input("Next follow-up date", value=pd.to_datetime(p["next_follow_up_at"]).date() if p.get("next_follow_up_at") else None)
                        new_notes = st.text_area("Update conversation notes", value=p.get("conversation_notes") or "")
                        update = st.form_submit_button("Save changes")
                    if update:
                        patch = {"status": new_stage, "conversation_notes": new_notes,
                                 "next_follow_up_at": datetime.combine(next_date, time(9), TZ).isoformat() if next_date else None,
                                 "updated_at": datetime.now(TZ).isoformat()}
                        db.table("sales_prospects").update(patch).eq("id", p["id"]).eq("partner_user_id", pid).execute()
                        if new_stage != p.get("status"):
                            event = {"Contacted": "outreach", "Conversation": "meaningful_conversation",
                                     "Demo booked": "demo_booked", "Demo completed": "demo_completed",
                                     "Trial active": "trial_activated", "Won": "conversion"}.get(new_stage)
                            if event:
                                _log_activity(db, pid, p["id"], event, f"Pipeline moved to {new_stage}.")
                        st.success("Gym record updated.")
                        st.rerun()
    else:
        st.info("Your pipeline is empty. Add the first gym you want to speak with.")

    st.divider()
    st.markdown("#### This week's activity")
    labels = [("Gyms identified","gyms_identified"),("Gyms contacted","gyms_contacted"),
              ("Meaningful conversations","meaningful_conversations"),("Demos booked","demos_booked"),
              ("Demos completed","demos_completed"),("Trials activated","trials_activated"),("Conversions","conversions")]
    st.dataframe(pd.DataFrame([{"Activity": a, "This week": m[k]} for a,k in labels]), hide_index=True, use_container_width=True)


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
        st.dataframe(pd.DataFrame([{"Gym / prospect": p.get("gym_name"), "Sales partner": partner_names.get(p.get("partner_user_id"), "Unknown"), "Gym account ID": p.get("gym_id")} for p in linked]), hide_index=True, use_container_width=True)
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
    st.markdown('<div class="section-label">GYMPULSE AI · INTERNAL SALES</div>', unsafe_allow_html=True)
    st.title("Sales performance")
    st.caption("A clear view of the conversations and follow-through building the pipeline.")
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
    st.metric("Active sales partners", len(active))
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
        account_cols[0].metric("Password setup", "Complete" if setup_done else "Pending")
        account_cols[1].caption("Last sign-in: " + (str(last_sign_in).replace("T", " ")[:19] if last_sign_in else "No sign-in recorded"))
    except Exception:
        account_cols[0].metric("Password setup", "Status unavailable")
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
    earn_cols = st.columns(3)
    earn_cols[0].metric("First-payment commission","NGN "+format(first_earned,",.2f"))
    earn_cols[1].metric("Recurring commission","NGN "+format(recurring_earned,",.2f"))
    earn_cols[2].metric("Total commission earned","NGN "+format(total_earned,",.2f"))
    if commission_rows:
        st.dataframe(pd.DataFrame([{"Gym":x.get("gym_name"),"Payment reference":x.get("payment_reference"),"Payment amount":x.get("payment_amount"),"Commission":x.get("commission_amount"),"Type":"First payment" if x.get("payment_sequence")==1 else "Recurring","Date":x.get("paid_at")} for x in commission_rows]),hide_index=True,use_container_width=True)
    today = _today()
    start = today - timedelta(days=today.weekday())
    m = weekly_metrics(sc, selected, start, today)
    cols = st.columns(4)
    for c, label, key in zip(cols, ["Gyms identified","Gyms contacted","Conversations","Demos completed"],
                             ["gyms_identified","gyms_contacted","meaningful_conversations","demos_completed"]):
        c.metric(label, m[key])
    st.markdown(f"#### {partner['full_name']} · this week")
    st.dataframe(pd.DataFrame([{"Activity": k.replace("_"," ").title(), "Count": v} for k,v in m.items()]),
                 hide_index=True, use_container_width=True)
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
    st.dataframe(pd.DataFrame([{"Activity": k.replace("_"," ").title(), "Count": v} for k,v in monthly.items()]),
                 hide_index=True, use_container_width=True)
    checkins = _safe(sc.table("sales_daily_checkins").select("*").eq("partner_user_id", selected)
                     .order("checkin_date", desc=True).limit(180).execute().data)
    st.markdown("#### Daily check-ins")
    if checkins:
        for item in checkins:
            with st.expander(item["checkin_date"]):
                for label, key in [("Focus","start_note"),("Wins","wins"),("Blockers","blockers"),("End of day","end_note")]:
                    if item.get(key):
                        st.markdown(f"**{label}:** {item[key]}")
    else:
        st.caption("No daily check-ins yet.")
    st.markdown("#### Gym pipeline and discovery notes")
    prospects = _safe(sc.table("sales_prospects").select("*").eq("partner_user_id", selected)
                      .order("updated_at", desc=True).execute().data)
    if prospects:
        st.dataframe(pd.DataFrame([{"Gym":p["gym_name"],"Location":p.get("city"),"Contact":p.get("contact_name"),
            "Stage":p.get("status"),"Pain points":p.get("pain_points"),"Ideal solution":p.get("ideal_solution"),
            "Next follow-up":p.get("next_follow_up_at")} for p in prospects]),
            hide_index=True, use_container_width=True)
    else:
        st.caption("No gyms in this partner's pipeline yet.")
