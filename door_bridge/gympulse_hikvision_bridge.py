#!/usr/bin/env python3
"""GymPulse AI door bridge for Hikvision access terminals.

Runs on any always-on computer inside the gym (mini PC, front-desk laptop), on the same network as the
Hikvision terminals. Python 3.8+ only, nothing to install.

Two ways of working ("mode" in bridge_config.json):

  "sync" (terminal-cached membership dates; not live GymPulse authorisation)
    Every few minutes the bridge downloads each member's paid-until date from GymPulse AI and writes it onto
    the terminal, adding new members by name and member code. The terminal then decides by itself: paid
    members open the door, expired ones are refused, with or without internet. Staff only scan the member's
    face, finger or card on the terminal once. Every entry is sent back to GymPulse AI as a check-in; entries
    made while the internet was down are kept in pending_events.json and sent when it's back.

  "remote" (recommended for GymPulse-controlled access; needs internet)
    The terminal sends each authentication event to the bridge using Remote Verification. The bridge asks GymPulse AI
    to evaluate current membership and access rules, then returns an explicit allow/deny result to the terminal.

Staff can also open the door from their phone on the gym's Wi-Fi, with no internet: open
http://<this computer's IP>:8099/open and enter a staff PIN (set in "staff" below). They can open the door, or
find a member and let them in (door opens and the member is checked in). Each opening is recorded and sent to
GymPulse AI. With internet, "Open door and check in" on a member's profile in GymPulse AI does the same: the
bridge collects it within 2 seconds ("public_key" below is GymPulse's public key, safe to keep here).

Each member's Employee No. on the terminal is their GymPulse member code (8 letters/numbers, shown on their
profile). In sync mode the bridge creates these for you.

Setup: see door_bridge/README.md. Settings live in bridge_config.json next to this file:
{
  "gympulse_link": "https://<project>.supabase.co/functions/v1/door-access?key=<your device key>",
  "mode": "remote",
  "sync_minutes": 3,
  "listen_port": 8099,
  "terminals": [
    {"ip": "192.168.1.64", "user": "admin", "password": "<terminal password>", "door": "Main door"}
  ],
  "staff": [{"name": "Front desk", "pin": "<4 to 8 digits>"}],
  "public_key": "<GymPulse public key, filled in by the download>"
}
The terminal passwords stay on this computer. They are never sent to GymPulse AI.
"""
import hashlib
import hmac
import html
import json
import logging
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
try:
    from .hikvision_remote_setup import callback_path, configure_terminal as configure_hikvision_terminal
except ImportError:  # also support launching this file directly on the gym computer
    from hikvision_remote_setup import callback_path, configure_terminal as configure_hikvision_terminal

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.environ.get("BRIDGE_CONFIG", os.path.join(HERE, "bridge_config.json"))
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger("bridge")


def load_config():
    with open(CONFIG_FILE, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg.setdefault("listen_port", 8099)
    cfg.setdefault("when_offline", "deny")
    cfg.setdefault("mode", "remote")
    cfg.setdefault("sync_minutes", 3)
    cfg.setdefault("offline_cache_max_age_hours", 96)
    cfg.setdefault("terminals", [])
    return cfg


CFG = None
SEEN = {}                       # (terminal ip, serialNo) -> cached RemoteCheck response / sync duplicate marker
SEEN_LOCK = threading.Lock()
INFLIGHT = {}                   # remote request key -> threading.Event (coalesce terminal retries)


# ------------------------------------------------------------------ reading the terminal's event
def find_event(body: bytes, content_type: str):
    """The AccessControllerEvent dict from a JSON or multipart message, or None (heartbeats, pictures)."""
    texts = []
    if "multipart" in (content_type or "").lower():
        m = re.search(r'boundary="?([^";]+)"?', content_type)
        if m:
            for part in body.split(b"--" + m.group(1).encode()):
                head, _, data = part.partition(b"\r\n\r\n")
                if b"json" in head.lower() or data.strip().startswith(b"{"):
                    texts.append(data.strip().rstrip(b"-").strip())
    else:
        texts.append(body.strip())
    for t in texts:
        try:
            j = json.loads(t.decode("utf-8", "ignore"))
        except ValueError:
            continue
        ev = j.get("AccessControllerEvent") if isinstance(j, dict) else None
        if isinstance(ev, dict):
            return j, ev
    return None, None


def member_code(ev):
    for k in ("employeeNoString", "employeeNo", "cardNo"):
        v = str(ev.get(k) or "").strip()
        if v and v != "0":
            return v
    return ""


# ------------------------------------------------------------------ GymPulse and the terminal
def ask_gympulse(code, door):
    """Return a live decision, None only when the service/network is unavailable."""
    url = CFG["gympulse_link"] + "&" + urllib.parse.urlencode({"code": code, "door": door})
    try:
        with urllib.request.urlopen(url, timeout=4) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        # Invalid/revoked device links and other client errors must never trigger cached access.
        if e.code < 500:
            log.error("GymPulse AI rejected the door request (HTTP %s); offline fallback is disabled for this response", e.code)
            return {"ok": False, "error": "http_%s" % e.code}
        log.warning("GymPulse AI service error (HTTP %s); checking local cache", e.code)
        return None
    except Exception as e:
        log.warning("GymPulse AI not reachable (%s)", e)
        return None


def tell_terminal(term, serial, allow, info):
    """Remote mode: PUT /ISAPI/AccessControl/remoteCheck on the terminal, with the result."""
    body = {"RemoteCheck": {"serialNo": int(serial), "checkResult": "success" if allow else "failed",
                            "info": (info or "")[:32]}}
    status, _ = isapi(term, "PUT", "/ISAPI/AccessControl/remoteCheck?format=json", body, timeout=4)
    return 200 <= status < 300


# ------------------------------------------------------------------ talking to a terminal (digest login)
def isapi(term, method, path, payload=None, timeout=6, xml=None):
    """(status, json reply or {}) for one ISAPI call. status 0 means the terminal didn't answer."""
    url = f"http://{term['ip']}{path}"
    pm = urllib.request.HTTPPasswordMgrWithDefaultRealm()
    pm.add_password(None, f"http://{term['ip']}/", term.get("user", "admin"), term.get("password", ""))
    opener = urllib.request.build_opener(urllib.request.HTTPDigestAuthHandler(pm))
    if xml is not None:
        data, ctype = xml.encode(), "application/xml"
    else:
        data, ctype = (json.dumps(payload).encode() if payload is not None else None), "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": ctype})
    try:
        with opener.open(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "ignore")
            status = r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read().decode("utf-8", "ignore"), e.code
    except Exception as e:
        log.warning("Terminal %s did not answer (%s)", term["ip"], e)
        return 0, {}
    try:
        return status, json.loads(raw) if raw.strip() else {}
    except ValueError:
        return status, {}


def _ok(status, reply):
    return 200 <= status < 300 and str(reply.get("statusCode", 1)) == "1"


def isapi_raw(term, method, path, data, ctype, timeout=15):
    """isapi() for a ready-made body (the multipart face upload). Same (status, json reply) result."""
    url = f"http://{term['ip']}{path}"
    pm = urllib.request.HTTPPasswordMgrWithDefaultRealm()
    pm.add_password(None, f"http://{term['ip']}/", term.get("user", "admin"), term.get("password", ""))
    opener = urllib.request.build_opener(urllib.request.HTTPDigestAuthHandler(pm))
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": ctype})
    try:
        with opener.open(req, timeout=timeout) as r:
            raw, status = r.read().decode("utf-8", "ignore"), r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read().decode("utf-8", "ignore"), e.code
    except Exception as e:
        log.warning("Terminal %s did not answer (%s)", term["ip"], e)
        return 0, {}
    try:
        return status, json.loads(raw) if raw.strip() else {}
    except ValueError:
        return status, {}


def isapi_xml(term, method, path, xml=None, timeout=6):
    """Return (HTTP status, raw XML/text) for an ISAPI request."""
    url = f"http://{term['ip']}{path}"
    pm = urllib.request.HTTPPasswordMgrWithDefaultRealm()
    pm.add_password(None, f"http://{term['ip']}/", term.get("user", "admin"), term.get("password", ""))
    opener = urllib.request.build_opener(urllib.request.HTTPDigestAuthHandler(pm))
    data = xml.encode("utf-8") if xml is not None else None
    headers = {"Content-Type": "application/xml"} if data is not None else {}
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with opener.open(req, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")
    except Exception as e:
        log.warning("Terminal %s door parameters unavailable (%s)", term.get("ip", "?"), e)
        return 0, ""


def set_open_duration_xml(raw_xml, seconds):
    """Change only DoorParam.openDuration, preserving the terminal's other settings."""
    seconds = int(seconds)
    if seconds not in (2, 3):
        raise ValueError("unlock_duration_seconds must be 2 or 3")
    updated, count = re.subn(
        r"(<openDuration(?:\s[^>]*)?>)\s*[^<]*\s*(</openDuration>)",
        lambda match: match.group(1) + str(seconds) + match.group(2),
        raw_xml,
        count=1,
        flags=re.IGNORECASE,
    )
    if count != 1:
        raise ValueError("The terminal response did not contain a supported <openDuration> field")
    return updated


def configure_unlock_duration(term):
    """Set the terminal's relay-unlock window. Physical door closing remains a hardware function."""
    try:
        seconds = int(CFG.get("unlock_duration_seconds", 3))
        status, current = isapi_xml(term, "GET", "/ISAPI/AccessControl/Door/param/1")
        if not 200 <= status < 300 or not current.strip():
            log.warning("Terminal %s: couldn't read Door 1 parameters; set Open Duration manually", term["ip"])
            return False
        updated = set_open_duration_xml(current, seconds)
        if updated == current:
            log.info("Terminal %s: Door 1 unlock duration already %d seconds", term["ip"], seconds)
            return True
        status, reply = isapi_xml(term, "PUT", "/ISAPI/AccessControl/Door/param/1", xml=updated)
        if 200 <= status < 300:
            log.info("Terminal %s: Door 1 unlock duration set to %d seconds", term["ip"], seconds)
            return True
        log.warning("Terminal %s: couldn't set unlock duration (%s); set Open Duration manually",
                    term["ip"], reply[:180])
    except (TypeError, ValueError) as e:
        log.warning("Terminal %s: invalid unlock-duration configuration (%s)", term.get("ip", "?"), e)
    return False


# ------------------------------------------------------------------ sync mode: paid-until dates on the terminal
STATE_FILE = os.path.join(HERE, "sync_state.json")
ROSTER_FILE = os.path.join(HERE, "roster_cache.json")       # the current verified member list
RECOVERY_ROSTER_FILE = os.path.join(HERE, "roster_cache_recovery.json")  # pre-reconnect snapshot, retained for recovery
PENDING_FILE = os.path.join(HERE, "pending_events.json")
PENDING_LOCK = threading.Lock()
BLOCKED_END = "2020-01-01T23:59:59"           # a date in the past: the terminal refuses this person
EXIT_END = "2037-12-31T23:59:59"              # exit doors always open
# "Authentication completed" minor types from Hikvision's Access Control Event Types list: let in.
# 0x01 card, 0x02 card+PIN, 0x0f multiple, 0x26 fingerprint, 0x28 card+fingerprint,
# 0x2b card+fingerprint+PIN, 0x2e fingerprint+PIN, 0x45 member no.+fingerprint, 0x4b face,
# 0x4d member no.+face, 0x65 member no.+PIN, 0x99 combined.
PASS_MINORS = {0x01, 0x02, 0x0f, 0x26, 0x28, 0x2b, 0x2e, 0x45, 0x4b, 0x4d, 0x65, 0x99}


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def fetch_roster():
    try:
        with urllib.request.urlopen(CFG["gympulse_link"] + "&action=roster", timeout=20) as r:
            res = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        log.warning("GymPulse AI not reachable, the terminal keeps its last dates (%s)", e)
        return None
    if not res.get("ok"):
        log.warning("GymPulse AI refused the door link. Download a new config file from Settings.")
        return None
    return res.get("members") or []


def user_payload(code, name, end):
    return {"UserInfo": {
        "employeeNo": code, "name": (name or code).encode("utf-8")[:32].decode("utf-8", "ignore"),
        "userType": "normal",
        "Valid": {"enable": True, "beginTime": "2020-01-01T00:00:00", "endTime": end, "timeType": "local"},
        "doorRight": "1", "RightPlan": [{"doorNo": 1, "planTemplateNo": "1"}]}}


def push_user(term, code, name, end):
    """True when written, False when the terminal refused this member, None when it didn't answer."""
    body = user_payload(code, name, end)
    for method, path in (("PUT", "/ISAPI/AccessControl/UserInfo/SetUp?format=json"),
                         ("PUT", "/ISAPI/AccessControl/UserInfo/Modify?format=json"),
                         ("POST", "/ISAPI/AccessControl/UserInfo/Record?format=json")):
        status, reply = isapi(term, method, path, body)
        if status == 0:
            return None
        if _ok(status, reply):
            return True
    log.warning("Terminal %s refused member %s: %s", term["ip"], code, reply.get("subStatusCode", status))
    return False


def push_card(term, code, card):
    body = {"CardInfo": {"employeeNo": code, "cardNo": card, "cardType": "normalCard"}}
    for method, path in (("PUT", "/ISAPI/AccessControl/CardInfo/SetUp?format=json"),
                         ("POST", "/ISAPI/AccessControl/CardInfo/Record?format=json")):
        status, reply = isapi(term, method, path, body)
        if status == 0:
            return False
        if _ok(status, reply) or "exist" in str(reply.get("subStatusCode", "")).lower():
            return True
    return False


def sync_terminal(term, members, state):
    """Write new or changed members onto one terminal. state: {code: what we last wrote}."""
    exit_door = is_exit_door(term)
    wanted = {}
    for m in members:
        code = str(m.get("code") or "").upper()
        if not code:
            continue
        until = m.get("until")
        end = EXIT_END if exit_door else (f"{until}T23:59:59" if until else BLOCKED_END)
        wanted[code] = (m.get("name") or "", end, m.get("card") or "")
    if not exit_door:                                    # archived or deleted since the last sync: refuse
        for code, sig in state.items():
            if code not in wanted and sig[1] != BLOCKED_END:
                wanted[code] = (sig[0], BLOCKED_END, "")
    changed = 0
    for code, (name, end, card) in wanted.items():
        old = state.get(code)
        if old and old[0] == name and old[1] == end and (not card or old[2] == card):
            continue
        done = push_user(term, code, name, end)
        if done is None:
            break                                        # terminal unreachable: try again next round
        if not done:
            continue
        if card and (not old or old[2] != card) and not push_card(term, code, card):
            card = old[2] if old else ""
        state[code] = [name, end, card]
        changed += 1
    return changed


# ------------------------------------------------------------------ faces scanned in the member app
FACE_LIB = {"faceLibType": "blackFD", "FDID": "1"}


def face_multipart(code, jpeg, boundary=None, part="faceURL", extra=None):
    """(body, content type) for Hikvision's face upload: the record JSON plus the JPEG.

    Hikvision's ISAPI guide names the JSON part "faceURL" and the picture part "img"; some
    firmware wants the JSON part named "FaceDataRecord" instead, so push_face tries both."""
    boundary = boundary or ("gpface" + secrets.token_hex(8))
    record = json.dumps(dict(FACE_LIB, FPID=code, **(extra or {}))).encode()
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"{part}\"\r\n"
        f"Content-Type: application/json\r\n\r\n".encode() + record + b"\r\n",
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"img\"; filename=\"faceImage.jpg\"\r\n"
        f"Content-Type: image/jpeg\r\n\r\n".encode() + jpeg + b"\r\n",
        f"--{boundary}--\r\n".encode()]
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


# Hikvision's error codes (ErrorCode.xlsx), grouped into what the gym can do about them.
FACE_UNCLEAR = ("facedetectfailed", "gethumanfaceframefailed", "picturemodelingfailed", "modelingfailed",
                "picturecheckfailed", "facepicturemodelinvalid", "picturepixelstoosmall", "facemodelingfailed")
FACE_TOO_BIG = ("picturesizeexceedlimit", "improperpicsize", "filesizeexceederror", "picturepixelstoolarge",
                "improperresolution")
FACE_FULL = ("facelibdiskfull", "deviceuserfull", "nomemory", "fdlibrarymorethanupperlimit", "storagespacenotenough")
FACE_FORMAT = ("badjsonformat", "badjsoncontent", "badparameters", "badxmlformat", "badxmlcontent")


def _face_code(reply):
    return str(reply.get("subStatusCode") or reply.get("errorMsg") or "").replace(" ", "").lower()


def _face_reason(status, reply):
    if status == 0:
        return None                                       # didn't answer: try again later
    sub = _face_code(reply)
    if sub in FACE_UNCLEAR or "model" in sub or "detect" in sub:
        return "The terminal couldn't find a clear face in the scan"
    if sub in FACE_TOO_BIG:
        return "The scan was too large for the terminal"
    if sub in FACE_FULL:
        return "The terminal's face storage is full"
    if sub == "librarynotexist":
        return "The terminal has no face library 1 (check its face settings)"
    if sub == "unsupportedimageformat":
        return "The terminal only takes JPG pictures"
    return f"The terminal refused the face ({reply.get('subStatusCode') or reply.get('errorMsg') or status})"


FACE_READY = {}                                  # terminal ip -> True once the checks below have passed


def face_ready(term):
    """Hikvision's checks before applying faces (ISAPI guide 10.10.2.1). True, None (no answer) or a reason.

    1. The terminal supports face libraries (isSupportFDLib).
    2. It is not in deep mode: deep mode matches infrared pictures (library 2), which a phone can't take.
    3. Face library 1 (visible light) exists; if not, create it."""
    if FACE_READY.get(term["ip"]):
        return True
    status, caps = isapi(term, "GET", "/ISAPI/AccessControl/capabilities?format=json")
    if status == 0:
        return None
    if str(_find_key(caps, "isSupportFDLib")).lower() == "false":
        return "This terminal doesn't support face pictures"
    status, mode = isapi(term, "GET", "/ISAPI/AccessControl/FaceRecognizeMode?format=json")
    if status == 0:
        return None
    if str((mode.get("FaceRecognizeMode") or {}).get("mode", "")).lower() == "deepmode":
        return ("The terminal is in deep (infrared) face mode, which can't use phone scans. "
                "Switch it to normal mode, or add this face at the terminal")
    q = urllib.parse.urlencode(dict(FACE_LIB, format="json"))
    status, lib = isapi(term, "GET", f"/ISAPI/Intelligent/FDLib?{q}")
    if status == 0:
        return None
    if not _ok(status, lib):
        status, made = isapi(term, "POST", "/ISAPI/Intelligent/FDLib?format=json",
                             {"faceLibType": FACE_LIB["faceLibType"], "name": "GymPulse AI", "FDID": FACE_LIB["FDID"]})
        if status == 0:
            return None
        if _ok(status, made):
            log.info("Terminal %s: created face library %s", term["ip"], FACE_LIB["FDID"])
        # if it couldn't be created the upload below still runs and reports Hikvision's reason
    FACE_READY[term["ip"]] = True
    return True


def _find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            found = _find_key(v, key)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_key(v, key)
            if found is not None:
                return found
    return None


def push_face(term, code, name, until, jpeg):
    """True when the face is on the terminal, None when it didn't answer, or the reason it refused.

    Order, from Hikvision's ISAPI guide: FDSetUp (adds or replaces), then FaceDataRecord (adds;
    its record also needs the person's name). Each is tried with both JSON part names."""
    exit_door = is_exit_door(term)
    end = EXIT_END if exit_door or CFG.get("mode") == "remote" else (f"{until}T23:59:59" if until else BLOCKED_END)
    if push_user(term, code, name, end) is None:          # the face needs the member on the terminal first
        return None
    ready = face_ready(term)
    if ready is not True:
        return ready
    label = (name or code).encode()[:96].decode(errors="ignore") or code
    reply, status = {}, 0
    for method, path, extra in (("PUT", "/ISAPI/Intelligent/FDLib/FDSetUp?format=json", None),
                                ("POST", "/ISAPI/Intelligent/FDLib/FaceDataRecord?format=json", {"name": label})):
        for part in ("faceURL", "FaceDataRecord"):
            body, ctype = face_multipart(code, jpeg, part=part, extra=extra)
            status, reply = isapi_raw(term, method, path, body, ctype)
            if status == 0:
                return None
            if _ok(status, reply):
                return True
            if _face_code(reply) not in FACE_FORMAT and status != 404:
                return _face_reason(status, reply)        # a real answer about the picture: stop here
    return _face_reason(status, reply)


def remove_face(term, code):
    """True when the face is gone (or was never there), None when the terminal didn't answer, else False."""
    qs = urllib.parse.urlencode(dict(FACE_LIB, format="json"))
    status, reply = isapi(term, "PUT", f"/ISAPI/Intelligent/FDLib/FDSearch/Delete?{qs}",
                          {"FPID": [{"value": code}]})
    if status == 0:
        return None
    return _ok(status, reply) or "notexist" in str(reply.get("subStatusCode", "")).lower().replace(" ", "")


def handle_face_job(job, terminals):
    """(ok, note) for one face job across every terminal, or None to try again next round."""
    code = str(job.get("code") or "").upper()
    if not code or not terminals:
        return False, "No door terminal set up on the gym computer"
    if job.get("kind") == "remove":
        results = [remove_face(t, code) for t in terminals]
        if any(r is None for r in results):
            return None
        return (True, None) if all(results) else (False, "A terminal couldn't delete the face")
    try:
        jpeg = __import__("base64").b64decode(job.get("photo") or "")
    except Exception:
        return False, "The scan was damaged"
    if not jpeg:
        return False, "The scan was missing"
    results = [push_face(t, code, job.get("name") or code, job.get("until"), jpeg) for t in terminals]
    if any(r is None for r in results):
        return None
    refused = [r for r in results if r is not True]
    return (True, None) if not refused else (False, refused[0])


def face_loop():
    """Every 5 seconds: any faces scanned in the member app, or faces to delete? Put them on every terminal."""
    key = device_key()
    quiet_until = 0
    while True:
        time.sleep(5)
        try:
            res = _rest("face_jobs_take", {"p_device_key": key})
        except Exception as e:
            if time.time() > quiet_until:
                log.info("Can't reach GymPulse AI for member-app faces (%s)", e)
                quiet_until = time.time() + 600
            time.sleep(25)
            continue
        for job in (res or {}).get("jobs") or []:
            outcome = handle_face_job(job, CFG["terminals"])
            if outcome is None:
                continue                                  # a terminal was offline: GymPulse offers it again
            ok, note = outcome
            log.info("Face %s for member %s: %s", job.get("kind"), job.get("code"), "done" if ok else note)
            try:
                _rest("face_job_done", {"p_device_key": key, "p_id": job["id"], "p_ok": ok, "p_note": note})
            except Exception as e:
                log.warning("Couldn't tell GymPulse AI about face %s (%s)", job.get("code"), e)


def save_roster_cache(members):
    """Refresh the live cache and preserve the pre-reconnect snapshot during recovery."""
    now = time.time()
    previous = _read_json(ROSTER_FILE, {})
    recovery = _read_json(RECOVERY_ROSTER_FILE, {})
    pending = _read_json(PENDING_FILE, [])
    has_recovery_events = any(not item.get("_synced_at") or now - float(item["_synced_at"]) < 24 * 60 * 60 for item in pending)
    recovery_active = isinstance(recovery, dict) and now < float(recovery.get("retention_until") or 0)
    if (has_recovery_events and isinstance(previous, dict) and previous.get("members")
            and not recovery_active):
        recovery = dict(previous)
        recovery["recovery_started_at"] = now
        recovery["retention_until"] = now + 24 * 60 * 60
        _write_json(RECOVERY_ROSTER_FILE, recovery)
    elif recovery and not recovery_active and not has_recovery_events:
        try:
            os.remove(RECOVERY_ROSTER_FILE)
        except OSError:
            pass
    _write_json(ROSTER_FILE, {
        "saved": time.strftime("%d %b, %H:%M"),
        "saved_at": now,
        "members": members,
    })


def roster_loop():
    """Refresh the local membership snapshot while online; remote access can fail over to it automatically."""
    while True:
        members = fetch_roster()
        if members is not None:
            save_roster_cache(members)
        time.sleep(max(1, float(CFG["sync_minutes"])) * 60)


def sync_loop():
    full_every = 24 * 60 * 60
    last_full = 0
    while True:
        members = fetch_roster()
        if members is not None:
            save_roster_cache(members)
            all_state = _read_json(STATE_FILE, {})
            if time.time() - last_full > full_every:      # once a day, write everyone again
                all_state, last_full = {}, time.time()
            for term in CFG["terminals"]:
                st = all_state.setdefault(term["ip"], {})
                n = sync_terminal(term, members, st)
                if n:
                    log.info("Terminal %s (%s): updated %d member(s)", term["ip"], term.get("door"), n)
            _write_json(STATE_FILE, all_state)
        time.sleep(max(1, float(CFG["sync_minutes"])) * 60)


def _enqueue_pending(event):
    """Persist one offline event with a stable local ID for acknowledgement tracking."""
    item = dict(event)
    item.setdefault("_bridge_id", secrets.token_hex(16))
    item.setdefault("_queued_at", time.time())
    with PENDING_LOCK:
        pending = _read_json(PENDING_FILE, [])
        pending.append(item)
        _write_json(PENDING_FILE, pending)


def queue_event(term, ev):
    """An entry the terminal decided by itself: retain it until uploaded and acknowledged."""
    code = member_code(ev)
    if not code or int(ev.get("majorEventType") or ev.get("major") or 5) != 5:
        return
    minor = int(ev.get("subEventType") or ev.get("minor") or 0)
    allowed = minor in set(CFG.get("pass_minors") or PASS_MINORS)
    at = ev.get("dateTime") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    _enqueue_pending({"code": code, "door": term.get("door", "Main door"), "allowed": allowed, "at": at})
    log.info("%s %s code=%s -> %s", term.get("door"), term["ip"], code, "LET IN" if allowed else "REFUSED")


def queue_local(event):
    """Keep offline access decisions on this computer until acknowledged by GymPulse AI."""
    _enqueue_pending(event)


def retain_pending_events(pending, now=None, retention_seconds=24 * 60 * 60):
    """Keep every unacknowledged event and acknowledged copies for the recovery window."""
    current = float(now if now is not None else time.time())
    return [item for item in pending
            if not item.get("_synced_at") or current - float(item["_synced_at"]) < retention_seconds]


def acknowledge_pending_events(pending, event_ids, synced_at=None):
    """Mark only the acknowledged batch; never discard it at upload time."""
    timestamp = float(synced_at if synced_at is not None else time.time())
    ids = set(event_ids)
    for item in pending:
        if item.get("_bridge_id") in ids and not item.get("_synced_at"):
            item["_synced_at"] = timestamp
    return pending


def send_loop():
    """Upload pending events, retain acknowledged records for 24 hours, then prune them."""
    retention_seconds = 24 * 60 * 60
    while True:
        time.sleep(15)
        now = time.time()
        with PENDING_LOCK:
            pending = _read_json(PENDING_FILE, [])
            # Upgrade older queue entries and preserve every unacknowledged event.
            changed = False
            for item in pending:
                if not item.get("_bridge_id"):
                    item["_bridge_id"] = secrets.token_hex(16)
                    item.setdefault("_queued_at", now)
                    changed = True
            kept = retain_pending_events(pending, now=now, retention_seconds=retention_seconds)
            if len(kept) != len(pending):
                changed = True
            if changed:
                _write_json(PENDING_FILE, kept)
            pending = kept
            batch = [item for item in pending if not item.get("_synced_at")][:200]
        if not batch:
            continue
        # Internal tracking fields are ignored by the door-access endpoint.
        req = urllib.request.Request(CFG["gympulse_link"] + "&action=record", method="POST",
                                     data=json.dumps({"events": batch}).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                result = json.loads(r.read().decode("utf-8"))
            acknowledged = result.get("ok") is True and int(result.get("received", -1)) == len(batch)
        except Exception as e:
            log.info("Holding %d entr%s until GymPulse AI acknowledges them (%s)", len(batch),
                     "y" if len(batch) == 1 else "ies", e)
            continue
        if acknowledged:
            synced_at = time.time()
            ids = {item["_bridge_id"] for item in batch}
            with PENDING_LOCK:
                current = _read_json(PENDING_FILE, [])
                acknowledge_pending_events(current, ids, synced_at=synced_at)
                _write_json(PENDING_FILE, current)
            log.info("GymPulse AI acknowledged %d offline event(s); retaining local copies for 24 hours", len(ids))


# ------------------------------------------------------------------ staff open the door from their phone (gym Wi-Fi)
SESSIONS = {}                                   # token -> (staff name, expires at)
FAILS = {}                                      # phone IP -> [times of wrong PINs]
LAST_OPEN = {}                                  # door name -> (time, staff name)
STAFF_LOCK = threading.Lock()
SESSION_HOURS = 12

OPEN_XML = ('<RemoteControlDoor version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">'
            '<cmd>open</cmd></RemoteControlDoor>')


def staff_list():
    out = []
    for s in CFG.get("staff") or []:
        pin = str(s.get("pin") or "")
        if pin.isdigit() and 4 <= len(pin) <= 8:
            out.append({"name": str(s.get("name") or "Staff")[:40], "pin": pin})
    return out


def is_exit_door(term):
    """An exit terminal: its door name contains "exit" (e.g. "Exit door")."""
    return "exit" in str(term.get("door") or "").lower()


def entry_doors():
    return [t for t in CFG["terminals"] if not is_exit_door(t)] or CFG["terminals"]


def open_door(term, staff_name, member=None, record=True):
    """Open the door. member: {"code", "name"} when staff let a member in (they're checked in too).
    record=False when GymPulse AI already logs it (commands from a member's profile)."""
    status, _ = isapi(term, "PUT", "/ISAPI/AccessControl/RemoteControl/door/1", xml=OPEN_XML, timeout=4)
    if not 200 <= status < 300:
        status, _ = isapi(term, "PUT", "/ISAPI/AccessControl/RemoteControl/door/1?format=json",
                          {"RemoteControlDoor": {"cmd": "open"}}, timeout=4)
    ok = 200 <= status < 300
    door = term.get("door", "Main door")
    if ok:
        LAST_OPEN[door] = (time.time(), staff_name, (member or {}).get("name"))
        if record:
            at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            event = ({"code": member["code"], "door": door, "allowed": True, "at": at, "by": staff_name}
                     if member else {"staff": staff_name, "door": door, "at": at})
            _enqueue_pending(event)
    who = f"{member.get('name')} let in by {staff_name}" if member else f"opened by staff ({staff_name})"
    log.info("%s %s -> %s", door, who, "OPEN" if ok else "terminal did not answer")
    return ok


# ------------------------------------------------------------------ "Open door and check in" from GymPulse AI
def _rest(fn, body):
    base = CFG["gympulse_link"].split("/functions/v1/")[0]
    key = CFG.get("public_key") or ""
    req = urllib.request.Request(f"{base}/rest/v1/rpc/{fn}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "apikey": key,
                                          "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


def device_key():
    q = urllib.parse.parse_qs(urllib.parse.urlparse(CFG["gympulse_link"]).query)
    return (q.get("key") or [""])[0]


def command_loop():
    """Every 2 seconds: any "Open door and check in" taps from GymPulse AI? Open the door and report back."""
    key = device_key()
    quiet_until = 0
    while True:
        time.sleep(2)
        try:
            res = _rest("door_commands_take", {"p_device_key": key})
        except Exception as e:
            if time.time() > quiet_until:
                log.info("Can't reach GymPulse AI for door taps (%s). Staff can use the phone page.", e)
                quiet_until = time.time() + 600
            time.sleep(8)
            continue
        for cmd in (res or {}).get("commands") or []:
            doors = entry_doors()
            term = next((t for t in doors if t.get("door") == cmd.get("door")), doors[0] if doors else None)
            ok = bool(term) and open_door(term, cmd.get("by") or "Staff",
                                          {"code": "", "name": cmd.get("name")} if cmd.get("name") else None,
                                          record=False)
            try:
                _rest("door_command_done", {"p_device_key": key, "p_id": cmd["id"], "p_ok": ok,
                                            "p_note": None if ok else "The door terminal didn't answer"})
            except Exception as e:
                log.warning("Opened the door but couldn't tell GymPulse AI (%s)", e)


def check_pin(ip, pin):
    """The staff member's name, None for a wrong PIN, or 'LOCKED' after 5 wrong PINs in 5 minutes."""
    now = time.time()
    with STAFF_LOCK:
        recent = [t for t in FAILS.get(ip, []) if now - t < 300]
        FAILS[ip] = recent
        if len(recent) >= 5:
            return "LOCKED"
        for s in staff_list():
            if hmac.compare_digest(s["pin"], str(pin or "")):
                FAILS.pop(ip, None)
                return s["name"]
        recent.append(now)
    return None


def session_name(cookie_header):
    m = re.search(r"gp_staff=([A-Za-z0-9_\-]+)", cookie_header or "")
    if not m:
        return None
    with STAFF_LOCK:
        name, until = SESSIONS.get(m.group(1), (None, 0))
    return name if until > time.time() else None


PAGE_CSS = """
:root{--navy:#10213F;--panel:#162A4D;--key:#1D3561;--keyon:#27447A;--line:#294069;--ink:#EEF1F6;--mute:#9DAAC2;
--dim:#7385A4;--lime:#C5F04A;--red:#FF8B7E}
*{box-sizing:border-box}html,body{margin:0;background:var(--navy);color:var(--ink)}
body{font:16px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;min-height:100dvh;display:flex;
flex-direction:column;align-items:center;padding:max(14px,env(safe-area-inset-top)) max(16px,env(safe-area-inset-left))
calc(18px + env(safe-area-inset-bottom)) max(16px,env(safe-area-inset-right));-webkit-tap-highlight-color:transparent}
.col{width:100%;max-width:440px;display:flex;flex-direction:column;flex:1}
.bar{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:6px 0 18px;
border-bottom:1px solid var(--line);font-size:15px}
.bar b{font-weight:600}.bar span{color:var(--mute)}.bar a{color:var(--mute);text-decoration:none;margin-left:12px;
padding:8px 0;border-bottom:1px solid var(--line)}
.err{color:var(--red);margin:14px 0 0}
input{font-family:inherit}
button,a,input{outline-offset:2px}button:focus-visible,a:focus-visible,input:focus-visible{outline:3px solid var(--lime)}
/* PIN keypad */
.pinhead{padding:36px 0 20px}.pinhead p{margin:0;color:var(--mute)}
.pinhead h1{font-size:26px;font-weight:600;letter-spacing:-.01em;margin:0 0 6px}
.dots{display:flex;gap:14px;height:22px;align-items:center;margin:8px 0 26px}
.dots i{width:14px;height:14px;border-radius:50%;border:2px solid var(--dim)}.dots i.on{background:var(--ink);
border-color:var(--ink)}
#pin{position:absolute;left:-9999px}
.pad{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:auto}
.pad button{height:68px;border:0;border-radius:12px;background:var(--key);color:var(--ink);font-family:inherit;font-size:26px;font-weight:500;line-height:1;
font-variant-numeric:tabular-nums;cursor:pointer}
.pad button:active{background:var(--keyon)}
.pad .fn{font-size:16px;font-weight:500;color:var(--mute);background:transparent}
.pad .go{background:var(--ink);color:var(--navy);font-size:17px;font-weight:700}
.nojs{display:none}
/* Door */
.state{padding:28px 0 22px}.state small{display:block;color:var(--mute);font-size:14px;margin-bottom:4px}
.state div{font-size:28px;font-weight:600;letter-spacing:-.01em;line-height:1.15}
.state div.open{color:var(--lime)}.state div em{font-style:normal;color:var(--mute);font-weight:400;font-size:17px;
display:block;margin-top:4px}
.hold{position:relative;width:100%;height:76px;border:0;border-radius:14px;background:var(--lime);color:var(--navy);
font-family:inherit;font-size:20px;font-weight:700;line-height:1;cursor:pointer;overflow:hidden;touch-action:none;user-select:none;-webkit-user-select:none}
.hold span{position:relative;z-index:1}.hold small{display:block;font-size:13px;font-weight:500;margin-top:6px;
opacity:.75;position:relative;z-index:1}
.hold i{position:absolute;inset:0;background:#E3FA9A;transform:scaleX(0);transform-origin:left;transition:none}
.hold.go i{transform:scaleX(1);transition:transform .55s linear}
.find{margin:30px 0 0}.find label{display:block;color:var(--mute);font-size:14px;margin-bottom:8px}
.find input{width:100%;font-size:17px;padding:14px;border-radius:10px;border:1px solid var(--line);
background:var(--panel);color:var(--ink)}
.hit{display:flex;align-items:center;gap:12px;padding:13px 0;border-bottom:1px solid var(--line)}
.hit div{flex:1;min-width:0;display:grid}.hit b{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.hit span{color:var(--mute);font-size:14px}.hit .warn{color:var(--red)}
.okmsg{color:#B7F34A;margin:8px 0}.cash label{display:flex;flex-direction:column;gap:4px;font-size:13px;flex:1}
.cash input{height:44px;font-size:16px;border-radius:10px;border:1px solid var(--line);background:var(--panel);color:inherit;padding:0 12px}
.letin{flex:none;height:44px;padding:0 16px;border-radius:10px;border:1px solid var(--line);background:var(--panel);
color:var(--ink);font-family:inherit;font-size:15px;font-weight:600;line-height:1;cursor:pointer}
.hint{color:var(--dim);font-size:13px;margin:12px 0 0}
.none{color:var(--mute);margin:14px 0 0}
.doors{display:grid;gap:10px}
@media (prefers-reduced-motion:reduce){.hold.go i{transition:none}}
"""

PAGE_JS = """
document.querySelectorAll('.nojs').forEach(function(e){e.style.display='none'});
var pin=document.getElementById('pin'),dotbox=document.querySelector('.dots');
function draw(){if(!dotbox)return;var n=pin.value.length,h='';for(var i=0;i<Math.max(4,n);i++){h+='<i'+(i<n?' class="on"':'')+'></i>'}dotbox.innerHTML=h}
document.querySelectorAll('.pad [data-k]').forEach(function(b){b.addEventListener('click',function(){
 var k=b.dataset.k;if(k==='c'){pin.value=''}else if(k==='go'){if(pin.value.length>=4)pin.form.submit();return}
 else if(pin.value.length<8){pin.value+=k}draw()})});
if(pin){document.addEventListener('keydown',function(e){if(/^[0-9]$/.test(e.key)&&pin.value.length<8){pin.value+=e.key;draw()}
 else if(e.key==='Backspace'){pin.value=pin.value.slice(0,-1);draw()}else if(e.key==='Enter'&&pin.value.length>=4){pin.form.submit()}})}
document.querySelectorAll('.hold').forEach(function(b){var t;
 function start(e){e.preventDefault();b.classList.add('go');t=setTimeout(function(){b.form.submit()},550)}
 function stop(){clearTimeout(t);b.classList.remove('go')}
 b.addEventListener('pointerdown',start);['pointerup','pointerleave','pointercancel'].forEach(function(n){b.addEventListener(n,stop)});
 b.addEventListener('click',function(e){e.preventDefault()});
 b.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();b.form.submit()}})});
"""


def page(body):
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1,viewport-fit=cover'>"
            "<meta name='robots' content='noindex'><meta name='theme-color' content='#10213F'>"
            "<title>Open door</title>"
            f"<style>{PAGE_CSS}</style></head><body><div class='col'>{body}</div>"
            f"<script>{PAGE_JS}</script></body></html>").encode("utf-8")


def _door_names():
    names = [t.get("door", "Main door") for t in entry_doors()]
    return names[0] if len(names) == 1 else "Gym doors"


def pin_page(msg="", err=True):
    head = f"<div class='bar'><b>{html.escape(_door_names())}</b><span>Staff only</span></div>"
    if not staff_list():
        return page(head + "<div class='pinhead'><h1>No staff PIN yet</h1><p>Add one under staff in "
                    "bridge_config.json on the gym computer, then restart the bridge.</p></div>")
    note = f"<p class='{'err' if err else 'okmsg'}'>{html.escape(msg)}</p>" if msg else ""
    keys = "".join(f"<button type='button' data-k='{k}'>{k}</button>" for k in "123456789")
    body = (head + "<div class='pinhead'><h1>Enter your PIN</h1><p>Works on the gym's Wi-Fi, even when the "
            "internet is down.</p>" + note + "</div>"
            "<form method='post' action='/open/pin'>"
            "<input id='pin' name='pin' type='password' inputmode='numeric' autocomplete='off' maxlength='8' "
            "aria-label='Staff PIN'>"
            "<div class='dots' aria-hidden='true'>" + "<i></i>" * 4 + "</div>"
            "<div class='pad'>" + keys +
            "<button type='button' class='fn' data-k='c'>Clear</button><button type='button' data-k='0'>0</button>"
            "<button type='button' class='go' data-k='go'>Enter</button></div>"
            "<noscript><p class='hint'>Type your PIN with the keyboard, then press Enter.</p>"
            "<style>#pin{position:static;width:100%;font-size:24px;padding:12px;margin:0 0 12px}</style></noscript>"
            "</form>")
    return page(body)


def _status(m, today):
    until = m.get("until")
    rule, reason = m.get("rule"), (m.get("reason") or "").strip()
    if rule == "stop":                       # the gym's door rules (GymPulse AI decides; phase 58)
        return reason or "Not allowed in", False
    if rule == "warn" and reason:
        return reason, True
    if not until:
        return "On hold or suspended", False
    if until >= today:
        return f"Paid until {time.strftime('%d %b', time.strptime(until, '%Y-%m-%d'))}", True
    return f"Expired {time.strftime('%d %b', time.strptime(until, '%Y-%m-%d'))}", False


def find_members(q, limit=8):
    q = (q or "").strip().lower()
    if len(q) < 2:
        return []
    members = (_read_json(ROSTER_FILE, {}) or {}).get("members") or []
    words = q.split()
    hits = [m for m in members if all(w in (m.get("name") or "").lower() or w in (m.get("code") or "").lower()
                                      for w in words)]
    return sorted(hits, key=lambda m: (not (m.get("name") or "").lower().startswith(q), m.get("name") or ""))[:limit]


def search_block(q):
    roster = _read_json(ROSTER_FILE, {}) or {}
    if not roster.get("members"):
        return ""
    today = time.strftime("%Y-%m-%d")
    out = ["<form class='find' method='get' action='/open'><label for='q'>Let a member in</label>"
           f"<input id='q' name='q' type='search' value='{html.escape(q or '')}' placeholder='Name or member code' "
           "autocomplete='off'></form>"]
    if q:
        hits = find_members(q)
        if not hits:
            out.append("<p class='none'>No member found. Check the spelling, or add them in GymPulse AI.</p>")
        for m in hits:
            label, ok = _status(m, today)
            c = html.escape(m.get("code") or "")
            out.append("<form class='hit' method='post' action='/open/member'>"
                       f"<input type='hidden' name='c' value='{c}'>"
                       f"<div><b>{html.escape(m.get('name') or m.get('code') or '')}</b>"
                       f"<span class='{'' if ok else 'warn'}'>{html.escape(label)}</span></div>"
                       "<button class='letin' type='submit' name='a' value='in'>Let in</button>"
                       "<button class='letin' type='submit' name='a' value='ck'>Check in</button></form>"
                       "<form class='hit cash' method='post' action='/open/cash'>"
                       f"<input type='hidden' name='c' value='{c}'>"
                       "<label>Cash taken (₦)<input name='amt' type='number' min='1' step='1' inputmode='numeric' "
                       "required></label><button class='letin' type='submit'>Save</button></form>")
        out.append(f"<p class='hint'>Let in opens the door and checks them in. Check in records the visit only. "
                   f"Cash taken is kept here and sent to GymPulse AI when the internet is back, for the front desk "
                   f"to confirm. Member list updated {html.escape(roster.get('saved') or '')}.</p>")
    return "".join(out)


def door_page(name, msg="", err=False, q=""):
    doors = entry_doors()
    head = (f"<div class='bar'><b>{html.escape(_door_names())}</b><span>{html.escape(name)}"
            "<a href='/open/lock'>Lock</a></span></div>")
    states = []
    for t in doors:
        door = t.get("door", "Main door")
        last = LAST_OPEN.get(door)
        who = (f"{html.escape(last[2])}, let in by {html.escape(last[1])}" if last and last[2]
               else f"by {html.escape(last[1])}" if last else "")
        if last and time.time() - last[0] < 15:
            states.append((door, f"<div class='open'>Open<em>{who}, just now</em></div>"))
        elif last:
            states.append((door, f"<div>Locked<em>Last opened {time.strftime('%H:%M', time.localtime(last[0]))}, "
                                 f"{who}</em></div>"))
        else:
            states.append((door, "<div>Locked</div>"))
    note = f"<p class='{'err' if err else 'okmsg'}'>{html.escape(msg)}</p>" if msg else ""
    state_html = "".join(f"<div class='state'>{'' if len(states) == 1 else '<small>' + html.escape(d) + '</small>'}"
                         f"{st_}</div>" for d, st_ in states)
    holds = "".join(f"<form method='post' action='/open/door'><input type='hidden' name='d' value='{i}'>"
                    f"<button class='hold' type='submit'><i></i><span>Hold to open"
                    f"{'' if len(doors) == 1 else ' ' + html.escape(t.get('door', 'Main door'))}</span>"
                    "</button></form>" for i, t in enumerate(doors))
    return page(head + state_html + note + f"<div class='doors'>{holds}</div>" + search_block(q))


def cached_roster_decision(code, door, cache=None, now=None):
    """Return (allow, reason) from the last verified local membership snapshot.

    The cache is deliberately time-bounded. Membership expiry is evaluated against Lagos
    local date on every request; plan day/hour restrictions are evaluated at request time.
    """
    cache = cache if cache is not None else _read_json(ROSTER_FILE, {})
    if not isinstance(cache, dict):
        return False, "Offline cache unavailable"
    try:
        saved_at = float(cache.get("saved_at") or 0)
        max_age_hours = float(CFG.get("offline_cache_max_age_hours", 96))
    except (TypeError, ValueError):
        return False, "Offline cache unavailable"
    current = float(now if now is not None else time.time())
    age = current - saved_at
    if saved_at <= 0 or age < -60 or max_age_hours <= 0 or age > max_age_hours * 3600:
        return False, "Offline cache missing or stale"
    normalized = str(code or "").strip().upper()
    member = next((m for m in cache.get("members", [])
                   if str(m.get("code") or "").strip().upper() == normalized), None)
    if not member:
        return False, "Member not in offline cache"
    action = str(member.get("rule") or "").lower()
    reason = str(member.get("reason") or "").strip()
    # Newer roster payloads expose scan_until separately: it contains all membership
    # and door rules but excludes plan-day/hour limits, which are evaluated locally below.
    if "scan_until" in member:
        until = member.get("scan_until")
        reason = str(member.get("scan_reason") or reason).strip()
        if not until:
            return False, reason or "Access restricted"
    else:
        if action == "stop":
            return False, reason or "Access restricted"
        until = member.get("until")
    if not until or str(until)[:10] < _lagos_today():
        return False, reason or "Membership expired or inactive"
    plan_reason = plan_hours_block(member, now=current)
    if plan_reason:
        return False, plan_reason
    if "scan_until" not in member and action not in ("allow", "warn", ""):
        return False, reason or "Access restricted"
    return True, reason or "Offline: cached membership approved"


def handle(term, ev):
    """Return the synchronous ISAPI RemoteCheck response for one terminal request."""
    if str(ev.get("remoteCheck", "")).strip().lower() not in ("true", "1"):
        return None
    serial = ev.get("serialNo")
    if serial is None:
        return {"RemoteCheck": {"serialNo": 0, "checkResult": "failed"}}
    try:
        serial = int(serial)
    except (TypeError, ValueError):
        return {"RemoteCheck": {"serialNo": 0, "checkResult": "failed"}}
    key = (term["ip"], serial)
    with SEEN_LOCK:
        cached = SEEN.get(key)
        if isinstance(cached, dict):
            return cached
        waiter = INFLIGHT.get(key)
        owner = waiter is None
        if owner:
            waiter = threading.Event()
            INFLIGHT[key] = waiter
    if not owner:
        waiter.wait(timeout=4.5)
        with SEEN_LOCK:
            return SEEN.get(key) or {"RemoteCheck": {"serialNo": serial, "checkResult": "failed"}}

    try:
        code = member_code(ev)
        door = term.get("door", "Main door")
        offline = False
        if is_exit_door(term):
            # Only members can be inside, so the exit always opens: online or offline,
            # with no membership check and no internet call.
            allow, info = True, "Exit"
        elif not code:
            allow, info = False, "Not registered"
        else:
            res = ask_gympulse(code, door)
            if res is None:
                offline = True
                if CFG.get("when_offline", "deny") == "allow":
                    allow, info = cached_roster_decision(code, door)
                else:
                    allow, info = False, "Offline access disabled"
            elif res.get("ok") is not True:
                # A bad/revoked link or an explicit service rejection is not a connectivity outage.
                allow, info = False, "Check bridge setup"
            else:
                allow = bool(res.get("allow"))
                info = (res.get("reason") or "Membership active") if not allow else "Membership active"
        response = {"RemoteCheck": {"serialNo": serial, "checkResult": "success" if allow else "failed"}}
        if offline:
            # Cloud door_check could not log this attempt. Queue it locally and upload once online.
            queue_local({"code": code, "door": door, "allowed": bool(allow),
                         "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        log.info("%s %s code=%s -> %s (%s)", door, term["ip"], code or "-",
                 "OPEN" if allow else "DENY", ("OFFLINE CACHE: " if offline else "") + info)
        return response
    finally:
        with SEEN_LOCK:
            if "response" in locals():
                SEEN[key] = response
            INFLIGHT.pop(key, None)
            waiter.set()
            if len(SEEN) > 5000:
                oldest = next(iter(SEEN))
                if oldest != key:
                    SEEN.pop(oldest, None)



# ------------------------------------------------------------------ Scan Station on the gym's Wi-Fi (works offline)
# A tablet opens http://<this computer>:<port>/scan. It reads the live QR code in the member app and sends it here.
# With internet, GymPulse AI decides (door_check: live codes only, door rules, plans). Without internet, this
# computer decides with the same rules from its saved member list: a fresh, correctly signed 30-second code and an
# active membership (paid-until on or after today, not stopped by the door rules). Then it opens the door, and the
# check-in is sent to GymPulse AI once the internet is back.
JSQR_FILE = os.path.join(HERE, "jsQR.js")
JSQR_URL = "https://usegympulseai.com/app/static/jsQR.js"
SCAN_SEEN = {}


def ensure_jsqr():
    """The QR reader for the tablet page: downloaded once from GymPulse AI and kept on this computer."""
    if os.path.exists(JSQR_FILE) and os.path.getsize(JSQR_FILE) > 10000:
        return True
    try:
        with urllib.request.urlopen(JSQR_URL, timeout=20) as r:
            data = r.read()
        if len(data) > 10000:
            with open(JSQR_FILE, "wb") as f:
                f.write(data)
            return True
    except Exception as e:
        log.warning("Couldn't download the QR reader for the Scan Station yet (%s). It retries when online.", e)
    return False


def _lagos_today():
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() + 3600))


def scan_offline(raw):
    """(allow, name, reason) from this computer's saved member list, with the same rules as GymPulse AI."""
    c = re.sub(r"[^A-Z0-9]", "", str(raw).upper())
    if not (len(c) == 23 and c[0] in "LP" and c[9:17].isdigit()):
        return False, None, "Use the live code in your member app"
    mem, win = c[1:9], c[9:17]
    if abs(int(win) - int(time.time() // 30)) > 2:
        return False, None, "Old or copied code: open the member app for a fresh one"
    key = device_key()
    mk = hmac.new(key.encode(), ("P" + mem).encode(), hashlib.sha256).hexdigest() if c[0] == "P" else key
    sig = hmac.new(mk.encode(), (mem + win).encode(), hashlib.sha256).hexdigest()[:6].upper()
    if not hmac.compare_digest(sig, c[17:]):
        return False, None, "Old or copied code: open the member app for a fresh one"
    m = next((x for x in (_read_json(ROSTER_FILE, {}) or {}).get("members") or [] if x.get("code") == mem), None)
    if not m:
        return False, None, "Not on this gym's member list"
    until = m.get("scan_until") if "scan_until" in m else (None if m.get("rule") == "stop" else m.get("until"))
    if not until or str(until)[:10] < _lagos_today():
        return False, m.get("name"), m.get("scan_reason") or m.get("reason") or "No active membership"
    why = plan_hours_block(m)
    if why:
        return False, m.get("name"), why
    return True, m.get("name"), "Offline: sent to GymPulse AI when the internet is back"


def plan_hours_block(m, now=None):
    """The plan's days and hours (weekdays, weekends, off-peak), checked at the moment of the scan, Lagos time."""
    t = time.gmtime((now or time.time()) + 3600)
    access, plan = m.get("access") or "any", m.get("plan") or "Their plan"
    if access == "weekdays" and t.tm_wday >= 5:
        return plan + ": weekdays only"
    if access == "weekends" and t.tm_wday < 5:
        return plan + ": weekends only"
    if access == "offpeak" and m.get("off_from") and m.get("off_to"):
        hm = "%02d:%02d" % (t.tm_hour, t.tm_min)
        if not m["off_from"] <= hm <= m["off_to"]:
            return "%s: %s to %s" % (plan, m["off_from"], m["off_to"])
    return None


def scan_check(code):
    """Decide, open the door when allowed, and return what the tablet shows."""
    now = time.time()
    if code in SCAN_SEEN and now - SCAN_SEEN[code] < 6:        # the same code read twice in a row
        return {"allow": None}
    SCAN_SEEN[code] = now
    online = None
    try:
        url = CFG["gympulse_link"] + "&code=" + urllib.parse.quote(code) + "&door=" + urllib.parse.quote("Scan Station")
        with urllib.request.urlopen(url, timeout=4) as r:
            online = json.loads(r.read().decode("utf-8"))
    except Exception:
        online = None
    doors = entry_doors()
    if online is not None and online.get("ok") is not False:
        allow, name, reason = bool(online.get("allow")), online.get("name"), online.get("reason")
        opened = bool(allow and doors and open_door(doors[0], "Scan Station", record=False))
    else:
        allow, name, reason = scan_offline(code)
        opened = False
        if allow:
            mem = re.sub(r"[^A-Z0-9]", "", code.upper())[1:9]
            opened = bool(doors and open_door(doors[0], "Scan Station", record=False))
            queue_local({"code": mem, "door": "Scan Station", "allowed": True,       # their check-in, sent later
                         "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    log.info("Scan Station: %s -> %s%s", name or "unknown", "allowed" if allow else "refused",
             "" if online is not None else " (offline)")
    return {"allow": allow, "name": name, "reason": reason, "opened": opened, "offline": online is None}


SCAN_PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Scan Station</title><style>
html,body{margin:0;height:100%;background:#0B1020;color:#F4F7FB;font-family:system-ui,sans-serif}
.wrap{display:grid;grid-template-rows:auto 1fr auto;height:100vh;padding:18px;box-sizing:border-box;gap:14px}
h1{margin:0;font-size:22px;font-weight:600} p{margin:4px 0 0;color:#93A1B8;font-size:15px}
.cam{position:relative;border-radius:20px;overflow:hidden;background:#000} video{width:100%;height:100%;object-fit:cover;transform:scaleX(-1)}
.frame{position:absolute;inset:18%;border:3px solid rgba(183,243,74,.9);border-radius:18px}
.res{border-radius:18px;padding:22px;text-align:center;font-size:28px;font-weight:600;background:#141D33}
.pop{position:fixed;inset:0;display:none;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:30px;gap:14px}
.pop.show{display:flex} .pop.ok{background:#B7F34A;color:#0A0F1E} .pop.no{background:#E5484D;color:#fff}
.pop .n{font-size:44px;font-weight:600} .pop .m{font-size:22px;max-width:90%} .pop .t{font-size:18px;opacity:.75}
</style></head><body><div class="wrap"><div><h1>Check in here</h1><p>Open your member app and hold the live QR code up to the camera.</p></div>
<div class="cam"><video id="v" playsinline muted></video><div class="frame"></div></div><div class="res" id="r">Ready</div></div>
<div class="pop" id="pop"></div><script src="/scan/jsqr.js"></script><script>
const v=document.getElementById('v'),r=document.getElementById('r'),pop=document.getElementById('pop');
const cv=document.createElement('canvas'),cx=cv.getContext('2d',{willReadFrequently:true});let busy=false;
function popup(ok,big,msg){const t=new Date().toLocaleTimeString([],{hour:'numeric',minute:'2-digit'});
 pop.className='pop show '+(ok?'ok':'no');pop.innerHTML='<div class="n">'+big+'</div><div class="m">'+msg+'</div><div class="t">'+t+'</div>';
 try{navigator.vibrate&&navigator.vibrate(ok?120:[80,60,80])}catch(e){}setTimeout(()=>{pop.className='pop'},3200);}
async function check(code){busy=true;r.textContent='Checking…';
 try{const j=await (await fetch('/scan/check',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({code})})).json();
  if(j.allow===null){busy=false;r.textContent='Ready';return;}
  const first=j.name?String(j.name).split(' ')[0]:'';
  if(j.allow)popup(true,'Welcome'+(first?', '+first:'')+'!',(j.opened?'Door open. ':'')+'You\\'re checked in.');
  else popup(false,'Please see the front desk',j.reason||'Not recognised');}
 catch(e){popup(false,'Please see the front desk','The door computer is not answering.');}
 setTimeout(()=>{busy=false;r.textContent='Ready'},3500);}
function tick(){if(!busy&&v.readyState===v.HAVE_ENOUGH_DATA){cv.width=v.videoWidth;cv.height=v.videoHeight;cx.drawImage(v,0,0);
 const d=cx.getImageData(0,0,cv.width,cv.height),q=jsQR(d.data,d.width,d.height,{inversionAttempts:'attemptBoth'});if(q&&q.data)check(q.data);}
 requestAnimationFrame(tick);}
if(!navigator.mediaDevices){r.textContent='Camera blocked: see the setup guide (Scan Station on the gym Wi-Fi).';}
else navigator.mediaDevices.getUserMedia({video:{facingMode:'user'},audio:false}).then(s=>{v.srcObject=s;v.play();requestAnimationFrame(tick);})
 .catch(()=>{r.textContent='Camera blocked: allow the camera for this page.'});
</script></body></html>"""

class Handler(BaseHTTPRequestHandler):
    def _term(self):
        ip = self.client_address[0]
        return next((t for t in CFG["terminals"] if str(t.get("ip", "")).split(":")[0] == ip), None)

    def _html(self, data, status=200, headers=()):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _go(self, where, headers=()):
        self.send_response(303)
        self.send_header("Location", where)
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()

    def _staff_post(self, body):
        form = urllib.parse.parse_qs(body.decode("utf-8", "ignore"))
        ip = self.client_address[0]
        if self.path.startswith("/open/pin"):
            who = check_pin(ip, (form.get("pin") or [""])[0])
            if who == "LOCKED":
                return self._html(pin_page("Too many wrong PINs. Try again in 5 minutes."))
            if not who:
                return self._html(pin_page("That PIN is not right."))
            token = secrets.token_urlsafe(24)
            with STAFF_LOCK:
                SESSIONS[token] = (who, time.time() + SESSION_HOURS * 3600)
            return self._go("/open", [("Set-Cookie", f"gp_staff={token}; Max-Age={SESSION_HOURS * 3600}; "
                                                     "Path=/open; HttpOnly; SameSite=Strict")])
        who = session_name(self.headers.get("Cookie"))
        if not who:
            return self._go("/open")
        doors = entry_doors()
        if self.path.startswith("/open/cash"):
            code = (form.get("c") or [""])[0].upper()
            m = next((m for m in (_read_json(ROSTER_FILE, {}) or {}).get("members") or []
                      if (m.get("code") or "").upper() == code), None)
            try:
                amt = int(float((form.get("amt") or ["0"])[0]))
            except ValueError:
                amt = 0
            if not m or not 0 < amt <= 10_000_000:
                return self._html(door_page(who, "Type the amount in naira.", err=True))
            queue_local({"code": m["code"], "cash": amt, "by": who, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            return self._html(door_page(who, f"₦{amt:,} cash from {m.get('name') or m['code']} saved. Confirm it in "
                                             "GymPulse AI (Check-in) when the internet is back."))
        if self.path.startswith("/open/member"):
            code = (form.get("c") or [""])[0].upper()
            m = next((m for m in (_read_json(ROSTER_FILE, {}) or {}).get("members") or []
                      if (m.get("code") or "").upper() == code), None)
            if not m or not doors:
                return self._go("/open")
            if (form.get("a") or ["in"])[0] == "ck":          # check in only: the visit, no door
                queue_local({"code": m["code"], "door": "Front desk", "allowed": True, "by": who,
                             "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
                return self._html(door_page(who, f"{m.get('name') or m['code']} checked in."))
            if open_door(doors[0], who, {"code": m["code"], "name": m.get("name") or m["code"]}):
                return self._go("/open")
            return self._html(door_page(who, "The door terminal didn't answer. Check it has power and is on the "
                                             "Wi-Fi, or use the exit button.", err=True))
        try:
            term = doors[int((form.get("d") or ["0"])[0])]
        except (ValueError, IndexError):
            return self._go("/open")
        if open_door(term, who):
            return self._go("/open")                     # a page refresh won't open the door again
        return self._html(door_page(who, "The door terminal didn't answer. Check it has power and is on the "
                                         "Wi-Fi, or use the exit button.", err=True))

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path.startswith("/open/"):
            return self._staff_post(body)
        if self.path.startswith("/scan/check"):                 # the Scan Station tablet on the gym Wi-Fi
            try:
                code = str((json.loads(body.decode("utf-8") or "{}") or {}).get("code") or "")[:64]
            except ValueError:
                code = ""
            out = json.dumps(scan_check(code) if code else {"allow": False, "reason": "No code"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(out)
            return

        term = self._term()
        if not term:
            self.send_error(403, "Unregistered terminal")
            return
        if CFG.get("mode") == "remote":
            try:
                expected_path = callback_path(CFG)
            except Exception:
                expected_path = ""
            if not expected_path or self.path.split("?", 1)[0] != expected_path:
                self.send_error(404, "Unknown Hikvision callback path")
                return

        _, ev = find_event(body, self.headers.get("Content-Type", ""))
        if CFG["mode"] == "remote" and ev and str(ev.get("remoteCheck", "")).strip().lower() in ("true", "1"):
            # Hikvision's synchronous ISAPIListen mode expects the RemoteCheck JSON in this HTTP response.
            # Sending an empty 200 and doing a later PUT can exceed the terminal's verification timeout.
            response = handle(term, ev) or {"RemoteCheck": {"serialNo": int(ev.get("serialNo") or 0),
                                                              "checkResult": "failed"}}
            out = json.dumps(response, separators=(",", ":")).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(out)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(out)
            return

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"statusCode":1,"statusString":"OK"}')
        if not ev:
            return
        if CFG["mode"] != "remote":
            key = (term["ip"], ev.get("serialNo"))
            with SEEN_LOCK:
                if ev.get("serialNo") is not None and key in SEEN:
                    return
                SEEN[key] = True
                if len(SEEN) > 5000:
                    SEEN.clear()
            queue_event(term, ev)

    def do_GET(self):
        if self.path.startswith("/scan/jsqr.js"):
            ensure_jsqr()
            data = open(JSQR_FILE, "rb").read() if os.path.exists(JSQR_FILE) else b"alert('Connect this computer to the internet once to finish setting up the Scan Station.')"
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.end_headers()
            self.wfile.write(data)
            return
        if self.path.startswith("/scan"):
            return self._html(SCAN_PAGE.encode("utf-8"))
        if self.path.startswith("/open/lock"):
            m = re.search(r"gp_staff=([A-Za-z0-9_\-]+)", self.headers.get("Cookie") or "")
            if m:
                with STAFF_LOCK:
                    SESSIONS.pop(m.group(1), None)
            return self._go("/open", [("Set-Cookie", "gp_staff=; Max-Age=0; Path=/open; HttpOnly; SameSite=Strict")])
        if self.path.startswith("/open"):
            who = session_name(self.headers.get("Cookie"))
            q = (urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("q") or [""])[0][:60]
            return self._html(door_page(who, q=q) if who else pin_page())
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"GymPulse AI door bridge is running")

    def log_message(self, *args):
        pass


def main():
    global CFG
    CFG = load_config()
    if "door-access?key=" not in CFG.get("gympulse_link", ""):
        sys.exit("Put your GymPulse door link in bridge_config.json (Settings -> Check-in devices -> Door access).")
    port = int(CFG["listen_port"])
    CFG.setdefault("unlock_duration_seconds", 3)
    for term in CFG["terminals"]:
        configure_unlock_duration(term)
        if CFG["mode"] == "remote":
            configure_hikvision_terminal(term, CFG, isapi, isapi_xml, log)
    threading.Thread(target=sync_loop if CFG["mode"] != "remote" else roster_loop, daemon=True).start()
    threading.Thread(target=send_loop, daemon=True).start()        # entries and staff openings
    if CFG.get("public_key"):
        threading.Thread(target=command_loop, daemon=True).start()  # "Open door and check in" from GymPulse AI
        threading.Thread(target=face_loop, daemon=True).start()     # faces scanned in the member app
    if staff_list():
        log.info("Staff can open the door at http://<this computer's IP>:%s/open on the gym's Wi-Fi", port)
    log.info("GymPulse AI door bridge (%s mode) listening on port %s for %d terminal(s)", CFG["mode"], port,
             len(CFG["terminals"]))
    threading.Thread(target=ensure_jsqr, daemon=True).start()   # the Scan Station's QR reader, kept here
    log.info("Scan Station for a tablet on the gym's Wi-Fi: http://<this computer's IP>:%s/scan", port)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
