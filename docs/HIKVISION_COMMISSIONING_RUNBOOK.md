# Hikvision commissioning runbook

This runbook separates checks that can be performed in software from work that requires the exact terminal, its firmware, a qualified installer or Hikvision's integration team.

## Before visiting the gym

1. Confirm the terminal label, exact SKU, serial number, firmware and installed modules with the distributor. The fingerprint reader must be physically fitted if fingerprint is part of the sale.
2. Obtain the distributor's written answers on Bluetooth phone credentials:
   - Is there a supported third-party SDK/API for issuing, mapping and revoking mobile credentials?
   - Can the SDK be embedded in GymPulse AI's own iOS and Android apps without requiring Hik-Connect?
   - Does it support background operation, a locked phone and force-closed app behaviour on both platforms?
   - What is the minimum reliable proximity and can it be tuned to approximately 30–60 cm?
   - What works offline, what licensing is required, and what exact event/identity is returned to a third-party system?
3. Confirm whether remote verification is supported by the delivered firmware and get the exact terminal-side configuration steps and callback payload format.
4. Confirm the lock type, relay/controller arrangement, door contact, exit button, power-loss behaviour and emergency egress with the installer.
5. Agree the gym's offline access policy. The bridge defaults to deny when remote GymPulse AI verification is unavailable. Do not change to allow without the owner's explicit approval and a documented stale-cache limit.

## Software preflight

Run on the always-on bridge computer, on the same trusted LAN as the terminal:

```sh
python3 hikvision_preflight.py --config bridge_config.json
```

The preflight is read-only. It checks the configuration, the GymPulse AI device link, terminal ISAPI reachability and whether Door 1's unlock-duration setting can be read. It does not unlock the door, change settings, enrol biometrics or certify Bluetooth.

## Select the access mode deliberately

### Sync mode
- Bridge periodically downloads the GymPulse AI roster and writes member validity dates to the terminal.
- Terminal makes its own local access decision.
- Offline entry may continue using the last successfully synchronised roster.
- Membership changes made during an outage cannot reach the terminal until connectivity returns.
- This is not a fresh GymPulse AI decision for every authentication.

### Remote mode
- Terminal sends an authentication event to the bridge.
- Bridge calls the GymPulse AI door-access endpoint for the current decision.
- Bridge returns the allow/deny result to the terminal through the Hikvision remote-check API.
- It depends on the terminal's supported remote-verification mode and a working bridge/network/GymPulse service.
- The current code path must be verified on the exact terminal firmware before production use.

## Commissioning sequence

1. Install and wire the physical door hardware — distributor/qualified installer only.
2. Reserve stable LAN addresses for terminal and bridge computer; do not expose the terminal's ISAPI interface to the public internet.
3. Confirm system time and Africa/Lagos time zone.
4. Change default terminal credentials; provide them to the GymPulse AI operator securely, not in chat or source control.
5. Run the read-only preflight and resolve all failures.
6. Confirm remote verification mode and event callback settings with Hikvision if live authorisation is selected.
7. Verify the 2–3 second Door 1 relay release setting against the actual lock and door closer. It is a relay duration, not the door's physical closing time.
8. Enrol one consenting test member per supported credential method and verify identity-to-member mapping.
9. Test allow, deny, expiry, suspension, revoked credential, wrong branch/door, duplicate event, service timeout and network loss.
10. Test the exit button and emergency egress with the installer. Egress must not depend on GymPulse AI, the bridge computer or the internet.
11. Confirm that allowed entries create one attendance record and denied entries create no attendance.
12. Record firmware, bridge version, mode, offline policy, enabled credentials and test outcomes; obtain gym-owner sign-off.

## Required acceptance matrix

| Scenario | Expected |
|---|---|
| Active member, each enabled method | One authorised entry and one attendance record |
| Expired/frozen/suspended member | Denied and reason logged |
| Revoked/unmapped credential | Denied |
| Wrong gym/branch/door | Denied |
| Repeated event | No duplicate attendance |
| GymPulse service unavailable in remote mode | Follows approved fail-closed/offline policy |
| Bridge computer unavailable | Documented behaviour; no assumed live decision |
| Internet restored | Pending sync-mode events reconcile once |
| Staff override | Authorised staff only; identity and reason logged |
| Exit button / emergency egress | Works independently of network and software |

## Not yet certifiable from source code alone

- Real door relay actuation and automatic relocking.
- Actual face/fingerprint recognition on the supplied hardware.
- Third-party Bluetooth credential provisioning and phone background behaviour.
- Bluetooth proximity in the intended 30–60 cm range.
- Emergency egress and power-failure behaviour.
- Actual remote-verification event/decision round-trip on the delivered firmware.

A successful software preflight is not a production go-live approval.
