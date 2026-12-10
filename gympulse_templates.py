"""GymPulse AI · The gym's own email templates (Smart Communications → Templates).

The owner writes an email once, with fields such as {First name} or {Plan ends} that are filled in for each
member, sees it exactly as a chosen member will (the gym's branded letter, gympulse_campaigns.render_message),
and sends it to one member or a group. Members who unsubscribed or have no email are skipped.
Every email sent is logged in messages, and replies come back to Follow-ups → Inbox when inbound email is set
up (supabase/functions/email-inbound, EMAIL_INBOUND_DOMAIN on Render).

Templates live in email_templates (sql/phase56_email_templates.sql).
"""
import re
import time

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import gympulse_workspaces as gw

SQL_HINT = "Run sql/phase56_email_templates.sql in Supabase to switch on templates."
MAX_GROUP = 300

# Fields the owner can put in an email: what they see, and what it becomes for each member
FIELDS = ["First name", "Full name", "Gym", "Plan", "Plan ends", "Days left", "Owes", "Last visit",
          "Member code"]

BUTTONS = {"": "No button", "pay": "Renew online"}

SIGN = "The {Gym} team"
# Ready-made emails, grouped by what they're for. Words in [brackets] are for the gym to fill in.
STARTERS = [
    {"group": "Renewals and money", "name": "Plan ending soon", "when": "A few days before a plan ends",
     "subject": "Your plan ends on {Plan ends}", "button": "pay",
     "design": {"style": "headline", "headline": "Your plan ends on {Plan ends}", "button_label": "Renew online",
                "signoff": SIGN},
     "body": "Hi {First name},\n\nA quick reminder that your {Plan} plan at {Gym} ends on {Plan ends}, in "
             "{Days left} days.\n\nYou can renew online with the button below, or at the front desk."},
    {"group": "Renewals and money", "name": "Plan has ended", "when": "The day after a plan ends",
     "subject": "Your plan at {Gym} has ended", "button": "pay",
     "design": {"style": "letter", "button_label": "Renew now", "signoff": SIGN},
     "body": "Hi {First name},\n\nYour {Plan} plan ended on {Plan ends}. Renew today and keep your routine going. "
             "It takes a minute online."},
    {"group": "Renewals and money", "name": "Thanks for renewing", "when": "After a member pays",
     "subject": "Thanks for renewing, {First name}", "button": None,
     "design": {"style": "personal", "signoff": SIGN},
     "body": "Hi {First name},\n\nThank you for renewing. Your {Plan} plan now runs until {Plan ends}.\n\n"
             "See you at {Gym}."},
    {"group": "Renewals and money", "name": "Balance reminder", "when": "When someone owes money",
     "subject": "A balance on your account at {Gym}", "button": None,
     "design": {"style": "letter", "signoff": SIGN},
     "body": "Hi {First name},\n\nThis is a friendly note that you have a balance of {Owes} at {Gym}.\n\n"
             "You can pay at the front desk, or scan the Pay balance code at the counter. Thank you."},
    {"group": "Renewals and money", "name": "Price change", "when": "Telling members about new prices",
     "subject": "A change to our prices", "button": None,
     "design": {"style": "personal", "signoff": SIGN},
     "body": "Hi {First name},\n\nWe want to tell you early: from [date], the {Plan} plan will cost [new price].\n\n"
             "Your current plan keeps its price until {Plan ends}. If you have any questions, reply to this email."},
    {"group": "Welcome and milestones", "name": "Welcome", "when": "The day someone joins",
     "subject": "Welcome to {Gym}, {First name}", "button": None,
     "design": {"style": "photo", "headline": "Welcome to {Gym}", "signoff": SIGN},
     "body": "Hi {First name},\n\nWe're glad you're here. Your {Plan} plan runs until {Plan ends}.\n\n"
             "If you have a question about classes, opening times or your plan, just reply to this email."},
    {"group": "Welcome and milestones", "name": "Birthday", "when": "On a member's birthday",
     "subject": "Happy birthday, {First name}", "button": None,
     "design": {"style": "headline", "headline": "Happy birthday, {First name}", "signoff": SIGN},
     "body": "Hi {First name},\n\nEveryone at {Gym} wishes you a great day. [Add a birthday treat here, if you "
             "offer one.]"},
    {"group": "Welcome and milestones", "name": "One month in", "when": "A month after joining",
     "subject": "One month at {Gym}", "button": None,
     "design": {"style": "personal", "signoff": SIGN},
     "body": "Hi {First name},\n\nYou've been with us a month. How is it going?\n\nIf anything could be better, "
             "a class time, the equipment, anything, reply and tell us. We read every reply."},
    {"group": "Bring them back", "name": "Haven't seen you", "when": "Two weeks without a visit",
     "subject": "We haven't seen you since {Last visit}", "button": None,
     "design": {"style": "personal", "signoff": SIGN},
     "body": "Hi {First name},\n\nWe noticed your last visit was on {Last visit}. Life gets busy, we know.\n\n"
             "Is there a time that would suit you better? Reply and we'll help you plan your week."},
    {"group": "Bring them back", "name": "Come back", "when": "After a plan has ended",
     "subject": "Your spot at {Gym} is still here", "button": "pay",
     "design": {"style": "photo", "headline": "Your spot is still here", "button_label": "Come back",
                "signoff": SIGN},
     "body": "Hi {First name},\n\nYour plan at {Gym} ended on {Plan ends}. Whenever you're ready, we'd love to "
             "see you back.\n\nIf something got in the way, reply and tell us."},
    {"group": "Gym news", "name": "Holiday opening hours", "when": "Before a public holiday",
     "subject": "Opening hours over the holiday", "button": None,
     "design": {"style": "headline", "headline": "Holiday opening hours", "signoff": SIGN},
     "body": "Hi {First name},\n\nHere are our opening hours over the holiday:\n\n[Day and date]: [times]\n"
             "[Day and date]: [times]\n\nNormal hours return on [date]."},
    {"group": "Gym news", "name": "New class", "when": "Launching a class",
     "subject": "New at {Gym}: [class name]", "button": None,
     "design": {"style": "photo", "headline": "New class: [class name]", "signoff": SIGN},
     "body": "Hi {First name},\n\nWe're starting [class name] on [day] at [time], with [coach].\n\n"
             "Reply to save your place."},
    {"group": "Gym news", "name": "Quick feedback", "when": "Any time you want to listen",
     "subject": "One question, {First name}", "button": None,
     "design": {"style": "personal", "signoff": SIGN},
     "body": "Hi {First name},\n\nOn a scale of 1 to 10, how likely are you to recommend {Gym} to a friend?\n\n"
             "Just reply with a number. If you add a sentence about why, even better."},
    {"group": "Gym news", "name": "Bring a friend", "when": "Growing by word of mouth",
     "subject": "Bring a friend to {Gym}", "button": None,
     "design": {"style": "letter", "signoff": SIGN},
     "body": "Hi {First name},\n\nKnow someone who'd enjoy training with you? Bring them along [day or week].\n\n"
             "[Say what the friend gets, for example a free first session.]"},
]

STYLES = {"personal": ("Personal", "Reads like a note from you. No header."),
          "letter": ("Letter", "Your logo on top, then the message."),
          "headline": ("Headline", "A big line people read first."),
          "photo": ("Photo", "Your gym photo across the top.")}


def _thumb(style, on, accent):
    """A small drawing of each style, so owners pick by eye."""
    ink, line, page = "#E8EDF5", "#3A4458", "#151B28"
    bar = f'<rect x="10" y="10" width="100" height="12" rx="2" fill="#0B1020" stroke="{line}"/>'
    lines = "".join(f'<rect x="18" y="{y}" width="{w}" height="4" rx="2" fill="{line}"/>'
                    for y, w in ((54, 76), (62, 84), (70, 60)))
    head = f'<rect x="18" y="38" width="4" height="10" fill="{accent}"/><rect x="26" y="40" width="60" height="6" rx="2" fill="{ink}"/>'
    btn = f'<rect x="18" y="78" width="30" height="8" rx="3" fill="{accent}"/>'
    body = {"personal": f'<rect x="18" y="16" width="34" height="4" rx="2" fill="{line}"/>'
                        + "".join(f'<rect x="18" y="{y}" width="{w}" height="4" rx="2" fill="{line}"/>'
                                  for y, w in ((30, 80), (38, 84), (46, 70), (58, 80), (66, 50))),
            "letter": bar + f'<rect x="10" y="22" width="100" height="2" fill="{accent}"/>'
                      + "".join(f'<rect x="18" y="{y}" width="{w}" height="4" rx="2" fill="{line}"/>'
                                for y, w in ((34, 80), (42, 84), (50, 64))) + btn.replace('y="78"', 'y="62"'),
            "headline": bar + f'<rect x="10" y="22" width="100" height="2" fill="{accent}"/>' + head + lines,
            "photo": f'<rect x="10" y="8" width="100" height="26" fill="#2A3446"/>'
                     f'<path d="M10 34 L40 18 L58 28 L74 20 L110 34 Z" fill="#3B475D"/>'
                     f'<rect x="10" y="34" width="100" height="3" fill="{accent}"/>' + head + lines}[style]
    edge = accent if on else "rgba(255,255,255,0.12)"
    return (f'<svg viewBox="0 0 120 96" width="100%" style="display:block;border-radius:8px;'
            f'outline:{"2px" if on else "1px"} solid {edge};outline-offset:{"2px" if on else "0"};background:{page}" '
            f'role="img" aria-label="{STYLES[style][0]} style">{body}</svg>')


AUDIENCES = ["One member", "Active members", "Plan ends within 7 days", "Plan ended in the last 60 days",
             "Owes money", "Birthday this month", "Not in for 14 days or more", "Every member"]

CSS = """<style>
/* Templates: a quiet list on the left, the letter on the right */
html body .stApp.stApp .st-key-tpl_list div[class*="st-key-tpl_pick_"] button,
html body .stApp.stApp .st-key-tpl_list div[class*="st-key-tpl_on_"] button {
  justify-content: flex-start !important; text-align: left !important; width: 100% !important;
  border: 0 !important; border-left: 2px solid rgba(255,255,255,0.10) !important; border-radius: 0 !important;
  background: transparent !important; box-shadow: none !important; padding: 8px 12px !important;
  min-height: 44px !important; }
html body .stApp.stApp .st-key-tpl_list div[class*="st-key-tpl_on_"] button {
  border-left-color: var(--gp-lime, #B7F34A) !important; background: rgba(255,255,255,0.04) !important; }
html body .stApp.stApp .st-key-tpl_list div[class*="st-key-tpl_"] button div,
html body .stApp.stApp .st-key-tpl_list div[class*="st-key-tpl_"] button p {
  justify-content: flex-start !important; text-align: left !important; font-size: 15px !important;
  font-weight: 500 !important; }
html body .stApp.stApp .st-key-tpl_list div[class*="st-key-tpl_pick_"] button p { color: var(--gp-muted, #9AA4B2) !important; }
html body .stApp .st-key-tpl_list [data-testid="stElementContainer"] { margin-bottom: -8px; }
html body .stApp .tpl-meta { color: var(--gp-muted, #9AA4B2); font-size: 13px; margin: 0 0 14px 14px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
html body .stApp .st-key-tpl_fields button { min-height: 36px !important; padding: 4px 12px !important;
  border-radius: 999px !important; }
html body .stApp .st-key-tpl_fields button p { font-size: 13px !important; }
html body .stApp .st-key-tpl_fields [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; gap: 6px !important; }
html body .stApp .st-key-tpl_fields [data-testid="stColumn"] { width: auto !important; flex: 0 0 auto !important;
  min-width: 0 !important; }
html body .stApp .tpl-rule { border-top: 1px solid rgba(255,255,255,0.08); margin: 24px 0 16px; }
html body .stApp .tpl-h { font-size: 18px; font-weight: 600; margin: 0 0 4px; }
html body .stApp .tpl-gap { color: var(--gp-muted, #9AA4B2); font-size: 13px; margin-bottom: 8px; }
html body .stApp .tpl-phone { color: var(--gp-muted, #9AA4B2); font-size: 13px; margin: 0 0 8px; }
@media (min-width: 900px) {
  html body .stApp [data-testid="stColumn"]:has(> div > .st-key-tpl_preview),
  html body .stApp [data-testid="stColumn"]:has(.st-key-tpl_preview) { align-self: flex-start; position: sticky; top: 64px; } }
html body .stApp .st-key-tpl_styles [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; gap: 8px !important; }
html body .stApp .st-key-tpl_styles [data-testid="stColumn"] { min-width: 0 !important; width: 25% !important;
  flex: 1 1 0 !important; }
html body .stApp .st-key-tpl_styles button { padding: 4px 0 !important; }
html body .stApp .st-key-tpl_styles button p { font-size: 13px !important; }
html body .stApp .st-key-tpl_preview iframe { border-radius: 12px; border: 1px solid rgba(255,255,255,0.10); }
</style>"""


# ------------------------------------------------------------------ data
def load(supabase, gym_id):
    """The gym's templates, newest edit first, or None before the SQL is run."""
    try:
        return (supabase.table("email_templates").select("*").eq("gym_id", gym_id)
                .order("updated_at", desc=True).execute().data or [])
    except Exception:
        return None


def _save(supabase, gym_id, tid, row):
    from datetime import datetime, timezone
    row = {**row, "updated_at": datetime.now(timezone.utc).isoformat()}
    if tid:
        supabase.table("email_templates").update(row).eq("id", tid).eq("gym_id", gym_id).execute()
        return tid
    res = supabase.table("email_templates").insert({**row, "gym_id": gym_id}).execute().data or [{}]
    return res[0].get("id")


def fill(text, values):
    """Put each member's details in place of {First name}, {Plan ends} and so on (any letter case)."""
    def sub(m):
        key = m.group(1).strip().lower()
        for f in FIELDS:
            if f.lower() == key:
                return str(values.get(f, ""))
        return m.group(0)
    return re.sub(r"\{([^{}]{1,30})\}", sub, str(text or ""))


def used_fields(*texts):
    found = set()
    for t in texts:
        for m in re.finditer(r"\{([^{}]{1,30})\}", str(t or "")):
            k = m.group(1).strip().lower()
            found.update(f for f in FIELDS if f.lower() == k)
    return [f for f in FIELDS if f in found]


def member_values(r, gym):
    """What each field says for one member (from gympulse_lists.build_table). Blank when not on record."""
    today = pd.Timestamp(gw.today_local())
    end = pd.to_datetime(r.get("membership_end"), errors="coerce")
    left = None if pd.isna(end) else int((end - today).days)
    away = pd.to_numeric(r.get("days_since_last_visit"), errors="coerce")
    owes = float(pd.to_numeric(r.get("balance_owed"), errors="coerce") or 0) if not pd.isna(
        pd.to_numeric(r.get("balance_owed"), errors="coerce")) else 0.0
    name = gw._text(r.get("full_name"), "")
    plan = gw._text(r.get("membership_type"), "")
    return {"First name": (name.split() or ["there"])[0], "Full name": name or "there", "Gym": gym,
            "Plan": gw.plan_phrase(plan) if plan else "",
            "Plan ends": "" if pd.isna(end) else f"{end:%-d %B %Y}",
            "Days left": "" if left is None or left < 0 else str(left),
            "Owes": f"₦{owes:,.0f}" if owes > 0 else "₦0",
            "Last visit": "" if pd.isna(away) else f"{today - pd.Timedelta(days=int(away)):%-d %B}",
            "Member code": gw.member_code(r["id"]) if r.get("id") else ""}


def _button(kind, member_id, design=None):
    label = gw._text((design or {}).get("button_label"), "Renew online")
    if kind == "pay" and member_id:
        try:
            import gympulse_memberpay as gmp
            sc = gmp._service()
            if sc and gmp.gym_account(sc, st.session_state.get("gym_id")):
                return (label, gmp.pay_url(member_id))
        except Exception:
            return None
    return None


def _clean(d):
    """A design with only the keys that mean something, so 'changed?' compares like with like."""
    d = dict(d or {})
    out = {"style": d.get("style") if d.get("style") in STYLES else "letter",
           "theme": "dark" if d.get("theme") == "dark" else "light"}
    for key in ("accent", "headline", "signoff", "button_label"):
        if gw._text(d.get(key)):
            out[key] = str(d[key])
    return out


def fill_design(design, values):
    d = dict(design or {})
    for key in ("headline", "signoff"):
        if d.get(key):
            d[key] = fill(d[key], values)
    return d


HEX = re.compile(r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def norm_hex(text):
    """'1f2a44', '#1F2A44' or '#1fa' -> '#1F2A44' / '#11FFAA'; None when it isn't a colour code."""
    m = HEX.match(str(text or "").strip())
    if not m:
        return None
    h = m.group(1)
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return "#" + h.upper()


def colours_from_image(data, n=5):
    """The main colours of a logo or photo, strongest first, as colour codes. Transparent pixels and
    near-white / near-black backgrounds are skipped unless the logo has nothing else."""
    if not data:
        return []
    try:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        im.draft("RGB", (300, 300))
        im.thumbnail((160, 160))
        im = im.convert("RGBA")
        px = [(r, g, b_) for r, g, b_, a in im.getdata() if a > 128]
        if not px:
            return []

        def vivid(c):
            mx, mn = max(c), min(c)
            return mx - mn > 28 and 30 < mx and mn < 235
        keep = [c for c in px if vivid(c)] or px
        pal = Image.new("RGB", (len(keep), 1))
        pal.putdata(keep)
        q = pal.quantize(colors=min(8, max(1, len(set(keep)))), method=Image.Quantize.MEDIANCUT)
        counts = sorted(q.getcolors() or [], reverse=True)
        p = q.getpalette()
        out = []
        for _cnt, idx in counts:
            r, g, b_ = p[idx * 3: idx * 3 + 3]
            h = f"#{r:02X}{g:02X}{b_:02X}"
            if all(sum(abs(int(h[i:i + 2], 16) - int(o[i:i + 2], 16)) for i in (1, 3, 5)) > 60 for o in out):
                out.append(h)
            if len(out) >= n:
                break
        return out
    except Exception:
        return []


def _ink(hexcode):
    r, g, b_ = (int(hexcode[i:i + 2], 16) for i in (1, 3, 5))
    return "#0A0F1E" if 0.2126 * r + 0.7152 * g + 0.0722 * b_ > 150 else "#FFFFFF"


def _logo_colours(url):
    cache = st.session_state.setdefault("_logo_cols", {})
    if url and url not in cache:
        import gympulse_campaigns as gcamp
        cache[url] = colours_from_image(gcamp._fetch_image(url))
    return cache.get(url, []) if url else []


def _accent_picker(k, current, gym_color, logo_url=""):
    """Type the gym's colour code (as in Canva, e.g. #1F2A44) and see the colour beside it."""
    gym_color = norm_hex(gym_color) or "#B7F34A"
    start = norm_hex(current) or gym_color
    st.session_state.setdefault(f"{k}_hex", start)
    typed = st.session_state[f"{k}_hex"]
    good = norm_hex(typed)
    shown = good or start
    # 1 · from the logo: tap a colour (no code needed)
    up = st.session_state.get(f"{k}_logo_up")
    found = colours_from_image(up.getvalue()) if up is not None else _logo_colours(logo_url)
    if found:
        st.markdown("<div style='color:#93A1B8;font-size:13.5px;margin:4px 0 6px'>Colours in your logo: tap one</div>",
                    unsafe_allow_html=True)
        st.markdown("<style>" + "".join(
            f'html body .stApp.stApp.stApp div.stElementContainer[class*="st-key-{k}_lc{i}"] div button[kind] {{ background: {c} !important; background-color: {c} !important; color: {_ink(c)} !important; '
            f'border: 1px solid rgba(255,255,255,.18) !important; font-variant-numeric: tabular-nums; }}'
            for i, c in enumerate(found)) + "</style>", unsafe_allow_html=True)
        cols = st.columns(len(found))
        for i, c in enumerate(found):
            cols[i].button(c, key=f"{k}_lc{i}", use_container_width=True,
                           on_click=lambda c=c: st.session_state.__setitem__(f"{k}_hex", c))
    # 2 · type the code (as in Canva)
    c1, c2 = st.columns([0.18, 1], vertical_alignment="bottom")
    c1.markdown(f'<div title="{shown}" style="width:46px;height:46px;border-radius:10px;background:{shown};'
                'box-shadow:inset 0 0 0 1px rgba(255,255,255,.22);margin-bottom:2px"></div>', unsafe_allow_html=True)
    c2.text_input("Accent colour code", key=f"{k}_hex", max_chars=7, placeholder="#1F2A44",
                  help="Type your gym's colour code, the 6-character code from Canva, your logo file or your "
                       "designer, for example #1F2A44. Your gym colour from email branding is filled in to start.")
    # 3 · don't know it? pick by eye, or find it from the logo
    with st.expander("Don't know your colour code?"):
        st.caption("Pick the colour by eye, or add your logo and tap one of its colours above.")
        st.color_picker("Pick by eye", value=shown, key=f"{k}_wheel",
                        on_change=lambda: st.session_state.__setitem__(f"{k}_hex",
                                                                       str(st.session_state[f"{k}_wheel"]).upper()))
        if not logo_url:
            st.file_uploader("Your logo (PNG or JPG)", type=["png", "jpg", "jpeg", "webp"], key=f"{k}_logo_up",
                             help="Only used to find its colours here. Add it for good in Settings, Email branding.")
    if not good:
        st.caption(f"\"{typed}\" isn't a colour code. Use # and 6 letters or numbers, for example #1F2A44.")
    elif shown != gym_color:
        st.button("Use my gym colour", key=f"{k}_hex_reset", type="tertiary",
                  on_click=lambda: st.session_state.__setitem__(f"{k}_hex", gym_color))
    return shown


def _design_controls(k, design, b):
    """Style (by picture), background, accent colour, headline and sign-off. Returns the chosen design."""
    d = _clean(design)
    st.session_state.setdefault(f"{k}_style", d["style"])
    gw._md('<div class="tpl-rule" style="margin:16px 0 12px"></div><div class="tpl-h">Design</div>')
    accent = (norm_hex(st.session_state.get(f"{k}_hex")) or norm_hex(d.get("accent")) or b["color"])
    cols = st.container(key="tpl_styles").columns(4)
    for i, (key, (label, hint)) in enumerate(STYLES.items()):
        with cols[i]:
            gw._md(_thumb(key, st.session_state[f"{k}_style"] == key, accent))
            if st.button(label, key=f"{k}_st_{key}", type="tertiary", help=hint, use_container_width=True):
                st.session_state[f"{k}_style"] = key
                st.rerun()
    style = st.session_state[f"{k}_style"]
    theme = st.radio("Background", ["light", "dark"], format_func={"light": "White", "dark": "Black"}.get,
                     index=1 if d["theme"] == "dark" else 0, horizontal=True, key=f"{k}_theme")
    picked = _accent_picker(k, d.get("accent") or b["color"], b["color"], b.get("logo_url", ""))
    out = {"style": style, "theme": theme}
    if picked and picked.lower() != str(b["color"]).lower():
        out["accent"] = picked
    if style in ("headline", "photo"):
        head = st.text_input("Headline", value=d.get("headline") or "", key=f"{k}_head", max_chars=80,
                             placeholder="e.g. Your plan ends on {Plan ends}")
        if head.strip():
            out["headline"] = head.strip()
        if style == "photo" and not b.get("photo_url"):
            st.caption("No gym photo yet: add one in Settings, Email branding. Until then the top shows your gym name.")
    sign = st.text_area("Sign-off", value=d.get("signoff") or "", key=f"{k}_sign", height=68, max_chars=200,
                        placeholder="e.g. Tunde and the {Gym} team")
    if sign.strip():
        out["signoff"] = sign.strip()
    return out


def _gallery(supabase, gym_id, first):
    """Pick a ready-made email (grouped by what it's for) or start blank."""
    import gympulse_campaigns as gcamp
    b = gcamp.brand()
    top, close = st.columns([4, 1], vertical_alignment="bottom")
    top.markdown("**Choose an email to start from**" if not first else "**Write an email once, send it to anyone.**")
    if not first and close.button("Back to my templates", key="tpl_gal_close", type="tertiary"):
        st.session_state.pop("tpl_gallery", None)
        st.rerun()
    st.caption("Each one fills in the member's name, plan dates or balance. Pick one, then change the words and "
               "the look to suit your gym.")
    groups = {}
    for i, s in enumerate(STARTERS):
        groups.setdefault(s["group"], []).append((i, s))
    for g, items in groups.items():
        gw._md(f'<div class="tpl-rule" style="margin:18px 0 8px"></div><div class="tpl-h">{gw._esc(g)}</div>')
        for i, s in items:
            c0, c1, c2 = st.columns([0.55, 3.2, 1.2], vertical_alignment="center")
            with c0:
                gw._md(_thumb(s["design"]["style"], False, b["color"]))
            c1.markdown(f"**{s['name']}**  \n{s['when']}. {STYLES[s['design']['style']][0]} style.")
            if c2.button("Use this", key=f"tpl_use_{i}", use_container_width=True):
                row = {k: s[k] for k in ("name", "subject", "body", "button", "design")}
                st.session_state["tpl_sel"] = _save(supabase, gym_id, None, row)
                st.session_state.pop("tpl_gallery", None)
                st.rerun()
    gw._md('<div class="tpl-rule" style="margin:18px 0 8px"></div>')
    if st.button("Start blank", key="tpl_start_blank"):
        st.session_state["tpl_sel"] = _save(supabase, gym_id, None, {
            "name": "New email", "subject": "", "body": "Hi {First name},\n\n",
            "design": {"style": "personal", "signoff": SIGN}})
        st.session_state.pop("tpl_gallery", None)
        st.rerun()


def audience(df, who):
    if df.empty or who in ("One member", "Every member"):
        return df
    today = pd.Timestamp(gw.today_local())
    if who == "Active members":
        return df[df["_status"].isin(["Active", "Ends within 7 days"])]
    if who == "Plan ends within 7 days":
        return df[(df["_left"] >= 0) & (df["_left"] <= 7)]
    if who == "Plan ended in the last 60 days":
        return df[(df["_left"] < 0) & (df["_left"] >= -60)]
    if who == "Owes money":
        return df[df["_owes"] > 0]
    if who == "Birthday this month":
        return df[df["_dob"].dt.month == today.month]
    if who == "Not in for 14 days or more":
        return df[df["_away"] >= 14]
    return df


# ------------------------------------------------------------------ the screen
def render_templates(supabase, gym_id, assess_fn):
    import gympulse_campaigns as gcamp
    import gympulse_lists as gl
    gw._md(CSS)
    rows = load(supabase, gym_id)
    if rows is None:
        st.info(SQL_HINT)
        return
    flash = st.session_state.pop("tpl_flash", None)
    if flash:
        st.success(flash)
    if not rows or st.session_state.get("tpl_gallery"):
        _gallery(supabase, gym_id, first=not rows)
        return

    by_id = {r["id"]: r for r in rows}
    sel = st.session_state.get("tpl_sel")
    if sel not in by_id:
        sel = rows[0]["id"]
        st.session_state["tpl_sel"] = sel
    t = by_id[sel]
    left, right, view = st.columns([0.85, 1.55, 1.25], gap="large")

    with left.container(key="tpl_list"):
        gw._md('<div class="tpl-h">Your templates</div>')
        for r in rows:
            on = r["id"] == sel
            if st.button(r["name"], key=f"tpl_{'on' if on else 'pick'}_{r['id']}", use_container_width=True):
                st.session_state["tpl_sel"] = r["id"]
                st.rerun()
            sent = int(r.get("times_sent") or 0)
            gw._md(f'<div class="tpl-meta">{gw._esc(r.get("subject") or "No subject yet")}'
                   + (f", sent {sent} time{'s' if sent != 1 else ''}" if sent else "") + "</div>")
        if st.button("New template", key="tpl_new", icon=":material/add:"):
            st.session_state["tpl_gallery"] = True
            st.rerun()

    k = f"tpl_{sel}"
    st.session_state.setdefault(f"{k}_name", t["name"])
    st.session_state.setdefault(f"{k}_subj", t.get("subject") or "")
    st.session_state.setdefault(f"{k}_body", t.get("body") or "")

    def _insert(field):
        cur = st.session_state.get(f"{k}_body", "")
        st.session_state[f"{k}_body"] = cur + ("" if not cur or cur.endswith((" ", "\n")) else " ") + "{" + field + "}"

    with right:
        name = st.text_input("Template name", key=f"{k}_name", max_chars=80)
        subject = st.text_input("Subject", key=f"{k}_subj", max_chars=200)
        body = st.text_area("Email", key=f"{k}_body", height=260, max_chars=8000)
        with st.container(key="tpl_fields"):
            st.caption("Add a detail that changes for each member:")
            cols = st.columns(len(FIELDS))
            for i, f in enumerate(FIELDS):
                cols[i].button(f, key=f"tpl_f_{sel}_{i}", on_click=_insert, args=(f,))
        b = gcamp.brand()
        design = _design_controls(k, dict(t.get("design") or {}), b)
        btn = st.radio("Button at the end", list(BUTTONS), format_func=BUTTONS.get, horizontal=True,
                       index=list(BUTTONS).index(t.get("button") or ""), key=f"{k}_btn",
                       help="Renew online opens the member's own payment page (online payments must be on).")
        if btn == "pay":
            design["button_label"] = st.text_input("Button words", value=design.get("button_label") or "Renew online",
                                                   key=f"{k}_blabel", max_chars=30).strip() or "Renew online"
        else:
            design.pop("button_label", None)
        c1, c2, _ = st.columns([1, 1, 2])
        changed = (name != t["name"] or subject != (t.get("subject") or "") or body != (t.get("body") or "")
                   or (btn or None) != (t.get("button") or None) or design != _clean(t.get("design") or {}))
        if c1.button("Save changes" if changed else "Saved", key=f"{k}_save", disabled=not changed,
                     use_container_width=True):
            _save(supabase, gym_id, sel, {"name": (name or "Untitled").strip()[:80], "subject": subject.strip(),
                                          "body": body, "button": btn or None, "design": design})
            st.session_state["tpl_flash"] = "Template saved."
            st.rerun()
        if c2.button("Delete", key=f"{k}_del", type="tertiary"):
            supabase.table("email_templates").delete().eq("id", sel).eq("gym_id", gym_id).execute()
            for suffix in ("name", "subj", "body", "btn", "style", "theme", "accent", "head", "sign", "blabel"):
                st.session_state.pop(f"{k}_{suffix}", None)
            st.session_state.pop("tpl_sel", None)
            st.session_state["tpl_flash"] = f"{t['name']} deleted."
            st.rerun()

        df = gl.build_table(supabase, gym_id, assess_fn)

    # -------------------------------------------------------------- preview with a real member, beside the editor
    with view.container(key="tpl_preview"):
        gw._md('<div class="tpl-h">How it looks</div>')
        if df.empty:
            st.caption("Add members to preview this email with real details.")
            return
        df = df.sort_values("full_name")
        has_email = df[df["email"].fillna("").astype(str).str.contains("@")] if "email" in df.columns else df
        pool = has_email if len(has_email) else df
        names = dict(zip(pool["id"], pool["full_name"]))
        who = st.selectbox("Preview as", list(names), format_func=lambda i: names.get(i, ""), key="tpl_prev_as",
                           label_visibility="collapsed")
        prow = pool[pool["id"] == who].iloc[0].to_dict()
        vals = member_values(prow, b["gym"])
        gaps = [f for f in used_fields(subject, body, design.get("headline"), design.get("signoff"))
                if not vals.get(f)]
        if "[" in subject + body + gw._text(design.get("headline")):
            gw._md('<div class="tpl-gap">Fill in the parts in [brackets] before you send it.</div>')
        gw._md(f'<div class="tpl-phone">What {gw._esc(vals["First name"])} sees: '
               f'<b>{gw._esc(fill(subject, vals) or "(no subject)")}</b></div>')
        if gaps:
            gw._md(f'<div class="tpl-gap">{gw._esc(names[who])} has no {", ".join(g.lower() for g in gaps)} on '
                   'record, so that part will be blank for them.</div>')
        components.html(gcamp.render_message(b, fill(subject, vals) or "(no subject)", fill(body, vals), "#",
                                             _button(btn, who, design) or ((design.get("button_label") or "Renew online", "#")
                                                                         if btn == "pay" else None),
                                             design=fill_design(design, vals)),
                        height=600, scrolling=True)

    with right:
        # ---------------------------------------------------------- send
        gw._md('<div class="tpl-rule"></div><div class="tpl-h">Send it</div>')
        if changed:
            st.caption("Save your changes first, so everyone gets the version you see.")
            return
        if not gcamp.ready():
            st.info("Email sending isn't switched on yet (RESEND_API_KEY on Render).")
            return
        if not subject.strip() or not body.strip():
            st.caption("Add a subject and a message first.")
            return
        aud = st.selectbox("Who gets it", AUDIENCES, key="tpl_aud")
        if aud == "One member":
            allnames = dict(zip(df["id"], df["full_name"]))
            one = st.selectbox("Member", list(allnames), index=None, format_func=lambda i: allnames.get(i, ""),
                               placeholder="Choose a member", key="tpl_one")
            group = df[df["id"] == one] if one else df.iloc[0:0]
        else:
            group = audience(df, aud)
        with_email = group[group["email"].fillna("").astype(str).str.contains("@")] if len(group) else group
        flags = gcamp.member_flags(supabase, gym_id, with_email["id"]) if len(with_email) else {}
        ok = with_email[[not flags.get(i, (False, None))[0] for i in with_email["id"]]] if len(with_email) \
            else with_email
        note = []
        if len(group) - len(with_email):
            note.append(f"{len(group) - len(with_email)} have no email")
        if len(with_email) - len(ok):
            note.append(f"{len(with_email) - len(ok)} unsubscribed")
        if aud != "One member" or len(group):
            st.markdown(f"**{len(ok)}** will get it" + (f". {', '.join(note).capitalize()}." if note else "."))
        frm, reply = gcamp.sender_for(b)
        st.caption(f"From {frm}. " + ("Replies come to your Inbox here." if inbound_ready()
                                      else (f"Replies go to {reply}." if reply else "")))
        if len(ok) > MAX_GROUP:
            st.warning(f"That's more than {MAX_GROUP} people. Choose a smaller group.")
            return
        st.session_state.setdefault("tpl_test_to", gw._text((st.session_state.get("auth_user") or {}).get("email")))
        t1, t2 = st.columns([2, 1], vertical_alignment="bottom")
        test_to = t1.text_input("Send a test to", key="tpl_test_to", placeholder="you@example.com",
                                help="Any email you can open. The test is filled in as the member in the preview.")
        if t2.button("Send a test", key="tpl_test", use_container_width=True, disabled="@" not in test_to):
            try:
                gcamp.email_letter(test_to.strip(), "[Test] " + fill(subject, vals), fill(body, vals),
                                   button=_button(btn, who, design), design=fill_design(design, vals))
                st.success(f"Test sent to {test_to.strip()}, filled in as {names[who]}.")
            except Exception as error:
                st.error(str(error))
        c1, _ = st.columns([1, 1])
        if not len(ok):
            return
        sure = st.checkbox(f"Yes, email {len(ok)} member{'s' if len(ok) != 1 else ''}", key=f"tpl_sure_{sel}")
        if c1.button(f"Send to {len(ok)}", type="primary", key="tpl_send", disabled=not sure,
                     use_container_width=True):
            bar = st.progress(0.0, text="Sending…")
            sent = failed = 0
            for i, (_, r) in enumerate(ok.iterrows(), 1):
                v = member_values(r.to_dict(), b["gym"])
                good, _msg = gcamp.email_member(supabase, gym_id, {"id": r["id"], "email": r["email"],
                                                                   "full_name": r["full_name"]},
                                                fill(subject, v), fill(body, v), _button(btn, r["id"], design),
                                                fill_design(design, v),
                                                category="operational" if t.get("group") == "Renewals and money" else "marketing")
                sent += good
                failed += not good
                bar.progress(i / len(ok), text=f"Sent {sent} of {len(ok)}")
                if len(ok) > 1:
                    time.sleep(0.6)                      # stay within the email service's rate limit
            try:
                from datetime import datetime, timezone
                supabase.table("email_templates").update({
                    "times_sent": int(t.get("times_sent") or 0) + sent,
                    "last_sent_at": datetime.now(timezone.utc).isoformat()}).eq("id", sel).execute()
            except Exception:
                pass
            gw.bump_data_version()
            st.session_state["tpl_flash"] = (f"Sent to {sent} member{'s' if sent != 1 else ''}."
                                             + (f" {failed} couldn't be sent." if failed else ""))
            st.rerun()


def inbound_ready():
    import gympulse_followups as fu
    return bool(fu._secret("EMAIL_INBOUND_DOMAIN"))
