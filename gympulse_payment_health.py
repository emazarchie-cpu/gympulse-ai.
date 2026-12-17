"""Payment Health monitoring over the existing Paystack event journal."""
from datetime import datetime, timezone
import streamlit as st


def _service():
    try:
        import gympulse_memberpay as gmp
        return gmp._service()
    except Exception:
        return None


def _gym_id(row):
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    md = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    return str(md.get("gym_id") or "")


STALE_SECONDS = 600  # a "processing" event younger than this is still being handled


def _needs_attention(row, now=None):
    """A successful charge that failed, or has sat in processing for 10 minutes or more."""
    if row.get("event") != "charge.success":
        return False
    if row.get("status") == "failed":
        return True
    if row.get("status") != "processing":
        return False
    try:
        received = datetime.fromisoformat(str(row.get("received_at")).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if received.tzinfo is None:
        received = received.replace(tzinfo=timezone.utc)
    return ((now or datetime.now(timezone.utc)) - received).total_seconds() >= STALE_SECONDS


def _fmt(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    except (TypeError, ValueError):
        return "Not recorded"


def render_gym(supabase, gym_id):
    st.markdown("### Payment Health")
    st.caption("Monitoring of your existing Paystack connection and payment processing.")
    sc = _service()
    if not sc:
        st.warning("Payment monitoring is temporarily unavailable. Your existing payment process is unchanged.")
        return
    try:
        import gympulse_memberpay as gmp
        account = gmp.gym_account(sc, gym_id)
        events = sc.table("paystack_webhook_events").select("*").order("received_at", desc=True).limit(500).execute().data or []
    except Exception:
        st.warning("Payment activity could not be retrieved just now.")
        return
    own = [r for r in events if _gym_id(r) == str(gym_id)]
    pending = [r for r in own if _needs_attention(r)]
    processed = [r for r in own if r.get("status") == "processed"]
    c = st.columns(3)
    c[0].metric("Paystack settlement", "Connected" if account else "Not connected")
    c[1].metric("Processed webhook events", len(processed))
    c[2].metric("Successful payments pending", len(pending))
    if pending:
        st.warning("A successful-payment event has not completed processing. GymPulse is tracking it; the member should not be asked to pay again.")
        for row in pending[:5]:
            st.caption(f"Reference {row.get('reference') or 'unavailable'}, {str(row.get('status')).lower()}, received {_fmt(row.get('received_at'))}")
    elif account:
        st.success("No unresolved successful-payment webhook events are currently recorded.")
    else:
        st.info("Connect your settlement account under Renewal automation to accept online payments.")
    last_payment = "Not recorded"
    try:
        import gympulse_revenue as gr
        payments = gr.load_payments(supabase, gym_id)
        if payments is not None and not payments.empty:
            method = payments.get("method")
            recent = payments[method.fillna("").astype(str).str.contains("paystack", case=False, regex=False)]
            if not recent.empty:
                last_payment = _fmt(recent.iloc[0].get("created_at"))
    except Exception:
        pass
    a, b = st.columns(2)
    a.metric("Last processed webhook", _fmt(processed[0].get("processed_at")) if processed else "Not recorded")
    b.metric("Last successful payment", last_payment)
    st.caption("Settlement setup is shown separately from transaction verification and webhook processing. A running webhook server alone is not treated as proof that payments are healthy.")


def _retry(sc, row):
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    ref = str(row.get("reference") or data.get("reference") or "")
    if row.get("event") != "charge.success" or not ref:
        return False, "Only successful charge events with a reference can be retried."
    try:
        import gympulse_memberpay as gmp
        ok, message, _ = gmp.apply(ref, sc)  # independently verifies with Paystack; apply() is idempotent
        if not ok:
            return False, message
        sc.table("paystack_webhook_events").update({
            "status": "processed", "processed_at": datetime.now(timezone.utc).isoformat(), "error": None
        }).eq("id", row["id"]).execute()
        return True, message
    except Exception as error:
        try:
            sc.table("paystack_webhook_events").update({"status": "failed", "error": str(error)[:1000]}).eq("id", row["id"]).execute()
        except Exception:
            pass
        return False, str(error)[:300]


def render_admin(sc):
    st.subheader("Payment Health")
    st.caption("Founder-only platform-wide monitoring. Gym and member details are not exposed in gym workspaces.")
    if not sc:
        st.warning("Server-side Supabase client unavailable.")
        return
    try:
        events = sc.table("paystack_webhook_events").select("*").order("received_at", desc=True).limit(1000).execute().data or []
        gyms = {str(g["id"]): g.get("business_name") or "Gym" for g in sc.table("gyms").select("id,business_name").execute().data or []}
    except Exception as error:
        st.error(f"Could not read payment events: {error}")
        st.info("Confirm sql/phase62_secure_renewals.sql is applied.")
        return
    processed = [r for r in events if r.get("status") == "processed"]
    failed = [r for r in events if r.get("status") == "failed"]
    processing = [r for r in events if r.get("status") == "processing"]
    pending = [r for r in events if _needs_attention(r)]
    c = st.columns(5)
    for col, label, value in zip(c, ["Events received", "Processed", "Failed", "Processing", "Successful payments pending"],
                                 [len(events), len(processed), len(failed), len(processing), len(pending)]):
        col.metric(label, value)
    st.caption(f"Latest event received {_fmt(events[0].get('received_at')) if events else 'never'}. "
               f"Latest processed {_fmt(processed[0].get('processed_at')) if processed else 'never'}.")
    if pending:
        st.markdown("**Successful payments not yet fully applied**")
        for row in pending[:50]:
            cols = st.columns([2, 2, 2, 1])
            cols[0].write(gyms.get(_gym_id(row), "Gym not identified"))
            cols[1].write(row.get("reference") or "No reference")
            cols[2].write(f"{str(row.get('status')).title()}, {_fmt(row.get('received_at'))}")
            if cols[3].button("Retry safely", key=f"ph_retry_{row.get('id')}", type="primary"):
                with st.spinner("Re-verifying with Paystack and applying renewal…"):
                    ok, message = _retry(sc, row)
                (st.success if ok else st.error)(message)
                st.rerun()
    if failed:
        st.markdown("**Failed webhook events**")
        st.dataframe([{"Gym": gyms.get(_gym_id(r), "Unidentified"), "Event": r.get("event"),
                       "Reference": r.get("reference") or "—", "Received": _fmt(r.get("received_at")),
                       "Error": str(r.get("error") or "No error detail")[:180]} for r in failed[:100]],
                     use_container_width=True, hide_index=True)
    st.markdown("**Reconciliation**")
    st.metric("Successful charge events processed", len([r for r in processed if r.get("event") == "charge.success"]))
    st.caption("Current scheduled Paystack sync covers GymPulse subscription billing, not a complete scheduled member-renewal reconciliation. Founder retry re-verifies each payment with Paystack before applying it.")
