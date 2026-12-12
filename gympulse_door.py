"""GymPulse AI · Door access: paid members get in, others are stopped at the door.

How it fits together (sql/phase45_door_access.sql):
  - A reader at the door (QR scanner, card or key-fob reader) types the member's code into the door screen
    (usegympulseai.com/?door=<device key>, open on a tablet at the entrance), or a door controller calls the
    door-access web link (supabase/functions/door-access).
  - door_check() decides: active membership (plus the gym's grace days) or valid HMO cover gets in; unknown,
    archived, suspended, frozen, no plan or expired is refused, with the reason. Every attempt is logged, and
    each entry counts as a check-in, so attendance and risk scores update by themselves.
  - Optional door opener link: when a member is let in, GymPulse calls it to release the lock (for example a
    smart relay's cloud link). The gym's own electrician fits the lock and relay.
"""
import time
from datetime import datetime, timedelta
from urllib.parse import quote as url_quote

import pandas as pd
import requests
import streamlit as st

import gympulse_workspaces as gw

SQL_HINT = "Door access needs a one-time setup: run sql/phase45_door_access.sql in Supabase."


def device_key(supabase, gym_id):
    try:
        row = supabase.table("gyms").select("device_key").eq("id", gym_id).limit(1).execute().data or []
        return (row[0].get("device_key") if row else "") or ""
    except Exception:
        return ""


def config(supabase, gym_id):
    """{enabled, grace_days, opener_url}, or None when phase 45 hasn't been run."""
    try:
        rows = supabase.table("door_config").select("*").eq("gym_id", gym_id).limit(1).execute().data or []
    except Exception:
        return None
    r = rows[0] if rows else {}
    return {"enabled": r.get("enabled", True) is not False, "grace_days": int(r.get("grace_days") or 0),
            "opener_url": r.get("opener_url") or "", "renew_message": r.get("renew_message", True) is not False,
            # door rules (sql/phase58_door_rules.sql)
            "rules_on": bool(r.get("rules_on")), "trial_until": r.get("trial_until"),
            "owes_warn_from": float(r.get("owes_warn_from") if r.get("owes_warn_from") is not None else 1),
            "owes_stop_from": (float(r["owes_stop_from"]) if r.get("owes_stop_from") is not None else None),
            "waiver_rule": r.get("waiver_rule") or "warn", "cancelled_rule": r.get("cancelled_rule") or "stop",
            "has_rules": "rules_on" in r or not r,
            "live_qr_only": bool(r.get("live_qr_only"))}


def screen_url(key):
    return f"{gw.APP_URL}/?door={key}"


def controller_url(key):
    try:
        base = str(st.secrets["SUPABASE_URL"]).rstrip("/")
    except Exception:
        base = "https://YOUR-PROJECT.supabase.co"
    return f"{base}/functions/v1/door-access?key={key}&code=MEMBERCODE"


def open_door(url):
    """Call the gym's door opener link (https only). Returns True when it answered."""
    if not url or not url.lower().startswith("https://"):
        return False
    try:
        return requests.get(url, timeout=4).status_code < 400
    except Exception:
        return False


# ------------------------------------------------------------------ the door screen (tablet at the entrance)
DOOR_CSS = """<style>
html body .stApp { background: #0A0F1E !important; }
.door-wrap { max-width: 720px; margin: 0 auto; text-align: center; }
.door-gym { color: #93A1B8; font-size: 18px; margin: 8px 0 22px; }
.door-card { border-radius: 8px; padding: 44px 24px; margin: 18px 0; }
.door-card.ok { background: #B7F34A; color: #0A0F1E; }
.door-card.no { background: #E5484D; color: #FFFFFF; }
.door-card.idle { border: 1px solid rgba(255,255,255,0.14); color: #F4F7FB; }
.door-big { font-size: 44px; font-weight: 600; letter-spacing: -0.02em; line-height: 1.1; }
.door-sub { font-size: 20px; margin-top: 10px; }
html body .stApp [data-testid="stForm"] { max-width: 720px; margin: 0 auto; border: 0 !important; padding: 0 !important; }
html body .stApp [data-testid="InputInstructions"] { display: none !important; }
</style>"""


def _focus_input():
    import streamlit.components.v1 as components
    components.html("""<script>
      const f = () => { const i = window.parent.document.querySelector('input[aria-label="Membership card / key-fob credential"]');
                        if (i && window.parent.document.activeElement !== i) i.focus(); };
      f(); setInterval(f, 1500);
    </script>""", height=0)


def render_screen(supabase, key):
    """Full-screen credential reader for compatible membership card and key-fob readers."""
    st.markdown(DOOR_CSS, unsafe_allow_html=True)
    gym = ""
    try:
        r = supabase.rpc("door_gym_name", {"p_device_key": key}).execute().data
        gym = r if isinstance(r, str) else ""
    except Exception:
        gym = ""
    gw._md(f'<div class="door-wrap"><div class="door-gym">{gw._esc(gym or "Door")} · present your membership card or key fob</div></div>')
    last = st.session_state.get("door_last")
    if last and time.time() - last["t"] > 6:
        last = None
    if last:
        if last.get("error"):
            card = ('no', "This door screen isn't set up", "Ask the gym to open the door screen link again.")
        elif last["allow"]:
            first = (last.get("name") or "").split(" ")[0]
            until = f' · until {pd.Timestamp(last["until"]):%d %b %Y}' if last.get("until") else ""
            card = ("ok", f"Welcome{', ' + gw._esc(first) if first else ''}", f"Come in{until}")
        else:
            card = ("no", "Please see the front desk", gw._esc(last.get("reason") or "Not allowed in"))
    else:
        card = ("idle", "Ready", "Present your membership card or key fob to the reader")
    gw._md(f'<div class="door-wrap"><div class="door-card {card[0]}"><div class="door-big">{card[1]}</div>'
           f'<div class="door-sub">{card[2]}</div></div></div>')
    with st.form("door_form", clear_on_submit=True, border=False):
        code = st.text_input("Membership card / key-fob credential", placeholder="Present membership card or key fob",
                             label_visibility="collapsed")
        go = st.form_submit_button("Verify credential", use_container_width=True)
    _focus_input()
    if go and code.strip():
        try:
            res = supabase.rpc("door_check", {"p_device_key": key, "p_code": code.strip(),
                                              "p_door": "Door screen"}).execute().data or {}
        except Exception:
            res = {"ok": False, "error": "unavailable"}
        if res.get("ok") and res.get("allow") and res.get("opener"):
            open_door(res["opener"])
        st.session_state["door_last"] = {"t": time.time(), "allow": bool(res.get("allow")),
                                         "name": res.get("name"), "until": res.get("until"),
                                         "reason": res.get("reason"), "error": not res.get("ok")}
        st.rerun()
    if last:                                   # back to "Ready" a few seconds after each scan
        @st.fragment(run_every=2)
        def _reset():
            prev = st.session_state.get("door_last")
            if prev and time.time() - prev["t"] > 6:
                st.session_state.pop("door_last", None)
                st.rerun(scope="app")
        _reset()


# ------------------------------------------------------------------ owner settings
def render_settings(supabase, gym_id):
    cfg = config(supabase, gym_id)
    st.markdown("**Door access**")
    if cfg is None:
        st.info(SQL_HINT)
        return
    key = device_key(supabase, gym_id)
    st.caption("Let members with an active membership through the door and stop everyone else, with the reason. "
               "Each entry also counts as a check-in. You need a reader at the door, and an electric lock with a "
               "relay fitted by your electrician if you want the door to open by itself.")
    c1, c2 = st.columns(2)
    enabled = c1.toggle("Door access on", value=cfg["enabled"], key="door_on",
                        help="Off: devices and the door screen only record visits, and nobody is stopped.")
    grace = c2.number_input("Grace days after a plan ends", 0, 30, cfg["grace_days"], key="door_grace",
                            help="Members whose plan ended up to this many days ago still get in. 0 means none.")
    opener = st.text_input("Door opener link (optional)", value=cfg["opener_url"], key="door_opener",
                           placeholder="https://… the link that releases your lock",
                           help="When a member is let in, GymPulse calls this link to open the door. Smart relays "
                                "(for example Shelly) give you one in their app. Must start with https://.")
    live_only = st.toggle("Only accept the live code from the member app (no screenshots)",
                          value=cfg.get("live_qr_only", False), key="door_live_only",
                          help="The member app's live door credential changes every 30 seconds. With this on, saved or printed "
                               "codes are refused at the connected QR Door Station; cards, fobs, face and finger "
                               "still work. Hikvision terminals use face, finger and card, so they're not affected.")
    renew = st.toggle("Send the renewal message to members stopped because their plan expired",
                      value=cfg["renew_message"], key="door_renew",
                      help="Within about 10 minutes, by WhatsApp and/or email (as set in Grow → Automatic "
                           "messages), with their pay link. Once a day at most.")
    rules = _rules_controls(cfg)
    if st.button("Save door settings", type="primary", key="door_save"):
        if opener.strip() and not opener.strip().lower().startswith("https://"):
            st.error("The door opener link must start with https://.")
        elif rules and rules.get("owes_stop_from") is not None and rules["owes_stop_from"] < rules["owes_warn_from"]:
            st.error("The stop amount must be the same as or more than the warn amount.")
        else:
            row = {"gym_id": gym_id, "enabled": bool(enabled), "grace_days": int(grace),
                   "opener_url": opener.strip() or None, "renew_message": bool(renew),
                   "live_qr_only": bool(live_only),
                   "updated_at": datetime.utcnow().isoformat() + "Z"}
            if rules:
                row.update(rules)
            try:
                supabase.table("door_config").upsert(row, on_conflict="gym_id").execute()
                st.success("Door settings saved." + (" Door rules are in their trial week: they only warn for "
                                                     "7 days." if rules and rules.get("trial_until") and
                                                     not cfg["rules_on"] else ""))
            except Exception:
                st.error("Couldn't save. Run sql/phase58_door_rules.sql in Supabase for door rules.")
    if cfg["opener_url"] and st.button("Test the door opener", key="door_test_btn"):
        st.success("The door opener answered.") if open_door(cfg["opener_url"]) else \
            st.error("The door opener didn't answer. Check the link and that the relay is online.")

    if key:
        st.markdown("**Door screen**")
        st.caption("Open this link on a door-side device connected to a compatible membership-card or key-fob reader. "
                   "Keep it private: anyone with it can submit a door credential.")
        st.code(screen_url(key), language="text")
        with st.expander("For door controllers that call a web address"):
            st.caption("Set the controller to call this address with the member's code. It answers with "
                       '{"allow": true or false, "reason": …}. Add &format=text to get just OPEN or DENY.')
            st.code(controller_url(key), language="text")

    with st.expander("Which door hardware?"):
        st.markdown(
            "- **Backup credential:** a membership card or key fob linked to the member. Compatible readers can submit "
            "the credential to the door screen.\n"
            "- **Fingerprint or face:** a Hikvision face terminal is connected, and it works without internet (see "
            "Hikvision terminals below). For other brands, tell us the exact model before you buy.\n"
            "- **Leaving:** name a reader \"Exit\" and it always opens, for fire safety, and records who left.")
    if key:
        _render_hikvision(supabase, gym_id, key)
    _render_consent(supabase, gym_id)
    _render_cards(supabase, gym_id)
    _render_log(supabase, gym_id)


BRIDGE_DIR = __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)),
                                       "door_bridge")


def public_key():
    """GymPulse's public (anon) Supabase key, for the bridge's "Open door and check in" polling. Never a
    service key: anything else returns ""."""
    import base64
    import json
    try:
        k = str(st.secrets["SUPABASE_KEY"])
    except Exception:
        return ""
    if k.startswith("sb_publishable_"):
        return k
    try:
        part = k.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except Exception:
        return ""
    return k if claims.get("role") == "anon" else ""


def bridge_config(key):
    import json
    link = controller_url(key).split("&code=")[0]
    return json.dumps({"gympulse_link": link, "mode": "remote", "sync_minutes": 3, "listen_port": 8099,
                       "terminals": [{"ip": "192.168.1.64", "user": "admin", "password": "TERMINAL PASSWORD",
                                      "door": "Main door"}],
                       "staff": [{"name": "Front desk", "pin": "CHOOSE A PIN"}],
                       "public_key": public_key()}, indent=2)


def _render_hikvision(supabase, gym_id, key):
    """Owner-facing Hikvision device setup. Device credentials remain on the gym's local bridge."""
    import os
    st.markdown("### Hikvision device management")
    st.caption("Register each terminal and its entrance here. The local bridge connects the terminal to GymPulse AI.")
    cfg_rows = []
    try:
        cfg_rows = (supabase.table("door_config")
                    .select("hikvision_devices, bridge_seen_at, hikvision_offline_policy, hikvision_unlock_seconds")
                    .eq("gym_id", gym_id).limit(1).execute().data or [])
        saved = (cfg_rows[0].get("hikvision_devices") or []) if cfg_rows else []
        bridge_seen = (cfg_rows[0].get("bridge_seen_at") if cfg_rows else None)
    except Exception:
        saved, bridge_seen = [], None
        st.warning("Device management needs one database update. Run sql/phase77_hikvision_devices.sql in Supabase, then refresh this page.")

    saved_offline = (cfg_rows[0].get("hikvision_offline_policy") or "deny") if cfg_rows else "deny"
    saved_unlock = int((cfg_rows[0].get("hikvision_unlock_seconds") or 3) if cfg_rows else 3)
    with st.container(border=True):
        st.markdown("**Add a Hikvision terminal**")
        with st.form("hikvision_add_device", clear_on_submit=True):
            c1, c2 = st.columns(2)
            name = c1.text_input("Device name", placeholder="Main entrance terminal")
            entrance = c2.text_input("Entrance / door", placeholder="Main door")
            c3, c4 = st.columns(2)
            ip = c3.text_input("Terminal local IP address", placeholder="192.168.1.64")
            branch = c4.text_input("Gym branch", placeholder="Main branch")
            add = st.form_submit_button("Add device", type="primary", use_container_width=True)
        if add:
            import ipaddress
            try:
                parsed_ip = str(ipaddress.ip_address(ip.strip()))
                if not name.strip() or not entrance.strip():
                    st.error("Enter a device name and entrance.")
                elif any(str(x.get("ip")) == parsed_ip for x in saved):
                    st.error("A terminal with that IP address is already registered.")
                elif len(saved) >= 20:
                    st.error("You can register up to 20 terminals.")
                else:
                    saved.append({"id": __import__("uuid").uuid4().hex[:12], "name": name.strip()[:80],
                                  "door": entrance.strip()[:60], "ip": parsed_ip,
                                  "branch": branch.strip()[:80] or "Main branch"})
                    supabase.table("door_config").upsert(
                        {"gym_id": gym_id, "hikvision_devices": saved}, on_conflict="gym_id").execute()
                    st.success("Terminal added. Download the updated bridge config below.")
                    st.rerun()
            except ValueError:
                st.error("Enter a valid local IP address, such as 192.168.1.64.")
            except Exception as exc:
                st.error(f"Couldn't save the device: {exc}")

    st.markdown("**Registered devices**")
    if not saved:
        st.info("No Hikvision terminals registered yet. Add the first terminal above.")
    for idx, device in enumerate(saved):
        with st.container(border=True):
            left, mid, right = st.columns([2.2, 1.2, 1])
            left.markdown(f"**{device.get('name') or 'Hikvision terminal'}**")
            left.caption(f"{device.get('branch') or 'Main branch'} · {device.get('door') or 'Entrance'} · {device.get('ip')}")
            mid.markdown("**Awaiting bridge**")
            mid.caption("Device-level heartbeat is not yet available.")
            if right.button("Remove", key=f"hikvision_remove_{device.get('id', idx)}"):
                saved.pop(idx)
                try:
                    supabase.table("door_config").upsert(
                        {"gym_id": gym_id, "hikvision_devices": saved}, on_conflict="gym_id").execute()
                    st.rerun()
                except Exception as exc:
                    st.error(f"Couldn't remove device: {exc}")

    st.markdown("**Bridge connection**")
    if bridge_seen:
        try:
            age = (datetime.utcnow() - pd.Timestamp(bridge_seen).to_pydatetime().replace(tzinfo=None)).total_seconds()
            st.success("Gym bridge recently contacted GymPulse AI." if age < 180 else
                       "Bridge has not checked in recently.")
            st.caption(f"Last bridge contact: {pd.Timestamp(bridge_seen):%d %b %Y, %H:%M UTC}")
        except Exception:
            st.caption(f"Last bridge contact recorded: {bridge_seen}")
    else:
        st.info("No bridge heartbeat received yet. The bridge status will appear after the local bridge connects.")

    st.markdown("**Access policy**")
    p1, p2 = st.columns(2)
    offline = p1.selectbox("When GymPulse AI is unreachable",
                           ["deny", "allow"], index=["deny", "allow"].index(saved_offline) if saved_offline in ["deny", "allow"] else 0,
                           format_func=lambda x: "Deny entry (recommended)" if x == "deny" else "Use locally cached permissions",
                           key="hikvision_offline_policy")
    unlock = p2.selectbox("Requested door unlock duration", [2, 3], index=0 if saved_unlock == 2 else 1,
                          format_func=lambda x: f"{x} seconds", key="hikvision_unlock_duration")
    if st.button("Save device access settings", type="primary", key="hikvision_save_policy"):
        try:
            supabase.table("door_config").upsert(
                {"gym_id": gym_id, "hikvision_offline_policy": offline,
                 "hikvision_unlock_seconds": int(unlock)}, on_conflict="gym_id").execute()
            st.success("Access settings saved. The local bridge config must be downloaded again if its settings changed.")
        except Exception as exc:
            st.error(f"Couldn't save access settings: {exc}")

    st.markdown("**Download local bridge package**")
    st.caption("The requested unlock duration is a commissioning setting for the installer to apply on the terminal; this screen does not remotely change relay timing. The terminal admin username and password stay in the private config file on the gym computer.")
    c1, c2, c3 = st.columns(3)
    try:
        code = open(os.path.join(BRIDGE_DIR, "gympulse_hikvision_bridge.py"), encoding="utf-8").read()
        guide = open(os.path.join(BRIDGE_DIR, "README.md"), encoding="utf-8").read()
    except OSError:
        code, guide = "", ""
    terminals = [{"ip": x["ip"], "user": "admin", "password": "ENTER_TERMINAL_PASSWORD_LOCALLY",
                  "door": x.get("door") or x.get("name") or "Main door"} for x in saved]
    cfg_text = bridge_config(key)
    try:
        import json
        cfg_obj = json.loads(cfg_text)
        cfg_obj["terminals"] = terminals or cfg_obj.get("terminals", [])
        cfg_obj["when_offline"] = offline
        cfg_obj["unlock_seconds"] = int(unlock)
        cfg_text = json.dumps(cfg_obj, indent=2)
    except Exception:
        pass
    c1.download_button("Bridge program", code, "gympulse_hikvision_bridge.py", "text/x-python",
                       use_container_width=True, disabled=not code, key="door_dl_bridge_v2")
    c2.download_button("Bridge config", cfg_text, "bridge_config.json", "application/json",
                       use_container_width=True, key="door_dl_cfg_v2")
    c3.download_button("Setup guide", guide, "GymPulse_Hikvision_Setup.md", "text/markdown",
                       use_container_width=True, disabled=not guide, key="door_dl_guide_v2")
    with st.expander("Commissioning checklist"):
        st.markdown("- [ ] Installer confirms terminal model, firmware and fingerprint module.\n"
                    "- [ ] Electric lock, exit button, door contact and emergency release are tested.\n"
                    "- [ ] Terminal can send authentication events to the local bridge.\n"
                    "- [ ] Remote allow/deny round-trip is tested with an active and an expired member.\n"
                    "- [ ] Offline policy is approved by the gym owner and tested.\n"
                    "- [ ] Face/fingerprint enrolment is completed only after member consent.")
    st.caption("Bluetooth phone credentials are not yet available in this setup. They require Hikvision's third-party SDK/API and a real-device validation.")


# ------------------------------------------------------------------ face or fingerprint: consent first
CONSENT_TEXT = ("You can use your face or fingerprint to open the gym door instead of a membership card or key fob. "
                "Your face or fingerprint is stored only on the gym's door terminal, not in GymPulse AI, and "
                "is used only to let you in. You can withdraw at any time, and the gym will delete it from "
                "the terminal. You can always use your linked membership card or key fob instead.")


def consent_state(m):
    """'agreed', 'withdrawn' or 'none' for a member row."""
    agreed, withdrawn = m.get("biometric_consent_at"), m.get("biometric_withdrawn_at")
    if agreed and (not withdrawn or str(withdrawn) < str(agreed)):
        return "agreed"
    return "withdrawn" if withdrawn else "none"


def set_consent(client, member_id, agree):
    now = datetime.utcnow().isoformat() + "Z"
    client.table("members").update({"biometric_consent_at": now, "biometric_withdrawn_at": None} if agree
                                   else {"biometric_withdrawn_at": now}).eq("id", member_id).execute()


def render_member_consent(sc, m):
    """In the member app: agree to (or withdraw from) face or fingerprint at the door."""
    state = consent_state(m)
    with st.expander("Face or fingerprint at the door", icon=":material/fingerprint:"):
        st.write(CONSENT_TEXT)
        try:
            if state == "agreed":
                st.caption("You agreed. Ask the front desk to add your face or fingerprint to the door.")
                if st.button("Withdraw my consent", key="mp2_bio_no", use_container_width=True):
                    set_consent(sc, m["id"], False)
                    st.success("Done. The gym will delete your face or fingerprint from the door.")
            elif st.button("I agree", key="mp2_bio_yes", type="primary", use_container_width=True):
                set_consent(sc, m["id"], True)
                st.success("Thanks. Ask the front desk to add your face or fingerprint to the door.")
        except Exception:
            st.caption("This isn't set up for your gym yet. Ask the front desk.")


def _render_consent(supabase, gym_id):
    with st.expander("Face and fingerprint consent"):
        st.caption("Under the Nigeria Data Protection Act, a face or fingerprint is sensitive data. Only add "
                   "members who agreed. They agree in their member app, or you record it here after reading "
                   "them this:")
        st.info(CONSENT_TEXT)
        members, _ = gw.fetch_members(supabase, gym_id, archived=False, include_photo=False)
        try:
            rows = (supabase.table("members").select("id, full_name, biometric_consent_at, biometric_withdrawn_at")
                    .eq("gym_id", gym_id).or_("biometric_consent_at.not.is.null,biometric_withdrawn_at.not.is.null")
                    .limit(2000).execute().data or [])
        except Exception:
            st.caption(SQL_HINT)
            return
        agreed = [r for r in rows if consent_state(r) == "agreed"]
        withdrawn = [r for r in rows if consent_state(r) == "withdrawn"]
        st.markdown(f"**{len(agreed)} agreed**: add only these members to the terminal.")
        if agreed:
            gw.table([{"Member": r["full_name"], "Agreed": f'{pd.Timestamp(r["biometric_consent_at"]):%d %b %Y}'}
                      for r in agreed])
        if withdrawn:
            st.markdown(f"**{len(withdrawn)} withdrew**: delete their face or fingerprint from the terminal.")
            gw.table([{"Member": r["full_name"], "Withdrew": f'{pd.Timestamp(r["biometric_withdrawn_at"]):%d %b %Y}'}
                      for r in withdrawn])
        if not members.empty:
            names = dict(zip(members["id"], members["full_name"]))
            mid = st.selectbox("Record consent given in person", list(names), index=None,
                               format_func=lambda i: names.get(i, ""), placeholder="Choose a member",
                               key="door_bio_member")
            ok = st.checkbox("I read them the text above and they agreed", key="door_bio_ok")
            c1, c2 = st.columns(2)
            if c1.button("Save consent", key="door_bio_save", disabled=not (mid and ok), use_container_width=True):
                set_consent(supabase, mid, True)
                st.success(f"Consent saved for {names.get(mid)}.")
            if c2.button("Record withdrawal", key="door_bio_withdraw", disabled=not mid, use_container_width=True):
                set_consent(supabase, mid, False)
                st.success(f"Withdrawal saved for {names.get(mid)}. Delete them from the terminal.")


def _render_cards(supabase, gym_id):
    with st.expander("Give a member a card or key fob"):
        st.caption("Link a membership card or key fob to this member. Scan the credential with a compatible "
                   "reader into the box below.")
        members, _ = gw.fetch_members(supabase, gym_id, archived=False, include_photo=False)
        if members.empty:
            st.info("Add members first.")
            return
        names = dict(zip(members["id"], members["full_name"]))
        mid = st.selectbox("Member", list(names), format_func=lambda i: names.get(i, ""), index=None,
                           placeholder="Choose a member", key="door_card_member")
        card = st.text_input("Card or fob number", key="door_card_no", placeholder="Scan the card here")
        if st.button("Link card", key="door_card_save") and mid and card.strip():
            try:
                supabase.table("members").update({"door_card": card.strip()[:40]}).eq("id", mid).execute()
                st.success(f"Card linked to {names.get(mid, 'the member')}.")
            except Exception:
                st.error("Couldn't link the card. " + SQL_HINT)


RULE_WORDS = {"off": "Off", "warn": "Warn", "stop": "Stop"}


def _rules_controls(cfg):
    """Owner → Door: the gym's own door rules. Returns the columns to save, or None (SQL not run)."""
    if not cfg.get("has_rules"):
        st.caption("Door rules need a one-time database update: run sql/phase58_door_rules.sql in Supabase.")
        return None
    st.markdown("**Door rules**")
    st.caption("Plan ended (after your grace days) and frozen plans always stop at the door. These rules are "
               "yours to choose. Warn lets the member in and tells the front desk; Stop keeps the door shut, "
               "even when the internet is down, because the door terminal itself holds the list.")
    on = st.toggle("Use door rules", value=cfg["rules_on"], key="door_rules_on")
    out = {"rules_on": bool(on)}
    if not on:
        return out
    trial = cfg.get("trial_until")
    today = gw.today_local()
    in_trial = bool(trial) and str(trial) >= today.isoformat()
    if not cfg["rules_on"]:
        if st.checkbox("Start with a trial week (rules only warn for 7 days, so you see who would be stopped)",
                       value=True, key="door_rules_trial"):
            out["trial_until"] = (today + timedelta(days=6)).isoformat()
        else:
            out["trial_until"] = None
    elif in_trial:
        st.info(f"Trial week until {pd.Timestamp(trial):%-d %B}: rules warn but don't stop yet.")
        if st.button("End the trial now", key="door_rules_end_trial", type="tertiary"):
            out["trial_until"] = None
    st.markdown("Money owed")
    c1, c2 = st.columns(2)
    warn = c1.number_input("Warn when they owe at least (₦)", min_value=0, step=1000,
                           value=int(cfg["owes_warn_from"] or 1), key="door_owes_warn",
                           help="They get in, and the front desk sees how much they owe.")
    never = c2.checkbox("Never stop for money owed", value=cfg["owes_stop_from"] is None, key="door_owes_never")
    stop = None if never else c2.number_input("Stop when they owe at least (₦)", min_value=0, step=1000,
                                              value=int(cfg["owes_stop_from"] or 10000), key="door_owes_stop",
                                              help="The door stays shut until they pay or staff let them in.")
    out.update({"owes_warn_from": float(max(warn, 1)), "owes_stop_from": (float(stop) if stop is not None else None)})
    c3, c4 = st.columns(2)
    out["waiver_rule"] = c3.segmented_control("Agreement not signed", list(RULE_WORDS), format_func=RULE_WORDS.get,
                                              default=cfg["waiver_rule"], key="door_waiver_rule") or cfg["waiver_rule"]
    out["cancelled_rule"] = c4.segmented_control("Cancelled (last day passed)", list(RULE_WORDS),
                                                 format_func=RULE_WORDS.get, default=cfg["cancelled_rule"],
                                                 key="door_cancel_rule") or cfg["cancelled_rule"]
    st.caption("Staff are never stopped. When someone pays (QR, transfer or cash recorded here), the door lets them "
               "in again within about 3 minutes. Until then, staff tap Let in.")
    return out


def _pay_link(supabase, gym_id, member_id, reason):
    """The link a stopped member needs: their own renewal page, or the counter's Pay balance page."""
    try:
        import gympulse_memberpay as gmp
        import gympulse_shopqr as gsq
        if str(reason).startswith("Owes"):
            code = (supabase.table("gyms").select("join_code").eq("id", gym_id).limit(1).execute().data
                    or [{}])[0].get("join_code")
            return gsq.shop_link(code, "balance") if code else ""
        if member_id and gmp.gym_account(gmp._service(), gym_id):
            return gmp.pay_url(member_id)
        return ""
    except Exception:
        return ""


def render_door_alerts(supabase, gym_id):
    """Check-in page: members warned or stopped at the door in the last 30 minutes, for the front desk.
    Refreshes by itself every 10 seconds; shows nothing when there's nothing to act on."""
    @st.fragment(run_every=10)
    def _alerts():
        since = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(minutes=30)).isoformat()
        try:
            rows = (supabase.table("door_events").select("id, member_id, allowed, reason, at, flag")
                    .eq("gym_id", gym_id).not_.is_("flag", "null").gte("at", since).order("at", desc=True)
                    .limit(30).execute().data or [])
        except Exception:
            return
        seen, latest = set(), []
        for r in rows:                                   # one line per person, their latest try
            k = r.get("member_id") or r["id"]
            if k not in seen:
                seen.add(k)
                latest.append(r)
        if not latest:
            return
        ids = [r["member_id"] for r in latest if r.get("member_id")]
        try:
            info = {m["id"]: m for m in (supabase.table("members").select("id, full_name, phone")
                                         .in_("id", ids).execute().data or [])} if ids else {}
        except Exception:
            info = {}
        online = bridge_online(supabase, gym_id)
        with st.container(border=True, key="door_alerts"):
            st.markdown(f"**At the door now ({len(latest)})**")
            for r in latest:
                m = info.get(r.get("member_id")) or {}
                name = gw._text(m.get("full_name"), "Unknown card or face")
                when = f'{pd.Timestamp(r["at"]).tz_convert(gw.APP_TZ):%H:%M}'
                stopped = r.get("flag") == "stop" and not r.get("allowed")
                a, b, c = st.columns([3.2, 1.2, 1.4], vertical_alignment="center")
                a.markdown(f"**{gw._esc(name)}** {'stopped' if stopped else 'let in'} at {when}  \n"
                           f"<small>{gw._esc(r.get('reason') or '')}</small>", unsafe_allow_html=True)
                if stopped and m and online and b.button("Let in", key=f"door_al_in_{r['id']}",
                                                         use_container_width=True):
                    ok, msg = let_in(supabase, gym_id, m["id"], name)
                    (st.success if ok else st.error)(msg)
                link = _pay_link(supabase, gym_id, m.get("id"), r.get("reason")) if m else ""
                digits = gw.whatsapp_digits(m.get("phone")) if m else ""
                if link and digits and len(digits) >= 10:
                    first = name.split(" ")[0]
                    text = (f"Hi {first}, you can sort this out in a minute here: {link}" if stopped else
                            f"Hi {first}, a quick note from the front desk: {r.get('reason')}. You can pay here: {link}")
                    c.link_button("Send pay link", f"https://wa.me/{digits}?text={url_quote(text)}",
                                  use_container_width=True)
            if not online and any(r.get("flag") == "stop" for r in latest):
                st.caption("Let in appears when the door bridge is connected. Staff can also use the Open-door page.")
    _alerts()


def render_offline_cash(supabase, gym_id):
    """Check-in page: cash staff noted on the door box's phone page while the internet was down. A signed-in
    person confirms each one as a renewal or a balance payment, so money is never recorded without a check."""
    try:
        rows = (supabase.table("offline_cash").select("*").eq("gym_id", gym_id).eq("status", "pending")
                .order("taken_at").limit(30).execute().data or [])
    except Exception:
        return
    if not rows:
        return
    ids = [r["member_id"] for r in rows if r.get("member_id")]
    try:
        info = {m["id"]: m for m in (supabase.table("members").select("id, full_name, membership_end, balance_owed")
                                     .in_("id", ids).execute().data or [])} if ids else {}
    except Exception:
        info = {}
    with st.container(border=True, key="offline_cash"):
        st.markdown(f"**Cash taken while the internet was down ({len(rows)})**")
        st.caption("Noted on the door box's staff page. Confirm what each payment was for.")
        for r in rows:
            m = info.get(r.get("member_id")) or {}
            name = gw._text(m.get("full_name"), f"Code {r.get('code')}")
            when = f'{pd.Timestamp(r["taken_at"]).tz_convert(gw.APP_TZ):%a %-d %b, %H:%M}'
            amt = float(r["amount"])
            owed = float(m.get("balance_owed") or 0)
            a, b, c, d = st.columns([2.6, 1.2, 1.2, 1], vertical_alignment="center")
            a.markdown(f"**₦{amt:,.0f}** from **{gw._esc(name)}**  \n<small>{when}, taken by "
                       f"{gw._esc(r.get('taken_by') or 'staff')}</small>", unsafe_allow_html=True)
            done = None
            if m and b.button("Renewal", key=f"oc_ren_{r['id']}", use_container_width=True):
                import gympulse_revenue as grev
                act = (supabase.table("member_activity").select("membership_type").eq("member_id", m["id"])
                       .limit(1).execute().data or [{}])[0]
                plan = gw.plan_name(act.get("membership_type"))
                end = pd.to_datetime(m.get("membership_end"), errors="coerce")
                end = None if pd.isna(end) else end.date()
                start = end if end and end >= gw.today_local() else gw.today_local()
                grev.record_payment(supabase, gym_id, m["id"], name, amt, plan, start, method="Cash",
                                    current_end=end, act=True, note="Cash taken while offline")
                done = "renewal"
            if m and c.button("Balance" if owed else "Balance (owes ₦0)", key=f"oc_bal_{r['id']}",
                              use_container_width=True, disabled=owed <= 0):
                supabase.table("members").update({"balance_owed": max(0.0, owed - amt)}).eq("id", m["id"]).execute()
                try:
                    supabase.table("payments").insert({"gym_id": gym_id, "member_id": m["id"], "amount": amt,
                                                       "paid_on": gw.today_local().isoformat(), "kind": "other",
                                                       "method": "Cash", "note": "Balance payment"}).execute()
                except Exception:
                    pass
                done = "balance"
            if d.button("Not a payment", key=f"oc_no_{r['id']}", type="tertiary", use_container_width=True):
                done = "dismissed"
            if done:
                supabase.table("offline_cash").update({
                    "status": "dismissed" if done == "dismissed" else "confirmed", "confirmed_as": done,
                    "confirmed_by": _who(), "confirmed_at": datetime.utcnow().isoformat() + "Z"}).eq("id", r["id"]).execute()
                gw.bump_data_version()
                st.rerun()


def _render_log(supabase, gym_id):
    st.markdown("**At the door today**")
    try:
        since = pd.Timestamp(gw.today_local()).tz_localize(gw.APP_TZ).tz_convert("UTC").isoformat()
        rows = (supabase.table("door_events").select("member_id, allowed, reason, at, flag").eq("gym_id", gym_id)
                .gte("at", since).order("at", desc=True).limit(200).execute().data or [])
    except Exception:
        rows = []
    if not rows:
        st.caption("No one at the door yet today.")
        return
    members, _ = gw.fetch_members(supabase, gym_id, archived=None, include_photo=False)
    names = dict(zip(members["id"], members["full_name"])) if not members.empty else {}
    def kind(r):
        reason = str(r.get("reason") or "")
        if reason == "Left the gym":
            return "Left"
        if reason.startswith("Opened by staff"):
            return "Opened by staff"
        if r["allowed"]:
            return "Let in, warned" if r.get("flag") == "warn" else "Let in"
        return "Stopped"

    kinds = [kind(r) for r in rows]
    counts = [f"{kinds.count(k)} {k.lower()}" for k in ("Let in", "Let in, warned", "Stopped", "Left",
                                                         "Opened by staff")
              if kinds.count(k) or k in ("Let in", "Stopped")]
    st.caption(", ".join(counts))
    gw.table([{"Time": f'{pd.Timestamp(r["at"]).tz_convert(gw.APP_TZ):%H:%M}',
               "Member": ("Staff" if k == "Opened by staff" else names.get(r.get("member_id"), "Unknown code")),
               "Result": k,
               "Reason": (str(r["reason"]).replace("Opened by staff: ", "") if k == "Opened by staff"
                          else r["reason"])} for r, k in list(zip(rows, kinds))[:50]])


# ------------------------------------------------------------------ the member's door pass (any phone)
def live_code(member_id, key, at=None):
    """The member app's door code: changes every 30 seconds and is signed with the gym's secret door key, so a
    screenshot stops working within a minute. Checked by door_check (sql/phase60_live_code.sql)."""
    import hashlib
    import hmac
    mem = gw.member_code(member_id)
    win = f"{int((at if at is not None else time.time()) // 30):08d}"
    sig = hmac.new(str(key).encode(), (mem + win).encode(), hashlib.sha256).hexdigest()[:6].upper()
    return f"L{mem}{win}{sig}"


# ------------------------------------------------------------------ "Open door and check in" (staff, member profile)
def bridge_online(supabase, gym_id):
    """True when the gym's door bridge asked for door taps in the last 2 minutes."""
    def fetch():
        try:
            rows = (supabase.table("door_config").select("bridge_seen_at").eq("gym_id", gym_id).limit(1)
                    .execute().data or [])
        except Exception:
            return None
        return rows[0].get("bridge_seen_at") if rows else None
    seen = gw._cached(f"door_bridge_seen_{gym_id}", fetch, ttl=30)
    if not seen:
        return False
    return pd.Timestamp.now(tz="UTC") - pd.Timestamp(seen) < pd.Timedelta(minutes=2)


def _who():
    import gympulse_team as gteam
    if gteam.is_staff():
        return gteam.staff_name()
    prof = st.session_state.get("user_profile") or {}
    return gw._text(prof.get("full_name"), "Owner")


def let_in(supabase, gym_id, member_id, name):
    """Ask the gym's door to open for this member and check them in. Returns (ok, message)."""
    import time
    first = (name or "").split(" ")[0] or "The member"
    try:
        row = (supabase.table("door_commands").insert({"gym_id": gym_id, "member_id": member_id,
                                                        "door": "Main door", "requested_by": _who()})
               .execute().data or [{}])[0]
    except Exception as error:
        return False, f"Could not reach the door: {error}"
    cid = row.get("id")
    for _ in range(16):                                   # about 8 seconds
        time.sleep(0.5)
        try:
            r = (supabase.table("door_commands").select("done_at, ok").eq("id", cid).limit(1).execute().data
                 or [{}])[0]
        except Exception:
            continue
        if r.get("done_at"):
            gw.bump_data_version()
            if r.get("ok"):
                return True, f"Door open. {first} is checked in."
            return False, ("The gym computer got it, but the door terminal didn't answer. Check the terminal has "
                           "power, or use the exit button.")
    return False, ("The gym computer didn't answer, so the door stayed shut. Check it's on and the bridge is "
                   "running. Staff can still open the door from the phone page on the gym's Wi-Fi.")


def render_let_in(supabase, gym_id, member_id, name, archived=False):
    """The staff button on a member's profile. Shown only when the gym's door bridge is connected."""
    if archived or not bridge_online(supabase, gym_id):
        return
    if st.button("Open door and check in", key=f"door_let_in_{member_id}", type="primary",
                 icon=":material/door_open:"):
        with st.spinner("Opening the door…"):
            ok, msg = let_in(supabase, gym_id, member_id, name)
        if not ok:
            st.error(msg)
            return
        st.session_state["profile_flash"] = msg
        st.rerun()
