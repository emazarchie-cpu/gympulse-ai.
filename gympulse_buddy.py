"""GymPulse AI · Gym buddies (Grow -> Engagement -> Gym buddies, and the member app).

Members who train with someone keep coming. This finds pairs who already train at the same times (both
checked in within 45 minutes of each other on 4 or more days in the last 6 weeks), and the gym pairs them
once both members agree. Then:
  * each sees the other's first name, both their visit strips and a WhatsApp link in their member app;
  * when one stops coming (much longer than their usual gap) and the other still comes, the one still coming
    is asked in their app to send a nudge, and staff see the pair under "Needs a nudge";
  * either member can stop it in their app, and staff can end it.
Only members who have agreed are paired, because each sees the other's name and WhatsApp number.
Table: gym_buddies (sql/phase63_buddies.sql).
"""
from datetime import timedelta
from urllib.parse import quote

import pandas as pd
import streamlit as st

import gympulse_workspaces as gw

WINDOW_MIN = 45
MIN_SHARED = 4
WEEKS = 6

CSS = """
<style>
.bd-pair { border-top: 1px solid rgba(255,255,255,0.08); padding: 14px 0 6px; }
.bd-pair .who { display: flex; justify-content: space-between; gap: 12px; align-items: baseline; flex-wrap: wrap; }
.bd-pair .who b { font-size: 16px; color: #F4F7FB; font-weight: 600; }
.bd-pair .who span { color: #93A1B8; font-size: 13px; }
.bd-row { display: grid; grid-template-columns: 76px 1fr; gap: 10px; align-items: center; margin: 8px 0; }
.bd-row small { color: #93A1B8; font-size: 12.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.bd-row .vstrip { margin: 0; }
.bd-row .vstrip i.both { background: #B7F34A; border-color: #B7F34A; box-shadow: 0 0 0 2px rgba(183,243,74,.28); }
.bd-note { color: #C9D3E3; font-size: 14px; margin: 6px 0 10px; }
.bd-note b { color: #FFC44D; font-weight: 600; }
</style>
"""


# ------------------------------------------------------------------ the maths
def _recent(ck, days):
    if ck is None or ck.empty:
        return pd.DataFrame(columns=["member_id", "at", "day"])
    cut = pd.Timestamp(gw.today_local() - timedelta(days=days - 1))
    return ck[ck["day"] >= cut]


def together_days(ck, a, b, days=30):
    """Days both checked in within 45 minutes of each other."""
    d = _recent(ck, days)
    d = d[d["member_id"].isin([a, b])]
    out = set()
    for day, g in d.groupby(d["day"].dt.date):
        ta = pd.to_datetime(g.loc[g["member_id"] == a, "at"])
        tb = pd.to_datetime(g.loc[g["member_id"] == b, "at"])
        if len(ta) and len(tb) and any(abs((x - y).total_seconds()) <= WINDOW_MIN * 60 for x in ta for y in tb):
            out.add(day)
    return out


def suggestions(ck, active_ids, taken=(), limit=8):
    """Pairs who already train together: [{a, b, shared, hour}], strongest first, each member once."""
    d = _recent(ck, WEEKS * 7)
    if d.empty:
        return []
    d = d[d["member_id"].isin(set(active_ids)) & ~d["member_id"].isin(set(taken))].copy()
    d["at"] = pd.to_datetime(d["at"])
    d = d.sort_values("at").drop_duplicates(["member_id", "day"])
    seen, hours = {}, {}
    for _day, g in d.groupby(d["day"].dt.date):
        rows = list(zip(g["member_id"], g["at"]))
        for i, (ma, ta) in enumerate(rows):
            for mb, tb in rows[i + 1:]:
                if (tb - ta).total_seconds() > WINDOW_MIN * 60:
                    break
                if ma == mb:
                    continue
                k = tuple(sorted((ma, mb)))
                seen[k] = seen.get(k, 0) + 1
                hours.setdefault(k, []).append(ta.hour + ta.minute / 60)
    ranked = sorted(((n, k) for k, n in seen.items() if n >= MIN_SHARED), reverse=True)
    out, used = [], set()
    for n, (a, b) in ranked:
        if a in used or b in used:
            continue
        used |= {a, b}
        out.append({"a": a, "b": b, "shared": n, "hour": float(pd.Series(hours[(a, b)]).median())})
        if len(out) >= limit:
            break
    return out


def state(ck, mid):
    """(away, days_since, usual) for one member. 'away' means much longer than their usual gap."""
    d = _recent(ck, 56)
    g = d[d["member_id"] == mid].drop_duplicates("day")
    if g.empty:
        return True, None, ""
    today = pd.Timestamp(gw.today_local())
    since = int((today - g["day"].max()).days)
    usual = gw.usual_pattern(g, 8) if len(g) >= 3 else ""
    gaps = g["day"].sort_values().diff().dropna().dt.days
    typical = float(gaps.median()) if len(gaps) else 7.0
    return since >= max(5, round(2 * typical)), since, usual


def time_phrase(hour):
    h = int(hour)
    m = int(round((hour - h) * 60 / 15) * 15) % 60
    ap = "am" if h < 12 else "pm"
    hh = h % 12 or 12
    return f"{hh}{':%02d' % m if m else ''}{ap}"


def strip(member_id, seen, both=frozenset(), days=30):
    today = gw.today_local()
    dots = []
    for k in range(days):
        d = today - timedelta(days=days - 1 - k)
        cls = "v both" if d in both else "v" if d in seen else ""
        dots.append(f'<i class="{cls}"></i>')
    n = len(seen)
    label = f"{n} visit{'s' if n != 1 else ''} in the last {days} days"
    return f'<div class="vstrip" role="img" aria-label="{label}" title="{label}">{"".join(dots)}</div>'


def days_seen(ck, mid, days=30):
    d = _recent(ck, days)
    return set(d.loc[d["member_id"] == mid, "day"].dt.date)


def first(name):
    return gw._text(name, "Member").split(" ")[0]


# ------------------------------------------------------------------ data
def load_pairs(client, gym_id):
    try:
        return (client.table("gym_buddies").select("*").eq("gym_id", gym_id).eq("status", "active")
                .order("created_at", desc=True).execute().data or [])
    except Exception:
        return None


def pair_of(client, gym_id, member_id):
    rows = load_pairs(client, gym_id) or []
    for r in rows:
        if member_id in (r["member_a"], r["member_b"]):
            return r
    return None


def end_pair(client, pid, by):
    client.table("gym_buddies").update({"status": "ended", "ended_at": pd.Timestamp.utcnow().isoformat(),
                                        "ended_by": by[:40]}).eq("id", pid).execute()


def create_pair(client, gym_id, a, b, by):
    client.table("gym_buddies").insert({"gym_id": gym_id, "member_a": a, "member_b": b,
                                        "created_by": (by or "")[:40] or None}).execute()


# ------------------------------------------------------------------ staff: Grow -> Gym buddies
def _pair_html(ck, a, b, names):
    sa, sb_ = days_seen(ck, a), days_seen(ck, b)
    both = together_days(ck, a, b)
    return ('<div class="bd-row"><small>' + gw._esc(first(names.get(a))) + '</small>' + strip(a, sa, both)
            + '</div><div class="bd-row"><small>' + gw._esc(first(names.get(b))) + '</small>'
            + strip(b, sb_, both) + '</div>'), len(both)


def render_buddies(supabase, gym_id):
    import gympulse_door as gdoor
    import gympulse_grow as gg
    gw.intro("Gym buddies", ":material/group:", "Members who train with someone keep coming. Pair people who "
             "already train at the same times; when one stops coming, the other is asked to bring them back.")
    st.markdown(CSS, unsafe_allow_html=True)
    pairs = load_pairs(supabase, gym_id)
    if pairs is None:
        st.info("Gym buddies needs a one-time database update: sql/phase63_buddies.sql.")
        return
    df = gg._members(supabase, gym_id)
    if df.empty:
        st.caption("Add members first.")
        return
    names = dict(zip(df["id"], df["full_name"]))
    by_id = {r["id"]: r for _, r in df.iterrows()}
    ck = gw.checkins_window(supabase, gym_id, 90)
    if ck is None:
        ck = pd.DataFrame(columns=["member_id", "at", "day"])
    pairs = [p for p in pairs if p["member_a"] in names and p["member_b"] in names]
    who = gdoor._who()

    # 1 · needs a nudge
    nudge = []
    for p in pairs:
        a_away, a_since, a_usual = state(ck, p["member_a"])
        b_away, b_since, b_usual = state(ck, p["member_b"])
        recent = pd.to_datetime(p.get("nudged_at"), errors="coerce", utc=True)
        if not pd.isna(recent) and recent > pd.Timestamp.utcnow() - pd.Timedelta(days=7):
            continue
        if a_away and not b_away and a_since is not None:
            nudge.append((p, p["member_a"], a_since, a_usual, p["member_b"], b_usual))
        elif b_away and not a_away and b_since is not None:
            nudge.append((p, p["member_b"], b_since, b_usual, p["member_a"], a_usual))
    if nudge:
        st.markdown('<div class="section-label">Needs a nudge</div>', unsafe_allow_html=True)
    for p, away, since, usual, stays, stays_usual in nudge:
        fa, fs = first(names[away]), first(names[stays])
        html, _n = _pair_html(ck, p["member_a"], p["member_b"], names)
        gw._md(f'<div class="bd-pair"><div class="who"><b>{gw._esc(fa)} and {gw._esc(fs)}</b></div>'
               f'<div class="bd-note"><b>{gw._esc(fa)} hasn\'t been in for {since} days</b>'
               + (f" ({gw._esc(usual)})" if usual else "") + f'. {gw._esc(fs)} is still coming.</div>'
               + html + '</div>')
        text = (f"Hi {fa}, we've missed you this week. {fs} is still training"
                + (f" {stays_usual.split('usually ')[-1]}" if "usually" in stays_usual else "")
                + f". Fancy joining {fs} for the next one?")
        key = f"bd_txt_{p['id']}"
        gg._message_box(text, key, height=90)

        def _done(pid=p["id"]):
            supabase.table("gym_buddies").update({"nudged_at": pd.Timestamp.utcnow().isoformat()}).eq("id", pid).execute()
        gg.send_row(key, by_id[away], f"bd_send_{p['id']}", f"{fs} is still training, {fa}", done_label="Done",
                    on_done=_done, supabase=supabase, gym_id=gym_id)
        st.caption(f"{fs} also sees a nudge button in their member app.")

    # 2 · buddies
    st.markdown('<div class="section-label">Buddies</div>', unsafe_allow_html=True)
    if not pairs:
        st.caption("No buddies yet. Pick a pair below.")
    for p in pairs:
        html, n = _pair_html(ck, p["member_a"], p["member_b"], names)
        c1, c2 = st.columns([5, 1], vertical_alignment="top")
        c1.markdown(f'<div class="bd-pair"><div class="who"><b>{gw._esc(names[p["member_a"]])} and '
                    f'{gw._esc(names[p["member_b"]])}</b><span>Trained together {n} '
                    f'time{"s" if n != 1 else ""} in 30 days</span></div>{html}</div>', unsafe_allow_html=True)
        if c2.button("End", key=f"bd_end_{p['id']}", type="tertiary"):
            end_pair(supabase, p["id"], who or "staff")
            st.rerun()
    if pairs:
        st.caption("Dots: the last 30 days, oldest on the left. Ringed dots are days they trained together.")

    # 3 · suggestions
    taken = {p["member_a"] for p in pairs} | {p["member_b"] for p in pairs}
    active = [r["id"] for _, r in df.iterrows() if r.get("end") is None or r["end"] >= gw.today_local()]
    sug = suggestions(ck, active, taken)
    st.markdown('<div class="section-label">Already train together</div>', unsafe_allow_html=True)
    if not sug:
        st.caption(f"No pairs yet: they show here once two members check in within {WINDOW_MIN} minutes of each "
                   f"other on {MIN_SHARED} or more days in {WEEKS} weeks.")
    for s in sug:
        a, b = s["a"], s["b"]
        c1, c2 = st.columns([5, 1.3], vertical_alignment="center")
        c1.markdown(f"**{gw._esc(names[a])} and {gw._esc(names[b])}**  \n"
                    f"<span style='color:#93A1B8;font-size:13.5px'>Same time on {s['shared']} days in {WEEKS} weeks, "
                    f"usually around {time_phrase(s['hour'])}</span>", unsafe_allow_html=True)
        with c2.popover("Pair them", use_container_width=True):
            st.markdown(f"Ask {first(names[a])} and {first(names[b])} first. Each will see the other's first name, "
                        "visits and WhatsApp number in their member app.")
            ok = st.checkbox("Both agreed", key=f"bd_ok_{a}_{b}")
            if st.button("Pair them", key=f"bd_go_{a}_{b}", type="primary", disabled=not ok):
                create_pair(supabase, gym_id, a, b, who)
                st.rerun()

    with st.expander("Pair two members yourself"):
        opts = sorted((i for i in names if i not in taken), key=lambda i: names[i])
        c1, c2 = st.columns(2)
        a = c1.selectbox("Member", opts, format_func=lambda i: names[i], index=None, key="bd_m_a")
        b = c2.selectbox("Buddy", [o for o in opts if o != a], format_func=lambda i: names[i], index=None, key="bd_m_b")
        ok = st.checkbox("Both agreed to be buddies and to share their first name, visits and WhatsApp number",
                         key="bd_m_ok")
        if st.button("Pair them", key="bd_m_go", type="primary", disabled=not (a and b and ok)):
            create_pair(supabase, gym_id, a, b, who)
            st.rerun()


# ------------------------------------------------------------------ the member app
def render_member(sc, m):
    """The buddy card on the member app's home page. Nothing shows without a buddy."""
    p = pair_of(sc, m["gym_id"], m["id"])
    if not p:
        return
    other = p["member_b"] if p["member_a"] == m["id"] else p["member_a"]
    try:
        o = (sc.table("members").select("full_name, phone, archived").eq("id", other).limit(1).execute().data
             or [None])[0]
        since = (pd.Timestamp(gw.today_local() - timedelta(days=60))).isoformat()
        rows = (sc.table("checkins").select("member_id, checked_in_at").eq("gym_id", m["gym_id"])
                .in_("member_id", [m["id"], other]).gte("checked_in_at", since).limit(2000).execute().data or [])
    except Exception:
        return
    if not o or o.get("archived"):
        return
    at = pd.to_datetime(pd.Series([r["checked_in_at"] for r in rows], dtype=object), errors="coerce", utc=True,
                        format="ISO8601").dt.tz_convert(gw.APP_TZ).dt.tz_localize(None)
    ck = pd.DataFrame({"member_id": [r["member_id"] for r in rows], "at": at}).dropna()
    ck["day"] = ck["at"].dt.normalize()
    fo, fm = first(o.get("full_name")), first(m.get("full_name"))
    both = together_days(ck, m["id"], other)
    away, since_days, _u = state(ck, other)
    st.markdown(CSS, unsafe_allow_html=True)
    note = (f'<div class="bd-note"><b>{gw._esc(fo)} hasn\'t been in for {since_days} days.</b> A message from you '
            f'is the best way back.</div>' if away and since_days is not None else
            f'<div class="bd-note">Trained together {len(both)} time{"s" if len(both) != 1 else ""} in 30 days.</div>')
    gw._md(f'<div class="mp2-cap">Your gym buddy · {gw._esc(fo)}</div>{note}'
           f'<div class="bd-row"><small>You</small>{strip(m["id"], days_seen(ck, m["id"]), both)}</div>'
           f'<div class="bd-row"><small>{gw._esc(fo)}</small>{strip(other, days_seen(ck, other), both)}</div>')
    digits = gw.whatsapp_digits(o.get("phone"))
    if digits:
        text = (f"Hi {fo}, it's {fm} from the gym. Haven't seen you in a while. Coming with me next time?"
                if away else f"Hi {fo}, it's {fm}. Training next time?")
        st.link_button(f"Send {fo} a nudge" if away else f"Message {fo}", f"https://wa.me/{digits}?text={quote(text)}",
                       type="primary" if away else "secondary", use_container_width=True, icon=":material/chat:")
    if st.button("Stop being buddies", key="bd_stop", type="tertiary"):
        end_pair(sc, p["id"], "member")
        st.rerun()
