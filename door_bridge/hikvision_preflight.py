#!/usr/bin/env python3
"""Read-only preflight checks for a GymPulse AI Hikvision bridge installation.

This tool does not open doors, change terminal settings, enrol users, or print secrets.
Run it on the same LAN computer that will run gympulse_hikvision_bridge.py.
Python 3.8+, standard library only.
"""
import argparse
import json
import os
import sys
import urllib.request
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gympulse_hikvision_bridge as bridge


def check_config(path):
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    problems, notes = [], []
    link = str(cfg.get("gympulse_link") or "")
    if not link.startswith("https://") or "/functions/v1/door-access?key=" not in link:
        problems.append("gympulse_link must be the HTTPS GymPulse AI door-access URL with its device key.")
    key = (urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("key") or [""])[0]
    if len(key) < 16:
        problems.append("GymPulse AI device key is missing or too short.")
    mode = cfg.get("mode", "sync")
    if mode not in ("sync", "remote"):
        problems.append("mode must be 'sync' or 'remote'.")
    offline = cfg.get("when_offline", "deny")
    if offline not in ("deny", "allow"):
        problems.append("when_offline must be 'deny' or 'allow'.")
    if offline == "allow":
        notes.append("OFFLINE ACCESS IS FAIL-OPEN: review and approve this policy before use.")
    if mode == "sync":
        notes.append("Sync mode uses terminal-cached validity dates; it is not a live GymPulse AI decision on every entry.")
    else:
        notes.append("Remote mode requires Remote Verification and the event callback configured on the terminal.")
    terminals = cfg.get("terminals") or []
    if not terminals:
        problems.append("No terminals configured.")
    for i, term in enumerate(terminals, 1):
        for key in ("ip", "user", "password"):
            if not str(term.get(key) or "").strip():
                problems.append("Terminal %d is missing %s." % (i, key))
    return cfg, problems, notes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=os.path.join(HERE, "bridge_config.json"))
    args = parser.parse_args()
    try:
        cfg, problems, notes = check_config(args.config)
    except (OSError, ValueError) as exc:
        print("CONFIG: FAIL - %s" % exc)
        return 2

    print("GymPulse AI Hikvision preflight (read-only)")
    print("Mode: %s | Offline policy: %s | Terminals: %d" %
          (cfg.get("mode", "sync"), cfg.get("when_offline", "deny"), len(cfg.get("terminals") or [])))
    for note in notes:
        print("NOTE: " + note)
    for problem in problems:
        print("FAIL: " + problem)

    if problems:
        return 2

    link = cfg["gympulse_link"]
    try:
        req = urllib.request.Request(link + "&action=roster", headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if not payload.get("ok"):
            print("GymPulse API: FAIL - door link rejected.")
            return 2
        print("GymPulse API: PASS - device link accepted; %d roster records available." %
              len(payload.get("members") or []))
    except Exception as exc:
        print("GymPulse API: FAIL - unable to reach or authenticate with door service (%s)." % exc)
        return 2

    failures = 0
    for term in cfg.get("terminals") or []:
        label = "%s (%s)" % (term.get("door", "Door"), term.get("ip"))
        status, info = bridge.isapi(term, "GET", "/ISAPI/System/deviceInfo", timeout=5)
        if not 200 <= status < 300:
            print("%s: FAIL - ISAPI device-info request failed (HTTP %s)." % (label, status or "no response"))
            failures += 1
            continue
        model = str(info.get("model") or "model not reported")
        fw = str(info.get("firmwareVersion") or "firmware not reported")
        print("%s: PASS - %s; %s." % (label, model, fw))
        dstatus, xml = bridge.isapi_xml(term, "GET", "/ISAPI/AccessControl/Door/param/1", timeout=5)
        if 200 <= dstatus < 300 and "<openDuration" in xml:
            print("%s: PASS - Door 1 openDuration is readable." % label)
        else:
            print("%s: WARN - Door 1 openDuration could not be verified; check it in the terminal UI." % label)
        if cfg.get("mode", "sync") == "remote":
            print("%s: ACTION REQUIRED - verify Remote Verification callback and decision round-trip on the actual terminal." % label)
        else:
            print("%s: NOTE - local roster sync mode; test expiry/revocation propagation and stale-cache policy." % label)

    if failures:
        return 2
    print("Preflight complete. This is not a door-unlock test or a Bluetooth compatibility test.")
    print("Bluetooth phone credentials, fingerprint module presence, lock wiring, egress and real access decisions require separate confirmation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
