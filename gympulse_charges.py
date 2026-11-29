"""GymPulse AI · Charges to a member's balance need the member's OK (sql/phase64_member_approved_charges.sql).

Nobody at the gym can put money on a member's balance by themselves any more. A shop sale "on their balance",
or a balance staff add, waits as a pending charge until the member approves it:
  * in their member app (Approve / This isn't mine), or
  * at the desk, by scanning the live code in their app (it changes every 30 seconds, so it proves they're there).
A database trigger blocks every other way of raising a balance. "This isn't mine" shows to the owner as disputed.
"""
import time
import pandas as pd
import streamlit as st

import gympulse_workspaces as gw


def _naira(x):
    return f"₦{float(x or 0):,.0f}"


def _when(t):
    t = pd.to_datetime(t, errors="coerce", utc=True)
    if pd.isna(t):
        return ""
    t = t.tz_convert(gw.APP_TZ)
    today = gw.today_local()
    return (f"today {t:%H:%M}" if t.date() == today else f"{t:%a %-d %b, %H:%M}")


def load(client, gym_id, status=("pending",), member_id=None, days=60):
    try:
        q = client.table("balance_charges").select("*").eq("gym_id", gym_id).in_("status", list(status))
        if member_id:
            q = q.eq("member_id", member_id)
        since = (pd.Timestamp.utcnow() - pd.Timedelta(days=days)).isoformat()
        return q.gte("created_at", since).order("created_at", desc=True).limit(200).execute().data or []
    except Exception:
        return None


def request(supabase, gym_id, member_id, amount, what, by, source="staff"):
    res = supabase.rpc("balance_charge_request", {"p_gym_id": gym_id, "p_member_id": member_id,
                                                  "p_amount": float(amount), "p_what": what, "p_by": by or "",
                                                  "p_source": source}).execute().data
    res = res[0] if isinstance(res, list) and res else res
    return isinstance(res, dict) and res.get("ok"), (res or {}).get("error", "")


def _service():
    import gympulse_admin as gadm
    return gadm.service_client()


def decide(charge_id, approve, how):
    sc = _service()
    if sc is None:
        return False
    res = sc.rpc("balance_charge_decide", {"p_charge": charge_id, "p_approve": bool(approve), "p_how": how}).execute().data
    res = res[0] if isinstance(res, list) and res else res
    return isinstance(res, dict) and res.get("ok")


def code_matches(typed, member_id, key, now=None):
    """True when `typed` is this member's live code from their app, from the last minute or so."""
    import gympulse_door as gdoor
    t = "".join(ch for ch in str(typed or "").upper() if ch.isalnum())
    if not (key and len(t) == 23 and t.startswith("L")):
        return False
    now = now if now is not None else time.time()
    return any(t == gdoor.live_code(member_id, key, now + d * 30) for d in (-2, -1, 0, 1))


# ------------------------------------------------------------------ staff: pending and disputed charges
def render_staff(supabase, gym_id, names=None, compact=False):
    rows = load(supabase, gym_id)
    if rows is None:
        st.caption("Member-approved charges need a one-time database update: sql/phase64_member_approved_charges.sql.")
        return
    disputed = [] if compact else (load(supabase, gym_id, ("declined",), days=30) or [])
    if not rows and not disputed:
        return
    if names is None:
        try:
            ms = gw.fetch_all(supabase.table("members").select("id, full_name").eq("gym_id", gym_id).order("id"))
            names = {m["id"]: m["full_name"] for m in ms}
        except Exception:
            names = {}
    if rows:
        st.markdown('<div class="section-label">Waiting for the member to approve</div>', unsafe_allow_html=True)
        st.caption("These are not on anyone's balance yet. The member approves in their member app, or scan the "
                   "live code in their app here. Nobody at the gym can approve for them.")
    key = None
    for r in rows:
        name = gw._text(names.get(r["member_id"]), "Member")
        with st.container(border=True, key=f"chg_{r['id']}"):
            a, b = st.columns([3, 1.2], vertical_alignment="center")
            a.markdown(f"**{gw._esc(name)}** · **{_naira(r['amount'])}**  \n"
                       f"<small>{gw._esc(r['what'])} · added by {gw._esc(gw._text(r.get('created_by'), 'staff'))}, "
                       f"{_when(r['created_at'])}</small>", unsafe_allow_html=True)
            if b.button("Cancel", key=f"chg_x_{r['id']}", type="tertiary", use_container_width=True):
                supabase.rpc("balance_charge_cancel", {"p_charge": r["id"]}).execute()
                st.rerun()
            c1, c2 = st.columns([3, 1.2], vertical_alignment="bottom")
            typed = c1.text_input("Scan the live code in their app", key=f"chg_code_{r['id']}",
                                  placeholder="Scan their app's QR code here", label_visibility="collapsed")
            if c2.button("Approve", key=f"chg_ok_{r['id']}", type="primary", use_container_width=True,
                         disabled=not typed):
                if key is None:
                    try:
                        key = (supabase.table("gyms").select("device_key").eq("id", gym_id).limit(1).execute()
                               .data or [{}])[0].get("device_key") or ""
                    except Exception:
                        key = ""
                if code_matches(typed, r["member_id"], key) and decide(r["id"], True, "live code at the desk"):
                    gw.bump_data_version()
                    st.session_state["chg_flash"] = f"{name} approved {_naira(r['amount'])}. It's now on their balance."
                    st.rerun()
                else:
                    st.error(f"That isn't {name.split(' ')[0]}'s live code. Ask them to open their member app and "
                             "show the code, or approve it there.")
    flash = st.session_state.pop("chg_flash", None)
    if flash:
        st.success(flash)
    if disputed:
        st.markdown('<div class="section-label">Members said "This isn\'t mine"</div>', unsafe_allow_html=True)
        for r in disputed:
            st.markdown(f"- **{gw._esc(gw._text(names.get(r['member_id']), 'Member'))}** · {_naira(r['amount'])} · "
                        f"{gw._esc(r['what'])} · added by {gw._esc(gw._text(r.get('created_by'), 'staff'))}, "
                        f"{_when(r['created_at'])}")
        st.caption("These never reached their balance. Check with the staff member who added them.")


# ------------------------------------------------------------------ the member app
def render_member(sc, m):
    rows = load(sc, m["gym_id"], member_id=m["id"], days=30)
    if not rows:
        return
    total = sum(float(r["amount"]) for r in rows)
    gw._md(f'<div class="mp2-alert"><span><b>{len(rows)} charge{"s" if len(rows) != 1 else ""}</b> waiting for '
           f'your OK</span><b>{_naira(total)}</b></div>')
    for r in rows:
        with st.container(border=True, key=f"mchg_{r['id']}"):
            st.markdown(f"**{_naira(r['amount'])}** · {gw._esc(r['what'])}  \n"
                        f"<small>Added by {gw._esc(gw._text(r.get('created_by'), 'the gym'))}, {_when(r['created_at'])}. "
                        "It only goes on your balance if you approve it.</small>", unsafe_allow_html=True)
            c1, c2 = st.columns(2)
            ok = c1.button("Approve", key=f"mchg_ok_{r['id']}", type="primary", use_container_width=True)
            no = c2.button("This isn't mine", key=f"mchg_no_{r['id']}", use_container_width=True)
            if ok or no:
                decide(r["id"], ok, "member app")
                try:
                    import gympulse_qcache as qc
                    qc.clear("balance_charges")
                    qc.clear("members")
                except Exception:
                    pass
                st.rerun()
