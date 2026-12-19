"""Newsletters: one designed email to the members who joined the gym's newsletter, sent in the background.

Members join from their member app or from the "Get our newsletter" link at the bottom of the gym's
other emails (members.newsletter_at, sql/phase81_newsletter_optin.sql). Each newsletter carries a
"Leave the newsletter" link. The worker checks again at send time.

The owner writes a headline, an optional picture, an opening and a few short stories.
Every recipient becomes one job in the communication queue; the scheduled worker sends
them 100 to a request, so nothing depends on the owner's browser staying open.
"""
from __future__ import annotations

import base64
import io
import re
import uuid
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

import gympulse_workspaces as gw

PURPOSE = "Newsletter"
MAX_STORIES = 4
AUDIENCES = {
    "active": "Everyone who joined",
    "recent": "Members who came in the last 30 days",
    "away": "Members not seen for 14+ days",
    "renewing": "Members renewing in the next 14 days",
    "lapsed": "Members whose plan ended in the last 60 days",
}


def _iso():
    return datetime.now(timezone.utc).isoformat()


def _fill(text, first, gym, saving=""):
    text = str(text or "")
    if not saving:                                         # "Renew now and save {saving}" -> "Renew now"
        text = re.sub(r"[ ,]*(?:and )?(?:save |saving )?\{saving\}( off)?", "", text)
    return (text.replace("{saving}", saving).replace("{first}", first or "there")
            .replace("{gym}", gym or "your gym"))


OFFER_PLANS = ("Weekly", "Monthly", "Quarterly", "Yearly")


def plan_of(member):
    return gw.plan_name((member or {}).get("membership_type"))


def saving_for(offer, plan):
    """What this member saves: on their own plan if it's on offer, otherwise the biggest saving. '' if none."""
    rows = {r["plan"]: r["was"] - r["now"] for r in (offer or {}).get("rows") or [] if r["was"] > r["now"]}
    if not rows:
        return ""
    best = rows.get(gw.plan_name(plan)) or max(rows.values())
    return f"₦{best:,.0f}"


def _first(member):
    return (gw._text(member.get("full_name") or member.get("name")).split(" ") or ["there"])[0] or "there"


def group(roster, key):
    """The members a newsletter goes to."""
    import gympulse_campaigns as gcamp
    if roster is None or roster.empty:
        return roster
    if key == "recent":
        days = pd.to_numeric(roster.get("days_since_last_visit"), errors="coerce")
        return roster[days.notna() & (days <= 30)]
    return gcamp.audience(roster, key)


def joined_ids(supabase, gym_id, ids):
    """The ids (as text) of these members who joined the newsletter. Empty before sql/phase81 is run."""
    out, ids = set(), [str(i) for i in ids]
    try:
        for i in range(0, len(ids), 200):
            rows = (supabase.table("members").select("id").eq("gym_id", gym_id)
                    .not_.is_("newsletter_at", "null").in_("id", ids[i:i + 200]).execute().data or [])
            out |= {str(r["id"]) for r in rows}
    except Exception:
        return set()
    return out


def reach(supabase, gym_id, members):
    """(sendable, no_email, unsubscribed, not_joined) for a group of members.
    Only members who joined the newsletter and still take emails are sendable."""
    import gympulse_campaigns as gcamp
    if members is None or members.empty:
        return members, 0, 0, 0
    has = members["email"].map(gcamp.deliverable) if "email" in members else \
        pd.Series(False, index=members.index)
    with_email = members[has]
    flags = gcamp.member_flags(supabase, gym_id, with_email["id"]) if len(with_email) else {}
    keep = [not flags.get(i, (False, None))[0] for i in with_email["id"]]
    takes_email = with_email[keep] if len(with_email) else with_email
    joined = joined_ids(supabase, gym_id, takes_email["id"]) if len(takes_email) else set()
    sendable = takes_email[takes_email["id"].astype(str).isin(joined)] if len(takes_email) else takes_email
    return (sendable, len(members) - len(with_email), len(with_email) - len(takes_email),
            len(takes_email) - len(sendable))


def set_joined(client, member_id, join, source="Member app"):
    now = _iso()
    client.table("members").update({"newsletter_at": now, "newsletter_source": source, "email_opt_out": False}
                                   if join else {"newsletter_at": None, "newsletter_source": None}
                                   ).eq("id", member_id).execute()


def render_member_join(sc, m, gym="your gym"):
    """In the member app: join or leave the gym's newsletter."""
    if "newsletter_at" not in m:                           # before sql/phase81 is run
        return
    joined = bool(m.get("newsletter_at")) and not m.get("email_opt_out")
    with st.expander("Newsletter", icon=":material/newspaper:"):
        st.write(f"News from {gym} by email: new classes, opening hours, offers and changes.")
        if "@" not in gw._text(m.get("email")):
            st.caption("Add your email at the front desk to get the newsletter.")
            return
        try:
            if joined:
                st.caption(f"You get it at {gw._text(m.get('email'))}.")
                if st.button("Leave the newsletter", key="mp2_news_no", use_container_width=True):
                    set_joined(sc, m["id"], False)
                    m["newsletter_at"] = None
                    st.success("Done. You won't get the newsletter any more.")
            elif st.button("Join the newsletter", key="mp2_news_yes", type="primary", use_container_width=True):
                set_joined(sc, m["id"], True)
                m["newsletter_at"] = _iso()
                st.success(f"You're in. The next newsletter will come to {gw._text(m.get('email'))}.")
        except Exception:
            st.caption("This isn't set up for your gym yet. Ask the front desk.")


def design(label, headline, picture_url, stories, gym, first="there", offer=None):
    d = {"style": "newsletter", "kind": "newsletter", "label": _fill(label, first, gym), "headline": _fill(headline, first, gym),
         "image_url": picture_url or "",
         "sections": [{"title": _fill(s["title"], first, gym), "text": _fill(s["text"], first, gym)}
                      for s in stories if (s.get("title") or "").strip() or (s.get("text") or "").strip()]}
    if offer and offer.get("rows"):
        d["offer"] = {"title": _fill(offer.get("title") or "", first, gym),
                      "rows": [{"plan": r["plan"], "now": float(r["now"]), "was": float(r["was"])}
                               for r in offer["rows"]],
                      "until": offer.get("until") or ""}
    return d


def member_links_ready(supabase, gym_id):
    """Each member can get their own offer payment link: the gym takes online payments and links can be signed."""
    try:
        import gympulse_memberpay as gmp
        gmp._secret()
        return bool(gmp.gym_account(supabase, gym_id))
    except Exception:
        return False


def member_button(button, offer, member, gym, ref=None):
    """The button for one member: the text with their saving filled in, and, when ref is given, their own
    payment page with the offer prices signed into it."""
    if not button:
        return None
    label = _fill(button[0], _first(member), gym, saving_for(offer, plan_of(member))) or "Renew now"
    if ref is None:
        return (label, button[1])
    import gympulse_memberpay as gmp
    prices = {r["plan"]: (r["now"], r["was"]) for r in offer["rows"]}
    return (label, gmp.offer_url(member.get("id"), prices, offer["last_day"], ref))


def drafts(month, year, owner):
    """Starting points the owner can pick and then edit. Generic wording, no prices filled in."""
    sign = f"See you at the gym,\n{owner}"
    return {
        "Monthly news": {
            "nl_subject": f"{month} at {{gym}}", "nl_label": f"{month} news", "nl_headline": "",
            "nl_intro": "Hi {first},\n\n", "nl_n": 2, "nl_offer": False, "nl_btn": "", "nl_aud": "active",
            "nl_sign": sign,
            "stories": [("", ""), ("", "")]},
        "Renewal offer": {
            "nl_subject": "{first}, renew now and save {saving}", "nl_label": "Members' offer",
            "nl_headline": "Renew now and pay less", "nl_intro":
                "Hi {first},\n\nFor a short time, members who renew get a lower price on their plan. "
                "Pick the plan that suits you below.",
            "nl_n": 1, "nl_offer": True, "nl_otitle": "", "nl_btn": "Renew now and save {saving}",
            "nl_aud": "renewing", "nl_sign": sign,
            "stories": [("How to renew", "Tap the button, choose your plan and pay. Your membership renews "
                                         "straight away. You can also pay at the front desk.")]},
        "Come back offer": {
            "nl_subject": "{first}, come back and save {saving}", "nl_label": "We've missed you",
            "nl_headline": "Come back for less", "nl_intro":
                "Hi {first},\n\nWe haven't seen you at {gym} for a while, and we'd love to have you back. "
                "Renew before the offer ends and you pay less for your plan.",
            "nl_n": 1, "nl_offer": True, "nl_otitle": "", "nl_btn": "Renew now and save {saving}",
            "nl_aud": "away", "nl_sign": sign,
            "stories": [("Your first session back", "Come at any time that suits you. Tell the front desk "
                                                    "it's your first session back and we'll help you ease in.")]},
        "Season's greeting": {
            "nl_subject": f"Thank you for {year}, {{first}}", "nl_label": "From all of us",
            "nl_headline": f"Thank you for training with us in {year}",
            "nl_intro": "Hi {first},\n\nEvery visit this year mattered to us. Thank you for choosing {gym}.",
            "nl_n": 1, "nl_offer": False, "nl_btn": "", "nl_aud": "active", "nl_sign": sign,
            "stories": [("Holiday opening hours", "Write your opening hours for the holidays here.")]},
    }


def _apply_draft(options):
    pick = options.get(st.session_state.get("nl_start"))
    if not pick:
        return
    for k, v in pick.items():
        if k != "stories":
            st.session_state[k] = v
    for i, (t, x) in enumerate(pick["stories"]):
        st.session_state[f"nl_t{i}"], st.session_state[f"nl_x{i}"] = t, x


def _picture(data):
    """A newsletter picture: at most 1200px wide, saved as JPEG. Returns (bytes, data URI)."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        im.draft("RGB", (1600, 1600))
        im = im.convert("RGB")
        if im.width > 1200:
            im = im.resize((1200, round(im.height * 1200 / im.width)))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=84, optimize=True, progressive=True)
        data = out.getvalue()
    except Exception:
        return None, ""
    return data, "data:image/jpeg;base64," + base64.b64encode(data).decode()


def _counts(supabase, campaign_id):
    """Delivery for one newsletter, read from its queue jobs and the member message log."""
    out = {"sent": 0, "skipped": 0, "failed": 0, "waiting": 0, "opened": 0, "reasons": {}}
    start = 0
    while True:
        rows = (supabase.table("communication_queue").select("status,last_error")
                .eq("campaign_id", campaign_id).range(start, start + 999).execute().data or [])
        for r in rows:
            s = r.get("status")
            if s == "sent":
                out["sent"] += 1
            elif s in ("queued", "processing"):
                out["waiting"] += 1
            elif s in ("skipped", "failed", "cancelled"):
                out["failed" if s == "failed" else "skipped"] += 1
                why = _reason(r.get("last_error") or ("Cancelled" if s == "cancelled" else "Not sent"))
                out["reasons"][why] = out["reasons"].get(why, 0) + 1
        if len(rows) < 1000:
            break
        start += 1000
    try:
        start = 0
        while True:
            rows = (supabase.table("messages").select("status")
                    .contains("meta", {"campaign_id": str(campaign_id)})
                    .range(start, start + 999).execute().data or [])
            out["opened"] += sum(1 for r in rows if str(r.get("status")).lower() in ("opened", "clicked"))
            if len(rows) < 1000:
                break
            start += 1000
    except Exception:
        pass
    return out


def _reason(text):
    t = str(text).lower()
    for hint, label in (("unsubscribed", "Unsubscribed"), ("no email", "No email address"),
                        ("no valid", "No valid email address"),
                        ("archived", "Member archived"), ("no longer exists", "Member archived"),
                        ("cancelled", "Cancelled"), ("frequency cap", "Had a promotion this week"),
                        ("hasn't joined", "Left the newsletter")):
        if hint in t:
            return label
    return "Email service error"


def _future(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")) > datetime.now(timezone.utc)
    except Exception:
        return False


def _when(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(gw.APP_TZ)
        return dt.strftime("%-d %b, %H:%M")
    except Exception:
        return "–"


def render_report(supabase, gym_id, gym="your gym"):
    try:
        items = (supabase.table("communication_campaigns").select("*").eq("gym_id", gym_id)
                 .eq("purpose", PURPOSE).order("created_at", desc=True).limit(8).execute().data or [])
    except Exception:
        items = []
    st.markdown("#### Sent and scheduled")
    if not items:
        st.caption("Your newsletters and how each one went will show here.")
        return
    rows, details = [], []
    for item in items:
        c = _counts(supabase, item["id"])
        total = c["sent"] + c["skipped"] + c["failed"] + c["waiting"]
        if item.get("status") == "cancelled":
            state = "Cancelled"
        elif c["waiting"]:
            state = "Scheduled" if _future(item.get("scheduled_for")) else "Sending"
        else:
            state = "Sent" if c["sent"] else "Not sent"
        rows.append({"Subject": _fill(gw._text(item.get("subject"), "Newsletter"), "", gym), "Status": state,
                     "Sent": c["sent"], "Opened": c["opened"] if c["sent"] else "–",
                     "Not sent": c["skipped"] + c["failed"], "Members": total,
                     "When": _when(item.get("scheduled_for") or item.get("created_at"))})
        details.append((item, c, state))
    gw.table(rows, pills={"Status": {"Sent": "lime", "Sending": "amber", "Scheduled": "grey",
                                      "Cancelled": "grey", "Not sent": "red"}}, wide=("Subject",))
    st.caption("Opened counts only members whose email app reports opens, so the real number is "
               "usually higher.")
    for item, c, state in details:
        if c["reasons"]:
            with st.expander(f"Why some didn't get “{_fill(gw._text(item.get('subject'), 'Newsletter'), '', gym)}”"):
                for why, n in sorted(c["reasons"].items(), key=lambda x: -x[1]):
                    st.write(f"{why}: {n}")
        if state == "Scheduled" and st.button(f"Cancel “{_fill(gw._text(item.get('subject'), 'Newsletter'), '', gym)}”",
                                             key=f"nl_cancel_{item['id']}"):
            stamp = _iso()
            (supabase.table("communication_queue").update({
                "status": "cancelled", "last_error": "Cancelled by the gym.", "updated_at": stamp})
             .eq("campaign_id", item["id"]).eq("gym_id", gym_id).eq("status", "queued").execute())
            (supabase.table("communication_campaigns").update({"status": "cancelled", "updated_at": stamp})
             .eq("id", item["id"]).eq("gym_id", gym_id).execute())
            st.session_state["nl_flash"] = "Newsletter cancelled. Nobody received it."
            st.rerun()


def render(supabase, gym_id, roster, owner_id=None, gym_name="your gym"):
    import streamlit.components.v1 as components
    import gympulse_campaigns as gcamp
    import gympulse_communications as comms
    import gympulse_smart_comms as smart

    gw.intro("Newsletter", ":material/newspaper:",
             "One email to your members: what's new, a renewal offer, a season's greeting. "
             "It sends in the background, so you can close this page once it's queued.")
    flash = st.session_state.pop("nl_flash", None)
    if flash:
        st.success(flash)
    if roster is None or roster.empty:
        st.info("Add members first.")
        return
    b = gcamp.brand()
    gym = b.get("gym") or gym_name
    month = datetime.now(gw.APP_TZ).strftime("%B")

    owner = b.get('owner') or b.get('sender_name') or gym
    options = drafts(month, datetime.now(gw.APP_TZ).year, owner)
    for k, v in options["Monthly news"].items():
        if k != "stories":
            st.session_state.setdefault(k, v)

    left, right = st.columns([1, 1], gap="large")
    with left:
        st.selectbox("Start from", list(options), key="nl_start", on_change=_apply_draft, args=(options,),
                     help="Fills in the email so you only change the details. Your own words replace the draft.")
        subject = st.text_input("Subject", key="nl_subject",
                                help="{first} becomes each member's first name and {gym} your gym's name.")
        label = st.text_input("Small line above the headline (optional)", key="nl_label")
        headline = st.text_input("Headline", key="nl_headline",
                                 placeholder="e.g. New 6am class from January")
        up = st.file_uploader("Picture (optional)", type=["jpg", "jpeg", "png", "webp"], key="nl_pic",
                              help="A real photo from your gym works best. It's resized to fit emails.")
        pic_bytes, pic_uri = _picture(up.getvalue()) if up else (None, "")
        if up and not pic_bytes:
            st.warning("That picture couldn't be read. Try a JPG or PNG.")
        intro = st.text_area("Opening", key="nl_intro", height=120)
        offer = None
        if st.toggle("Add an offer", key="nl_offer",
                     help="A box with the offer price, the usual price, what members save and when it ends."):
            offer_title = st.text_input("Offer name (optional)", key="nl_otitle",
                                        placeholder="e.g. End-of-year offer")
            st.caption("Fill in the plans on offer. Leave the offer price at 0 for a plan that isn't.")
            rows = []
            for plan in OFFER_PLANS:
                o1, o2 = st.columns(2)
                was = o1.number_input(f"{plan}: usual price (₦)", 0, 10_000_000, step=1000, key=f"nl_owas_{plan}")
                now = o2.number_input(f"{plan}: offer price (₦)", 0, 10_000_000, step=1000, key=f"nl_onow_{plan}")
                if now:
                    rows.append({"plan": plan, "now": float(now), "was": float(was)})
                    if was and now >= was:
                        st.caption(f"The {plan.lower()} offer isn't lower than the usual price, so no saving shows.")
            until = st.date_input("Offer ends", gw.today_local() + timedelta(days=14),
                                  min_value=gw.today_local(), key="nl_ountil")
            if rows:
                offer = {"title": offer_title, "rows": rows, "last_day": until,
                         "until": f"{until.day} {until.strftime('%B %Y')}"}
            else:
                st.caption("Add at least one offer price to show the box.")
        n = st.number_input("Stories", 0, MAX_STORIES, key="nl_n",
                            help="Short pieces of news, each with a title.")
        stories = []
        for i in range(int(n)):
            t = st.text_input(f"Story {i + 1} title", key=f"nl_t{i}")
            x = st.text_area(f"Story {i + 1}", key=f"nl_x{i}", height=110)
            stories.append({"title": t, "text": x})
        own_links = offer is not None and member_links_ready(supabase, gym_id)
        if own_links:
            btn_label = st.text_input("Button text", key="nl_btn", placeholder="Renew now and save {saving}",
                                      help="{saving} becomes what each member saves on their own plan.")
            st.caption(f"The button opens each member's own payment page. They choose a plan at the offer "
                       f"price, pay by Paystack, and their membership renews automatically. The offer lasts "
                       f"until {offer['until']}, once per member.")
            btn_url = ""
        else:
            c1, c2 = st.columns(2)
            btn_label = c1.text_input("Button text (optional)", key="nl_btn", placeholder="e.g. Book a class")
            btn_url = c2.text_input("Button link", key="nl_url", placeholder="https://")
            if offer is not None:
                st.caption("To give each member their own payment link at the offer price, switch on online "
                           "payments in Payments first.")
        signoff = st.text_area("Sign-off", key="nl_sign", height=80)
    if own_links:
        button = ((btn_label.strip() or "Renew now"), gw.APP_URL)
    else:
        button = (btn_label.strip(), btn_url.strip()) if btn_label.strip() and btn_url.strip().startswith("http") else None
        if btn_label.strip() and not button:
            left.caption("Add a link starting with https:// to show the button.")

    with right:
        sample = roster.iloc[0].to_dict()
        first = _first(sample)
        save = saving_for(offer, plan_of(sample))
        d = design(label, headline, pic_uri, stories, gym, first, offer)
        d["signoff"] = signoff
        st.caption(f"Preview, as {first} will see it")
        components.html(gcamp.render_message(b, _fill(subject, first, gym, save), _fill(intro, first, gym, save),
                                             "#", member_button(button, offer, sample, gym), design=d,
                                             news=("Leave the newsletter", "#")),
                        height=860, scrolling=True)

    st.markdown("#### Who gets it")
    a1, a2 = st.columns([1, 1])
    key = a1.selectbox("Members", list(AUDIENCES), format_func=AUDIENCES.get, key="nl_aud")
    members = group(roster, key)
    sendable, no_email, unsub, not_in = reach(supabase, gym_id, members)
    a2.markdown(f"**{len(sendable):,}** joined the newsletter and will get it"
                + (f"<br><span style='color:#9AA6B8'>{not_in:,} {"hasn't" if not_in == 1 else "haven't"} joined"
                   + (f", {no_email:,} no usable email address" if no_email else "")
                   + (f", {unsub:,} unsubscribed" if unsub else "") + "</span>"
                   if not_in or no_email or unsub else ""), unsafe_allow_html=True)
    st.caption("The newsletter only goes to members who asked for it. They join from their member app "
               "(Newsletter) or from the \"Get our newsletter\" link at the bottom of your other emails, "
               "and can leave from any newsletter.")

    when = st.radio("When", ["Send now", "Schedule"], horizontal=True, key="nl_when")
    scheduled = None
    if when == "Schedule":
        s1, s2 = st.columns(2)
        day = s1.date_input("Day", gw.today_local() + timedelta(days=1), min_value=gw.today_local(), key="nl_day")
        tm = s2.time_input("Time", datetime.strptime("09:00", "%H:%M").time(), key="nl_time")
        scheduled = datetime.combine(day, tm).replace(tzinfo=gw.APP_TZ)
        if scheduled <= datetime.now(gw.APP_TZ):
            st.warning("Pick a time later than now.")

    if not gcamp.ready():
        st.info("Email sending isn't switched on yet (RESEND_API_KEY on Render).")
    owner_email = gw._text((st.session_state.get("auth_user") or {}).get("email"))
    t1, t2 = st.columns([1, 2])
    if owner_email and gcamp.ready() and t1.button("Email me a test", key="nl_test", use_container_width=True):
        test = design(label, headline, "", stories, gym, first, offer)
        test["signoff"] = signoff
        if pic_bytes:
            test["image_url"] = gcamp.upload_asset(supabase, gym_id, f"newsletters/test-{uuid.uuid4().hex[:8]}.jpg",
                                                   pic_bytes, "image/jpeg") or ""
        try:
            gcamp.email_letter(owner_email, "Test: " + _fill(subject, first, gym, save),
                               _fill(intro, first, gym, save), button=member_button(button, offer, sample, gym),
                               design=test)
            t2.caption(f"Test sent to {owner_email}.")
        except Exception as error:
            t2.caption(f"The test couldn't be sent: {error}")

    ok_to_send = (gcamp.ready() and len(sendable) > 0 and subject.strip() and (headline.strip() or intro.strip())
                  and (scheduled is None or scheduled > datetime.now(gw.APP_TZ)))
    sure = st.checkbox(f"Yes, {'send' if when == 'Send now' else 'schedule'} this newsletter to "
                       f"{len(sendable):,} member{'s' if len(sendable) != 1 else ''}", key="nl_sure",
                       disabled=not ok_to_send)
    verb = "Send newsletter" if when == "Send now" else "Schedule newsletter"
    if st.button(verb, type="primary", key="nl_go", disabled=not (ok_to_send and sure), use_container_width=True):
        picture_url = ""
        if pic_bytes:
            picture_url = gcamp.upload_asset(supabase, gym_id, f"newsletters/{uuid.uuid4().hex}.jpg",
                                             pic_bytes, "image/jpeg") or ""
            if not picture_url:
                st.error("The picture couldn't be uploaded. Remove it or try again.")
                return
        due = scheduled or datetime.now(gw.APP_TZ)
        try:
            saved = smart._save_campaign(supabase, gym_id, owner_id, {
                "name": _fill(subject, "", gym)[:120], "gym_name": gym, "category": "marketing",
                "purpose": PURPOSE, "channel": "email", "subject": subject.strip(),
                "body": intro.strip() or headline.strip(), "audience": AUDIENCES[key],
                "status": "scheduled", "scheduled_for": due.isoformat(), "approved_at": _iso()})
        except Exception as error:
            st.error(f"The newsletter couldn't be saved: {error}")
            return
        if not saved:
            st.error("The newsletter couldn't be saved. Check the Smart Communications database setup.")
            return
        items = []
        for _, r in sendable.iterrows():
            m = r.to_dict()
            f, sv = _first(m), saving_for(offer, plan_of(m))
            nd = design(label, headline, picture_url, stories, gym, f, offer)
            nd["signoff"] = _fill(signoff, f, gym)
            items.append({"member": m, "subject": _fill(subject, f, gym, sv), "body": _fill(intro, f, gym, sv),
                          "button": member_button(button, offer, m, gym, saved["id"] if own_links else None),
                          "design": nd,
                          "key": comms.idempotency_key("newsletter", saved["id"], m.get("id"), "email")})
        try:
            queued = comms.queue_emails(supabase, gym_id, items, category="marketing", purpose=PURPOSE,
                                        scheduled_for=due, campaign_id=saved["id"])
        except Exception as error:
            st.error(f"The newsletter was saved but couldn't be queued: {error}")
            return
        gw.bump_data_version()
        st.session_state["nl_flash"] = (
            f"Queued for {queued:,} members. It usually starts within 5 to 15 minutes, and you can close this page."
            if when == "Send now" else
            f"Scheduled for {due.strftime('%-d %b at %H:%M')} to {queued:,} members.")
        st.rerun()

    st.markdown("---")
    render_report(supabase, gym_id, gym)
