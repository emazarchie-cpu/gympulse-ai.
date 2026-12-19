"""Capability-checked Hikvision ISAPI remote-verification setup.

Implements the DS-K1T673 Value Series guide's ISAPI listening flow. It configures
"face recognition or card swipe" (remoteCheckVerifyMode=6) when the terminal lists it,
else face recognition (2). The guide's remote-verification enum documents face/card/QR
combinations, not fingerprint or Bluetooth phone credentials.
"""
from __future__ import annotations

import hashlib
import ipaddress
import socket
import xml.etree.ElementTree as ET
from urllib.parse import parse_qs, urlparse

NS = "http://www.isapi.org/ver20/XMLSchema"
ET.register_namespace("", NS)


def _tag(name: str) -> str:
    return f"{{{NS}}}{name}"


def _local(node):
    return node.tag.rsplit("}", 1)[-1] if isinstance(node.tag, str) else ""


def _find(node, name):
    if isinstance(node, dict):
        for key, value in node.items():
            if key.rsplit("}", 1)[-1] == name:
                return value
            found = _find(value, name)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _find(value, name)
            if found is not None:
                return found
    return None


def _truth(value):
    return value is True or str(value).strip().lower() in {"true", "1", "yes"}


def _options(capability, field):
    value = _find(capability, field)
    if isinstance(value, dict):
        return value.get("@opt") or value.get("opt") or []
    return []


def callback_path(cfg):
    link = str(cfg.get("gympulse_link") or "")
    key = (parse_qs(urlparse(link).query).get("key") or [""])[0]
    if len(key) < 16:
        raise ValueError("GymPulse door link does not contain a valid device key")
    token = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
    return f"/hikvision/events/{token}"


def callback_ip(term, cfg):
    configured = str(cfg.get("callback_host") or "").strip()
    if configured:
        return str(ipaddress.ip_address(configured))
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect((str(term["ip"]), int(term.get("port") or 80)))
        return sock.getsockname()[0]
    finally:
        sock.close()


def _host_xml(root):
    for child in root:
        if _local(child) == "HttpHostNotification":
            yield child


def build_host_xml(existing_xml, host_id, host_ip, port, path):
    """Preserve other configured hosts and install/update the GymPulse callback."""
    root = ET.fromstring(existing_xml)
    hosts = list(_host_xml(root))
    target = None
    for host in hosts:
        ident = next((c.text for c in host if _local(c) == "id"), "")
        url = next((c.text for c in host if _local(c) == "url"), "")
        if ident == str(host_id) or url == path:
            target = host
            break
    if target is None:
        target = ET.SubElement(root, _tag("HttpHostNotification"))
    fields = {
        "id": str(host_id), "url": path, "protocolType": "HTTP",
        "parameterFormatType": "JSON", "addressingFormatType": "ipaddress",
        "ipAddress": host_ip, "portNo": str(int(port)),
        "httpAuthenticationMethod": "none", "enabled": "true",
        "method": "POST", "contentType": "multipart",
        "pictureAttachEnabled": "false", "checkResponseEnabled": "true",
    }
    for name, value in fields.items():
        node = next((c for c in target if _local(c) == name), None)
        if node is None:
            node = ET.SubElement(target, _tag(name))
        node.text = value
    sub = next((c for c in target if _local(c) == "SubscribeEvent"), None)
    if sub is None:
        sub = ET.SubElement(target, _tag("SubscribeEvent"))
    mode = next((c for c in sub if _local(c) == "eventMode"), None)
    if mode is None:
        mode = ET.SubElement(sub, _tag("eventMode"))
    mode.text = "list"
    event_list = next((c for c in sub if _local(c) == "EventList"), None)
    if event_list is None:
        event_list = ET.SubElement(sub, _tag("EventList"))
    for child in list(event_list):
        event_list.remove(child)
    event = ET.SubElement(event_list, _tag("Event"))
    ET.SubElement(event, _tag("type")).text = "AccessControllerEvent"
    return ET.tostring(root, encoding="unicode", xml_declaration=True)


def configure_terminal(term, cfg, isapi, isapi_xml, logger):
    """Configure a device only when its reported capabilities match the documented flow."""
    if str(cfg.get("mode", "remote")).lower() != "remote":
        return False
    status, caps = isapi(term, "GET", "/ISAPI/AccessControl/capabilities?format=json", timeout=5)
    if not (200 <= status < 300) or not _truth(_find(caps, "isSupportRemoteCheck")):
        logger.warning("%s: remote verification is not advertised by this firmware; manual setup required", term.get("ip"))
        return False
    if not _truth(_find(caps, "isSupportAcsCfg")):
        logger.warning("%s: AcsCfg is not supported; refusing to claim live GymPulse authorisation", term.get("ip"))
        return False

    status, acs_cap = isapi(term, "GET", "/ISAPI/AccessControl/AcsCfg/capabilities?format=json", timeout=5)
    if not (200 <= status < 300):
        logger.warning("%s: cannot read AcsCfg capabilities", term.get("ip"))
        return False
    verify_modes = _options(acs_cap, "remoteCheckVerifyMode")
    channels = _options(acs_cap, "checkChannelType")
    listen_modes = _options(acs_cap, "remoteCheckWithISAPIListen")
    # remoteCheckVerifyMode, from the ISAPI guide (10.16.2.2.1): 2 = face recognition,
    # 6 = face recognition or card swipe. Cards must be checked with GymPulse AI too, or a card
    # added on the terminal would keep opening the door after the member's plan ends.
    modes = {str(m) for m in verify_modes}
    if not verify_modes or "6" in modes:
        verify_mode = 6
    elif "2" in modes:
        verify_mode = 2
        logger.warning("%s: this firmware can only check faces with GymPulse AI; cards here are checked "
                       "by the terminal alone, so don't add cards to this terminal", term.get("ip"))
    else:
        logger.warning("%s: firmware lists neither face (2) nor face-or-card (6) remote verification", term.get("ip"))
        return False
    if channels and "ISAPIListen" not in channels:
        logger.warning("%s: firmware does not list the ISAPIListen channel", term.get("ip"))
        return False
    if listen_modes and "sync" not in listen_modes:
        logger.warning("%s: firmware does not support synchronous ISAPI listening", term.get("ip"))
        return False

    status, current = isapi(term, "GET", "/ISAPI/AccessControl/AcsCfg?format=json", timeout=5)
    if not (200 <= status < 300):
        logger.warning("%s: cannot read current AcsCfg", term.get("ip"))
        return False
    payload = dict(current.get("AcsCfg") or {})
    payload.update({
        "remoteCheckDoorEnabled": True,
        "checkChannelType": "ISAPIListen",
        "needDeviceCheck": True,
        "remoteCheckTimeout": 5,
        "remoteCheckVerifyMode": verify_mode,
        "offlineDevCheckOpenDoorEnabled": False,
        "remoteCheckUserTypeList": ["normal"],
        "remoteCheckWithISAPIListen": "sync",
    })
    try:
        path = callback_path(cfg)
        host_ip = callback_ip(term, cfg)
    except Exception as exc:
        logger.warning("%s: cannot determine GymPulse callback address (%s)", term.get("ip"), exc)
        return False
    status, current_xml = isapi_xml(term, "GET", "/ISAPI/Event/notification/httpHosts", timeout=5)
    if not (200 <= status < 300) or not current_xml.strip():
        logger.warning("%s: cannot read existing HTTP listening hosts; not overwriting device configuration", term.get("ip"))
        return False
    try:
        root = ET.fromstring(current_xml)
        existing = list(_host_xml(root))
        same = next((h for h in existing if any(_local(c) == "url" and c.text == path for c in h)), None)
        if same is not None:
            host_id = next((c.text for c in same if _local(c) == "id"), "1")
        else:
            used = {next((c.text for c in h if _local(c) == "id"), "") for h in existing}
            if existing:
                logger.warning("%s: an HTTP listening host already exists; refusing to replace it automatically", term.get("ip"))
                return False
            host_id = "1" if "1" not in used else str(max([int(x) for x in used if str(x).isdigit()] + [0]) + 1)
        updated = build_host_xml(current_xml, host_id, host_ip, int(cfg.get("listen_port", 8099)), path)
    except Exception as exc:
        logger.warning("%s: could not prepare HTTP listening host (%s)", term.get("ip"), exc)
        return False
    status, reply_xml = isapi_xml(term, "PUT", "/ISAPI/Event/notification/httpHosts", xml=updated, timeout=6)
    if not 200 <= status < 300:
        logger.warning("%s: Hikvision rejected HTTP listening host (%s)", term.get("ip"), reply_xml[:300])
        return False
    # Activate remote verification only after the callback listener has been saved successfully.
    status, reply = isapi(term, "PUT", "/ISAPI/AccessControl/AcsCfg?format=json", {"AcsCfg": payload}, timeout=6)
    if not (200 <= status < 300) or str(reply.get("statusCode", 1)) != "1":
        logger.warning("%s: Hikvision rejected AcsCfg (%s); listener is saved but remote verification remains unconfirmed",
                       term.get("ip"), reply)
        return False
    logger.info("%s: configured ISAPIListen sync remote verification; callback %s:%s%s (%s)",
                term.get("ip"), host_ip, cfg.get("listen_port", 8099), path,
                "face or card" if verify_mode == 6 else "face only")
    return True
