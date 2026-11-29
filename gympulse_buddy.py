"""GymPulse AI · Gym buddy groups (Grow -> Engagement -> Gym buddies, and the member app).

Members who train with people keep coming. This finds members who already train at the same times (checked in
within 45 minutes of each other on 4 or more days in the last 6 weeks) and the gym puts them in a buddy group of
2 to 10, once they agree. Then:
  * each sees the group's first names, everyone's visit strips and WhatsApp links in their member app;
  * when someone stops coming (much longer than their usual gap) while others still come, the others are asked
    in their app to send a nudge, and staff see the group under "Needs a nudge";
  * anyone can leave in their app; staff can add or remove people, or end the group.
Only members who agree are added, because the group sees their first name, visits and WhatsApp number.
Tables: buddy_groups, buddy_group_members (sql/phase65_buddy_groups.sql).
"""
from datetime import timedelta
from urllib.parse import quote

import pandas as pd
import streamlit as st

import gympulse_workspaces as gw

WINDOW_MIN = 45
MIN_SHARED = 4
WEEKS = 6
MAX_GROUP = 10

CSS = """
<style>
.bd-pair { border-top: 1px solid rgba(255,255,255,0.08); padding: 14px 0 6px; }
.bd-pair .who { display: flex; justify-content: space-between; gap: 12px; align-items: baseline; flex-wrap: wrap; }
.bd-pair .who b { font-size: 16px; color: #F4F7FB; font-weight: 600; }
.bd-pair .who span { color: #93A1B8; font-size: 13px; }
.bd-row { display: grid; grid-template-columns: 76px 1fr; gap: 10px; align-items: center; margin: 7px 0; }
.bd-row small { color: #93A1B8; font-size: 12.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.bd-row small.away { color: #FFC44D; }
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


def together_days(ck, ids, days=30):
    """Days at least two of these members checked in within 45 minutes of each other."""
    d = _recent(ck, days)
    d = d[d["member_id"].isin(list(ids))].copy()
    d["at"] = pd.to_datetime(d["at"])
    out = set()
    for day, g in d.groupby(d["day"].dt.date):
        rows = sorted(zip(g["at"], g["member_id"]))
        for (ta, ma), (tb, mb) in zip(rows, rows[1:]):
            if ma != mb and (tb - ta).total_seconds() <= WINDOW_MIN * 60:
                out.add(day)
                break
    return out


def _pair_counts(ck, active_ids, taken):
    d = _recent(ck, WEEKS * 7)
    if d.empty:
        return {}, {}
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
    return seen, hours


def group_suggestions(ck, active_ids, taken=(), limit=6):
    """Groups of 2 to 10 who already train together: [{ids, shared, hour}], strongest first.
    People linked by 4+ shared sessions are grouped; a big cluster keeps its 10 most connected."""
    seen, hours = _pair_counts(ck, active_ids, taken)
    strong = {k: n for k, n in seen.items() if n >= MIN_SHARED}
    if not strong:
        return []
    links = {}
    for (a, b), n in strong.items():
        links.setdefault(a, {})[b] = n
        links.setdefault(b, {})[a] = n
    out, used = [], set()
    for start in sorted(links, key=lambda m: -sum(links[m].values())):
        if start in used:
            continue
        comp, todo = set(), [start]
        while todo:                                     # everyone connected to start
            x = todo.pop()
            if x in comp or x in used:
                continue
            comp.add(x)
            todo += [y for y in links.get(x, {}) if y not in comp]
        ids = sorted(comp, key=lambda m: -sum(n for y, n in links[m].items() if y in comp))[:MAX_GROUP]
        if len(ids) < 2:
            continue
        used |= set(ids)
        pair_keys = [k for k in strong if k[0] in ids and k[1] in ids]
        hrs = [h for k in pair_keys for h in hours.get(k, [])]
        out.append({"ids": ids, "shared": max(strong[k] for k in pair_keys),
                    "hour": float(pd.Series(hrs).median()) if hrs else 0.0})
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


def strip(seen, both=frozenset(), days=30):
    today = gw.today_local()
    dots = []
    for k in range(days):
        d = today - timedelta(days=days - 1 - k)
        cls = "v both" if d in both and d in seen else "v" if d in seen else ""
        dots.append(f'<i class="{cls}"></i>')
    n = len(seen)
    label = f"{n} visit{'s' if n != 1 else ''} in the last {days} days"
    return f'<div class="vstrip" role="img" aria-label="{label}" title="{label}">{"".join(dots)}</div>'


def days_seen(ck, mid, days=30):
    d = _recent(ck, days)
    return set(d.loc[d["member_id"] == mid, "day"].dt.date)


def first(name):
    return gw._text(name, "Member").split(" ")[0]


def default_name(hour):
    return f"{time_phrase(hour)} crew" if hour else "Buddy group"


# ------------------------------------------------------------------ data
def load_groups(client, gym_id):
    """[{id, name, nudged_at, created_at, members: [member_id]}] for active groups, or None before the SQL."""
    try:
        gs = (client.table("buddy_groups").select("*").eq("gym_id", gym_id).eq("status", "active")
              .order("created_at", desc=True).execute().data or [])
        if not gs:
            return []
        ms = (client.table("buddy_group_members").select("group_id, member_id").eq("gym_id", gym_id)
              .is_("left_at", "null").execute().data or [])
    except Exception:
        return None
    by = {}
    for r in ms:
        by.setdefault(r["group_id"], []).append(r["member_id"])
    for g in gs:
        g["members"] = by.get(g["id"], [])
    return [g for g in gs if len(g["members"]) >= 1]


def group_of(client, gym_id, member_id):
    for g in load_groups(client, gym_id) or []:
        if member_id in g["members"]:
            return g
    return None


def create_group(client, gym_id, ids, by, name=""):
    g = (client.table("buddy_groups").insert({"gym_id": gym_id, "name": (name or "").strip()[:40] or None,
                                              "created_by": (by or "")[:40] or None}).execute().data or [{}])[0]
    client.table("buddy_group_members").insert([{"group_id": g["id"], "gym_id": gym_id, "member_id": m}
                                                for m in list(ids)[:MAX_GROUP]]).execute()
    return g


def add_member(client, gym_id, group_id, member_id):
    client.table("buddy_group_members").upsert({"group_id": group_id, "gym_id": gym_id, "member_id": member_id,
                                                "left_at": None}).execute()


def leave(client, group_id, member_id):
    now = pd.Timestamp.utcnow().isoformat()
    client.table("buddy_group_members").update({"left_at": now}).eq("group_id", group_id) \
        .eq("member_id", member_id).execute()
    rest = (client.table("buddy_group_members").select("member_id").eq("group_id", group_id)
            .is_("left_at", "null").execute().data or [])
    if len(rest) < 2:                                   # one person isn't a group
        end_group(client, group_id)


def end_group(client, group_id):
    now = pd.Timestamp.utcnow().isoformat()
    client.table("buddy_groups").update({"status": "ended"}).eq("id", group_id).execute()
    client.table("buddy_group_members").update({"left_at": now}).eq("group_id", group_id) \
        .is_("left_at", "null").execute()


# ------------------------------------------------------------------ staff: Grow -> Gym buddies
def _rows_html(ck, ids, names, away_ids=()):
    both = together_days(ck, ids)
    return "".join(f'<div class="bd-row"><small class="{"away" if m in away_ids else ""}">'
                   f'{gw._esc(first(names.get(m)))}</small>{strip(days_seen(ck, m), both)}</div>' for m in ids), len(both)


def render_buddies(supabase, gym_id):
    import gympulse_door as gdoor
    import gympulse_grow as gg
    gw.intro("Gym buddies", ":material/group:", "Members who train with people keep coming. Put people who "
             "already train at the same times in a group of up to 10; when one stops coming, the others are asked "
             "to bring them back.")
    st.markdown(CSS, unsafe_allow_html=True)
    groups = load_groups(supabase, gym_id)
    if groups is None:
        st.info("Buddy groups need a one-time database update: sql/phase65_buddy_groups.sql.")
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
    for g in groups:
        g["members"] = [m for m in g["members"] if m in names]
    who = gdoor._who()

    # 1 · needs a nudge
    nudge = []
    for g in groups:
        recent = pd.to_datetime(g.get("nudged_at"), errors="coerce", utc=True)
        if not pd.isna(recent) and recent > pd.Timestamp.utcnow() - pd.Timedelta(days=7):
            continue
        st_ = {m: state(ck, m) for m in g["members"]}
        away = [m for m, s in st_.items() if s[0] and s[1] is not None]
        coming = [m for m, s in st_.items() if not s[0]]
        if away and coming:
            nudge.append((g, away, coming, st_))
    if nudge:
        st.markdown('<div class="section-label">Needs a nudge</div>', unsafe_allow_html=True)
    for g, away, coming, st_ in nudge:
        gname = gw._text(g.get("name"), "Buddy group")
        html, _n = _rows_html(ck, g["members"], names, away)
        lines = "; ".join(f"{first(names[m])} hasn't been in for {st_[m][1]} days" for m in away)
        gw._md(f'<div class="bd-pair"><div class="who"><b>{gw._esc(gname)}</b></div>'
               f'<div class="bd-note"><b>{gw._esc(lines)}</b>. '
               f'{gw._esc(", ".join(first(names[m]) for m in coming))} still coming.</div>{html}</div>')
        for m in away:
            fa = first(names[m])
            crew = ", ".join(first(names[x]) for x in coming[:3])
            text = f"Hi {fa}, we've missed you this week. {crew} still training. Fancy joining them for the next one?"
            key = f"bd_txt_{g['id']}_{m}"
            gg._message_box(text, key, height=80)

            def _done(gid=g["id"]):
                supabase.table("buddy_groups").update({"nudged_at": pd.Timestamp.utcnow().isoformat()}) \
                    .eq("id", gid).execute()
            gg.send_row(key, by_id[m], f"bd_send_{g['id']}_{m}", f"{crew} still training, {fa}", done_label="Done",
                        on_done=_done, supabase=supabase, gym_id=gym_id)
        st.caption("The others also see a nudge button in their member app.")

    # 2 · groups
    st.markdown('<div class="section-label">Buddy groups</div>', unsafe_allow_html=True)
    if not groups:
        st.caption("No groups yet. Start one below.")
    taken = {m for g in groups for m in g["members"]}
    for g in groups:
        html, n = _rows_html(ck, g["members"], names)
        gname = gw._text(g.get("name"), "Buddy group")
        st.markdown(f'<div class="bd-pair"><div class="who"><b>{gw._esc(gname)} · {len(g["members"])} of '
                    f'{MAX_GROUP}</b><span>Trained together on {n} day{"s" if n != 1 else ""} in 30 days</span></div>'
                    f'{html}</div>', unsafe_allow_html=True)
        with st.popover("Edit group", key=f"bd_edit_{g['id']}"):
            free = sorted((i for i in names if i not in taken), key=lambda i: names[i])
            if len(g["members"]) < MAX_GROUP:
                add = st.selectbox("Add someone who agreed", free, index=None, format_func=lambda i: names[i],
                                   key=f"bd_add_{g['id']}", placeholder="Choose a member")
                if st.button("Add to the group", key=f"bd_addgo_{g['id']}", type="primary", disabled=not add):
                    add_member(supabase, gym_id, g["id"], add)
                    st.rerun()
            else:
                st.caption(f"This group is full ({MAX_GROUP}).")
            out = st.selectbox("Remove someone", g["members"], index=None, format_func=lambda i: names[i],
                               key=f"bd_rm_{g['id']}", placeholder="Choose a member")
            if st.button("Remove", key=f"bd_rmgo_{g['id']}", disabled=not out):
                leave(supabase, g["id"], out)
                st.rerun()
            if st.button("End the group", key=f"bd_end_{g['id']}", type="tertiary"):
                end_group(supabase, g["id"])
                st.rerun()
    if groups:
        st.caption("Dots: the last 30 days, oldest on the left. Ringed dots are days they trained together. "
                   "Amber names haven't been in for a while.")

    # 3 · suggestions
    active = [r["id"] for _, r in df.iterrows() if r.get("end") is None or r["end"] >= gw.today_local()]
    sug = group_suggestions(ck, active, taken)
    st.markdown('<div class="section-label">Already train together</div>', unsafe_allow_html=True)
    if not sug:
        st.caption(f"Nobody yet: people show here once they check in within {WINDOW_MIN} minutes of each other on "
                   f"{MIN_SHARED} or more days in {WEEKS} weeks.")
    for s in sug:
        ids = s["ids"]
        listed = ", ".join(names[i] for i in ids[:4]) + (f" and {len(ids) - 4} more" if len(ids) > 4 else "")
        c1, c2 = st.columns([5, 1.4], vertical_alignment="center")
        c1.markdown(f"**{gw._esc(listed)}**  \n<span style='color:#93A1B8;font-size:13.5px'>{len(ids)} people, "
                    f"usually around {time_phrase(s['hour'])}</span>", unsafe_allow_html=True)
        with c2.popover("Make a group", use_container_width=True, key=f"bd_mk_{ids[0]}"):
            st.markdown("Ask each of them first. Everyone in the group sees the others' first names, visits and "
                        "WhatsApp numbers in their member app.")
            keep = st.multiselect("Who agreed", ids, default=ids, format_func=lambda i: names[i],
                                  key=f"bd_pick_{ids[0]}")
            gname = st.text_input("Group name", value=default_name(s["hour"]), key=f"bd_name_{ids[0]}", max_chars=40)
            if st.button("Make the group", key=f"bd_go_{ids[0]}", type="primary", disabled=len(keep) < 2):
                create_group(supabase, gym_id, keep, who, gname)
                st.rerun()

    with st.expander("Start a group yourself"):
        opts = sorted((i for i in names if i not in taken), key=lambda i: names[i])
        pick = st.multiselect(f"Members (2 to {MAX_GROUP})", opts, format_func=lambda i: names[i],
                              max_selections=MAX_GROUP, key="bd_m_pick")
        gname = st.text_input("Group name", placeholder="e.g. 6am crew", key="bd_m_name", max_chars=40)
        ok = st.checkbox("Everyone agreed to share their first name, visits and WhatsApp number with the group",
                         key="bd_m_ok")
        if st.button("Start the group", key="bd_m_go", type="primary", disabled=not (len(pick) >= 2 and ok)):
            create_group(supabase, gym_id, pick, who, gname)
            st.rerun()


# ------------------------------------------------------------------ the member app
def render_member(sc, m):
    """The buddy group card on the member app's home page. Nothing shows without a group."""
    g = group_of(sc, m["gym_id"], m["id"])
    if not g:
        return
    others = [x for x in g["members"] if x != m["id"]]
    try:
        people = {r["id"]: r for r in (sc.table("members").select("id, full_name, phone, archived")
                                       .in_("id", others).execute().data or []) if not r.get("archived")}
        since = (pd.Timestamp(gw.today_local() - timedelta(days=60))).isoformat()
        rows = (sc.table("checkins").select("member_id, checked_in_at").eq("gym_id", m["gym_id"])
                .in_("member_id", [m["id"]] + list(people)).gte("checked_in_at", since).limit(5000)
                .execute().data or [])
    except Exception:
        return
    if not people:
        return
    at = pd.to_datetime(pd.Series([r["checked_in_at"] for r in rows], dtype=object), errors="coerce", utc=True,
                        format="ISO8601").dt.tz_convert(gw.APP_TZ).dt.tz_localize(None)
    ck = pd.DataFrame({"member_id": [r["member_id"] for r in rows], "at": at}).dropna()
    ck["day"] = ck["at"].dt.normalize()
    ids = [m["id"]] + list(people)
    both = together_days(ck, ids)
    away = {o: state(ck, o) for o in people}
    away = {o: s for o, s in away.items() if s[0] and s[1] is not None}
    st.markdown(CSS, unsafe_allow_html=True)
    gname = gw._text(g.get("name"), "Your gym buddies")
    note = (f'<div class="bd-note"><b>{gw._esc(", ".join(first(people[o]["full_name"]) for o in away))} '
            f'{"hasn" if len(away) == 1 else "haven"}\'t been in for a while.</b> A message from you is the best '
            'way back.</div>' if away else
            f'<div class="bd-note">Trained together on {len(both)} day{"s" if len(both) != 1 else ""} in 30 days.</div>')
    rows_html = (f'<div class="bd-row"><small>You</small>{strip(days_seen(ck, m["id"]), both)}</div>'
                 + "".join(f'<div class="bd-row"><small class="{"away" if o in away else ""}">'
                           f'{gw._esc(first(people[o]["full_name"]))}</small>{strip(days_seen(ck, o), both)}</div>'
                           for o in people))
    gw._md(f'<div class="mp2-cap">{gw._esc(gname)} · {len(ids)} people</div>{note}{rows_html}')
    fm = first(m.get("full_name"))
    for o in away:
        digits = gw.whatsapp_digits(people[o].get("phone"))
        if digits:
            fo = first(people[o]["full_name"])
            text = f"Hi {fo}, it's {fm} from the gym. Haven't seen you in a while. Coming with us next time?"
            st.link_button(f"Send {fo} a nudge", f"https://wa.me/{digits}?text={quote(text)}", type="primary",
                           use_container_width=True, icon=":material/chat:", key=f"bd_nudge_{o}")
    if st.button("Leave the group", key="bd_leave", type="tertiary"):
        leave(sc, g["id"], m["id"])
        try:
            import gympulse_qcache as qc
            qc.clear("buddy_group_members")
            qc.clear("buddy_groups")
        except Exception:
            pass
        st.rerun()
