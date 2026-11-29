"""GymPulse AI · Trainer results and pay (Grow → Team & reports → Trainer results; sql/phase73_trainer_pay.sql).

For each trainer, for a month: their PT clients (members.pt_trainer_id), sessions done and missed
(pt_sessions), how many clients are still members at the end of the month (clients kept), the PT money their
clients paid (payments noted "PT part", or any payment of a PT client noted "PT"), and what they're owed:
sessions done × pay per session + PT money × pay percent. Sorted by clients kept, so the owner sees which
trainers keep members.
"""
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import gympulse_workspaces as gw


def _month_bounds(d):
    start = d.replace(day=1)
    nxt = (start + timedelta(days=32)).replace(day=1)
    return start, nxt - timedelta(days=1)


def results(supabase, gym_id, month_start):
    start, end = _month_bounds(month_start)
    tr = supabase.table("trainers").select("id, full_name, pay_per_session, pay_percent").eq("gym_id", gym_id) \
        .order("full_name").execute().data or []
    ms = gw.fetch_all(supabase.table("members").select("id, pt_trainer_id, membership_end, archived")
                      .eq("gym_id", gym_id).order("id"))
    ses = gw.fetch_all(supabase.table("pt_sessions").select("trainer_id, member_id, status, starts_at")
                       .eq("gym_id", gym_id).gte("starts_at", start.isoformat())
                       .lt("starts_at", (end + timedelta(days=1)).isoformat()).order("id"))
    pays = gw.fetch_all(supabase.table("payments").select("member_id, amount, note, paid_on").eq("gym_id", gym_id)
                        .gte("paid_on", start.isoformat()).lte("paid_on", end.isoformat()).order("id"))
    out = []
    for t in tr:
        clients = [m for m in ms if m.get("pt_trainer_id") == t["id"]]
        ids = {m["id"] for m in clients}
        mine = [s for s in ses if s.get("trainer_id") == t["id"]]
        done = sum(1 for s in mine if s.get("status") == "done")
        missed = sum(1 for s in mine if s.get("status") == "missed")
        kept = sum(1 for m in clients if not m.get("archived") and m.get("membership_end")
                   and str(m["membership_end"])[:10] >= end.isoformat())
        money = sum(float(p["amount"] or 0) for p in pays
                    if p.get("member_id") in ids and "pt" in str(p.get("note") or "").lower())
        pay = done * float(t.get("pay_per_session") or 0) + money * float(t.get("pay_percent") or 0) / 100
        out.append({"id": t["id"], "name": t["full_name"], "clients": len(clients), "kept": kept,
                    "kept_pct": round(100 * kept / len(clients)) if clients else None, "done": done,
                    "missed": missed, "money": money, "pay": round(pay, 2),
                    "per_session": t.get("pay_per_session"), "percent": t.get("pay_percent")})
    return sorted(out, key=lambda r: (-(r["kept_pct"] if r["kept_pct"] is not None else -1), -r["done"]))


def render(supabase, gym_id):
    gw.intro("Trainer results", ":material/sports:", "Which trainers keep their clients, what they did this month, "
             "and what they're owed, worked out for you.")
    today = gw.today_local()
    this = today.replace(day=1)
    last = (this - timedelta(days=1)).replace(day=1)
    pick = st.segmented_control("Month", [this, last], default=this, key="tp_month",
                                format_func=lambda d: f"{d:%B %Y}") or this
    try:
        rows = results(supabase, gym_id, pick)
    except Exception:
        st.info("Trainer pay needs a one-time database update: sql/phase73_trainer_pay.sql.")
        return
    if not rows:
        st.caption("Add your trainers in Settings → Trainers, and give members their trainer on their profile.")
        return
    total = sum(r["pay"] for r in rows)
    gw.kpi_row([("Trainer pay", f"₦{total:,.0f}", "lime", f"{pick:%B}"),
                ("Sessions done", str(sum(r["done"] for r in rows)), "cyan", "Marked done by trainers"),
                ("PT money", f"₦{sum(r['money'] for r in rows):,.0f}", "amber", "From their clients")])
    table = [{"Trainer": r["name"], "Clients": r["clients"],
              "Clients kept": "–" if r["kept_pct"] is None else f"{r['kept']} ({r['kept_pct']}%)",
              "Sessions done": r["done"], "Missed": r["missed"], "PT money": f"₦{r['money']:,.0f}",
              "Owed": f"₦{r['pay']:,.0f}"} for r in rows]
    gw.table(table, caption="Clients kept: their PT clients still on a current plan at the end of the month. "
                            "Owed: sessions done × pay per session, plus their percent of PT money.")
    with st.expander("How each trainer is paid", icon=":material/payments:"):
        for r in rows:
            c1, c2, c3 = st.columns([2, 1.3, 1.3], vertical_alignment="bottom")
            c1.markdown(f"**{gw._esc(r['name'])}**")
            per = c2.number_input("₦ per session", 0.0, 1_000_000.0, float(r["per_session"] or 0), 500.0,
                                  format="%.0f", key=f"tp_ps_{r['id']}")
            pct = c3.number_input("% of PT money", 0.0, 100.0, float(r["percent"] or 0), 5.0, key=f"tp_pc_{r['id']}")
            if per != float(r["per_session"] or 0) or pct != float(r["percent"] or 0):
                supabase.table("trainers").update({"pay_per_session": per or None, "pay_percent": pct or None}) \
                    .eq("id", r["id"]).execute()
                st.rerun()
    csv = pd.DataFrame(table).to_csv(index=False).encode()
    st.download_button("Download for payroll (CSV)", csv, f"trainer-pay-{pick:%Y-%m}.csv", "text/csv",
                       icon=":material/download:")
