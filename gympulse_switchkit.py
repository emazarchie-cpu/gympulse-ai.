"""GymPulse AI · Leaving GymMaster (or any software): the switching kit.

On top of the importer (gympulse_gymmaster) and side-by-side mode (gympulse_sidebyside):
  1. The numbers check. After every import, the file is compared with what GymPulse AI now holds: members,
     active plans and money owed must match. Any member who differs is listed with what differs.
  2. Two weeks side by side. Each check is saved (settings.side_by_side.checks, one per day), and the
     side-by-side panel shows 14 dots, lime on days the numbers matched. Switch fully once they match.
  3. Tell members. A ready-made message about the member app and the QR code at the door, for WhatsApp and
     email, plus the front-desk poster.
"""
import re
from datetime import timedelta

import pandas as pd
import streamlit as st

import gympulse_workspaces as gw

SIDE_DAYS = 14


def _digits(p):
    d = re.sub(r"\D", "", gw._text(p))
    return d[-10:] if len(d) >= 7 else ""


def _end(v):
    t = pd.to_datetime(v, errors="coerce")
    return None if pd.isna(t) else t.date()


# ------------------------------------------------------------------ 1 · the numbers check
def compare(rows, members, today=None):
    """Compare import rows (gympulse_gymmaster.build_rows) with GymPulse members.
    Returns {'file': {...}, 'gp': {...}, 'missing': [names], 'diffs': [(name, what)], 'has_owed': bool}."""
    today = today or gw.today_local()
    by_email, by_phone, by_name = {}, {}, {}
    for _, m in members.iterrows():
        rec = {"end": _end(m.get("membership_end")),
               "owed": float(pd.to_numeric(m.get("balance_owed"), errors="coerce") or 0)
               if not pd.isna(pd.to_numeric(m.get("balance_owed"), errors="coerce")) else 0.0}
        if gw._text(m.get("email")):
            by_email[gw._text(m.get("email")).lower()] = rec
        if _digits(m.get("phone")):
            by_phone[_digits(m.get("phone"))] = rec
        by_name[gw._text(m.get("full_name")).strip().lower()] = rec
    has_owed = any(r.get("balance") is not None for r in rows)
    f = {"members": 0, "active": 0, "owed": 0.0}
    g = {"members": 0, "active": 0, "owed": 0.0}
    missing, diffs = [], []
    for r in rows:
        f["members"] += 1
        f["active"] += bool(r.get("end") and r["end"] >= today)
        f["owed"] += float(r.get("balance") or 0)
        m = ((by_email.get(r["email"]) if r.get("email") else None)
             or (by_phone.get(_digits(r.get("phone"))) if _digits(r.get("phone")) else None)
             or by_name.get(r["name"].strip().lower()))
        if m is None:
            missing.append(r["name"])
            continue
        g["members"] += 1
        g["active"] += bool(m["end"] and m["end"] >= today)
        g["owed"] += m["owed"]
        what = []
        if r.get("end") and m["end"] != r["end"]:
            what.append(f"plan ends {r['end']:%-d %b %Y} in the file, "
                        + (f"{m['end']:%-d %b %Y}" if m["end"] else "no end date") + " here")
        if has_owed and r.get("balance") is not None and abs(m["owed"] - float(r["balance"])) >= 1:
            what.append(f"owes ₦{float(r['balance']):,.0f} in the file, ₦{m['owed']:,.0f} here")
        if what:
            diffs.append((r["name"], "; ".join(what)))
    return {"file": f, "gp": g, "missing": missing, "diffs": diffs, "has_owed": has_owed}


def is_match(res):
    f, g = res["file"], res["gp"]
    return (f["members"] == g["members"] and f["active"] == g["active"]
            and (not res["has_owed"] or abs(f["owed"] - g["owed"]) < 1) and not res["diffs"])


def record(supabase, ok):
    """Save today's result in settings.side_by_side.checks (one per day, the last 30 kept)."""
    profile = st.session_state.get("user_profile") or {}
    owner_id = (st.session_state.get("auth_user") or {}).get("id") or profile.get("id")
    s = dict(profile.get("settings") or {})
    sbs = dict(s.get("side_by_side") or {})
    day = gw.today_local().isoformat()
    checks = [c for c in (sbs.get("checks") or []) if c.get("day") != day][-29:]
    checks.append({"day": day, "ok": bool(ok)})
    sbs["checks"] = checks
    s["side_by_side"] = sbs
    try:
        supabase.table("profiles").update({"settings": s}).eq("id", owner_id).execute()
        profile["settings"] = s
        st.session_state["user_profile"] = profile
    except Exception:
        pass


def run_check(supabase, gym_id, rows, source):
    """After an import: compare, save the result, and keep it to show after the page reloads."""
    try:
        members = pd.DataFrame(gw.fetch_all(supabase.table("members")
                                            .select("id, full_name, email, phone, membership_end, balance_owed")
                                            .eq("gym_id", gym_id).order("id")))
    except Exception:
        return
    if members.empty:
        return
    res = compare(rows, members)
    res["source"] = source
    st.session_state["sk_check"] = res
    record(supabase, is_match(res))


def _line(label, fv, gv, money=False):
    fmt = (lambda v: f"₦{v:,.0f}") if money else (lambda v: f"{v:,}")
    same = abs(fv - gv) < 1 if money else fv == gv
    diff = "" if same else (f"₦{abs(fv - gv):,.0f} apart" if money else f"{abs(fv - gv):,} apart")
    return (f'<div class="sk-l"><span>{label}</span><b>{fmt(fv)}</b><b>{fmt(gv)}</b>'
            f'<em class="{"ok" if same else "no"}">{"Matches" if same else diff}</em></div>')


CSS = """
<style>
.sk-box { border: 1px solid rgba(255,255,255,0.08); border-radius: 14px; padding: 16px 18px 10px; margin: 8px 0 14px; }
.sk-box h4 { margin: 0 0 2px !important; font-size: 17px !important; font-weight: 600 !important; letter-spacing: -.2px; }
.sk-box p { color: #93A1B8; font-size: 13.5px; margin: 0 0 10px; }
.sk-l { display: grid; grid-template-columns: 1.3fr 1fr 1fr 1fr; gap: 8px; padding: 9px 0;
  border-top: 1px solid rgba(255,255,255,0.06); align-items: baseline; font-size: 14.5px; }
.sk-l.h { color: #6B7A93; font-size: 12.5px; border-top: 0; padding-bottom: 2px; }
.sk-l span { color: #C9D3E3; } .sk-l b { font-weight: 600; color: #F4F7FB; font-variant-numeric: tabular-nums; }
.sk-l em { font-style: normal; font-size: 13px; } .sk-l em.ok { color: #B7F34A; } .sk-l em.no { color: #FFC44D; }
.sk-days { display: grid; grid-template-columns: repeat(14, minmax(0, 1fr)); gap: 5px; max-width: 360px; margin: 6px 0 4px; }
.sk-days i { display: block; aspect-ratio: 1; border-radius: 50%; border: 1.5px solid rgba(255,255,255,0.14); }
.sk-days i.ok { background: #B7F34A; border-color: #B7F34A; } .sk-days i.no { background: #FFC44D; border-color: #FFC44D; }
.sk-days i.today { outline: 1.5px solid rgba(255,255,255,0.5); outline-offset: 2px; }
@media (max-width: 640px) { .sk-l { grid-template-columns: 1.2fr 1fr 1fr; } .sk-l em { grid-column: 1 / -1; } }
</style>
"""


def render_check():
    res = st.session_state.get("sk_check")
    if not res:
        return
    st.markdown(CSS, unsafe_allow_html=True)
    src = res.get("source") or "your file"
    f, g = res["file"], res["gp"]
    ok = is_match(res)
    head = ("Everything matches" if ok else "Some numbers don't match yet")
    sub = (f"The members, active plans{' and money owed' if res['has_owed'] else ''} in your {src} file are "
           "exactly what GymPulse AI now holds." if ok else
           "Check the members below in both systems, fix whichever is wrong, then import again.")
    html = (f'<div class="sk-box"><h4>{head}</h4><p>{sub}</p>'
            f'<div class="sk-l h"><span></span><span>{gw._esc(src)}</span><span>GymPulse AI</span><span></span></div>'
            + _line("Members", f["members"], g["members"]) + _line("Active plans", f["active"], g["active"])
            + (_line("Money owed", f["owed"], g["owed"], money=True) if res["has_owed"] else "")
            + "</div>")
    st.markdown(html, unsafe_allow_html=True)
    if not res["has_owed"]:
        st.caption("Your file had no balance column, so money owed wasn't checked. Add the member balance column "
                   "to the export to check it too.")
    if res["missing"] or res["diffs"]:
        with st.expander(f"{len(res['missing']) + len(res['diffs'])} member(s) to look at"):
            lines = [f"- **{gw._esc(n)}**: in the file but not found here" for n in res["missing"][:50]]
            lines += [f"- **{gw._esc(n)}**: {gw._esc(w)}" for n, w in res["diffs"][:50]]
            st.markdown("\n".join(lines))
    if st.button("Hide this check", key="sk_hide", type="tertiary"):
        st.session_state.pop("sk_check", None)
        st.rerun()


# ------------------------------------------------------------------ 2 · two weeks side by side
def days_html(checks, since=None):
    today = gw.today_local()
    by = {c.get("day"): c.get("ok") for c in (checks or [])}
    dots = []
    for k in range(SIDE_DAYS):
        d = today - timedelta(days=SIDE_DAYS - 1 - k)
        v = by.get(d.isoformat())
        cls = " ".join(x for x in ("ok" if v is True else "no" if v is False else "",
                                   "today" if d == today else "") if x)
        dots.append(f'<i class="{cls}" title="{d:%a %-d %b}"></i>')
    return f'<div class="sk-days" role="img" aria-label="Checks in the last {SIDE_DAYS} days">{"".join(dots)}</div>'


def progress(c):
    """(days running, matched checks in the last 14 days, ready to switch)."""
    since = pd.to_datetime(c.get("since"), errors="coerce")
    running = 0 if pd.isna(since) else (gw.today_local() - since.date()).days + 1
    cut = (gw.today_local() - timedelta(days=SIDE_DAYS - 1)).isoformat()
    recent = [x for x in (c.get("checks") or []) if x.get("day", "") >= cut]
    matched = sum(1 for x in recent if x.get("ok"))
    last_ok = bool(recent) and bool(recent[-1].get("ok"))
    return running, matched, running >= SIDE_DAYS and matched >= 2 and last_ok


def render_side_days(raw):
    st.markdown(CSS, unsafe_allow_html=True)
    running, matched, ready = progress(raw)
    st.markdown(f"**Two weeks side by side**, day {min(running, 99)} of {SIDE_DAYS}")
    st.markdown(days_html(raw.get("checks")), unsafe_allow_html=True)
    st.caption("Each dot is a day. Lime: you imported and every number matched. Amber: something didn't match. "
               + ("Ready to switch: the numbers match." if ready else
                  f"Import a fresh export a few times over {SIDE_DAYS} days; switch once the last check matches."))
    return ready


# ------------------------------------------------------------------ 3 · tell members
def announce_text(gym, source, link):
    return (f"Hi, it's {gym}. We've moved to a new member app.\n\n"
            f"From now on, check in with the QR code in the app instead of {source}. You can also see your visits, "
            f"book classes and renew your plan there.\n\n"
            f"Open it here and sign in with your email: {link}\n\n"
            "Add it to your home screen so it's always one tap away. Any questions, just reply to this message.")


def render_announce(gym, source):
    import gympulse_grow as gg
    import gympulse_portal as gp
    link = gp.login_url()
    st.markdown("⬜ **5. Tell your members:** a ready-made message. Edit it, then paste it into your WhatsApp "
                "broadcast list, or email it to everyone from Follow-ups → Email campaigns.")
    txt = st.text_area("Message to members", announce_text(gym, source, link), height=190, key="sk_announce",
                       label_visibility="collapsed")
    c1, c2 = st.columns(2)
    c1.link_button("Open in WhatsApp", gg.wa_url("", txt), icon=":material/chat:", use_container_width=True)
    c2.download_button("Save as text", txt, "message-to-members.txt", use_container_width=True,
                       icon=":material/download:", key="sk_dl")
    st.caption("Print the front-desk QR poster from Member Management → Member app, so members can sign in at "
               "the door.")
