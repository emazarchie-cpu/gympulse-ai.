# GymPulse AI software setup guide — Hikvision DS-K1T673DBWFX-QR

## Purpose and responsibility split

This guide is for a GymPulse AI-supported software setup on the **Hikvision DS-K1T673DBWFX-QR**. It is not a guide for physically installing or wiring the door.

**The distributor / qualified access-control installer is responsible for:**
- Supplying the exact terminal, confirming the included modules and current firmware.
- Mounting the terminal and installing/wiring the electric lock, power supply, exit button, door contact and any required controller.
- Testing safe egress, fire/life-safety behaviour and the physical door hardware.
- Providing GymPulse AI with the terminal's LAN details, administrator access (through a secure handover), firmware version and installation details.

**GymPulse AI is responsible for the software setup:**
- Configuring the terminal's network/software settings with the distributor's cooperation.
- Connecting the terminal to the GymPulse AI integration/bridge.
- Mapping terminal identities to GymPulse AI member records.
- Configuring and testing membership-based access decisions, event reporting and synchronisation.
- Training the gym owner/staff on normal operation and escalation.

The gym owner supplies the member data and confirms the gym's access rules. GymPulse AI must not ask its customer to wire mains power, locks or door hardware.

## 1. Confirm the exact model and hardware before booking setup

The device label and invoice must state:

`DS-K1T673DBWFX-QR`

Use the official model datasheet and the DS-K1T673 Series User Manual for the delivered firmware. The published model specifications list face recognition, fingerprint, Bluetooth and QR-code functionality, ISAPI/ISUP and TCP/IP. Fingerprint capacity is specified as 10,000 **with the fingerprint module**. Do not infer from the model name alone that every required peripheral is included.

Before the distributor ships or installs the device, obtain written confirmation of:
- Exact model, serial number and firmware version.
- Fingerprint module part number and confirmation that it is fitted and working.
- Bluetooth phone-authentication workflow: mobile app/SDK, credential provisioning and revocation, third-party integration interface, and offline behaviour.
- QR functionality and the exact QR module/configuration required for this SKU.
- Whether GymPulse AI can receive each authentication attempt and return an allow/deny decision using a documented interface.
- Whether the terminal supports the remote-verification settings described in the DS-K1T673 Series User Manual on the supplied firmware.
- Which lock/controller output is used and whether the terminal directly controls the lock or signals an external controller.

**Do not advertise or enable a credential method as GymPulse AI-supported until the complete credential-to-door-to-GymPulse event flow has passed a test on this exact model and firmware.** Hardware support listed by Hikvision does not, by itself, prove that GymPulse AI's current bridge supports that method.

## 2. Intended GymPulse AI access model

GymPulse AI is the source of truth for a member's membership status and access policy. The terminal identifies the person/credential; it must not independently decide that a membership is paid merely because a credential is enrolled.

The intended online flow is:

1. A member presents an enabled credential at the Hikvision terminal (face, fingerprint, Bluetooth phone credential, or QR only where the gym has explicitly enabled the QR workflow).
2. The terminal sends the authentication/identity information to the configured GymPulse AI verification service using the supported Hikvision remote-verification integration.
3. GymPulse AI securely identifies the member and validates the gym, branch, terminal/door and credential.
4. GymPulse AI evaluates the current membership and gym access rules.
5. GymPulse AI returns an explicit allow or deny result to the terminal within the configured timeout.
6. On allow, the terminal/access controller actuates the door relay. On deny, the door remains locked.
7. GymPulse AI records the decision and reason. A successful entry creates one attendance/check-in record; denied attempts are recorded without creating attendance.

The door must not unlock simply because face/fingerprint/phone/QR recognition succeeded. Recognition establishes identity; GymPulse AI decides eligibility.

## 3. Access rules GymPulse AI must apply

The same policy must apply regardless of the enabled authentication method:
- Active membership: allow if the plan, branch and time permissions permit entry.
- Expired membership: deny, subject only to a grace period explicitly configured by the gym.
- Frozen or suspended membership: deny.
- Cancelled membership: apply the effective cancellation date and agreement rules.
- Restricted outstanding balance: apply the gym's configured restriction.
- Time/day-limited membership: enforce allowed days and hours.
- Wrong gym, branch, door or unrecognised member: deny.
- Revoked credential: deny.
- Staff override: available only to authorised staff, with staff identity, reason and timestamp logged.
- Exit: preserve safe egress independently of member authentication and cloud availability.

The access decision should be auditable, tenant-isolated and protected against replay or duplicate events. A repeated event from the same access attempt must not create multiple attendance records.

## 4. Distributor's physical installation and handover

The distributor/installer completes the physical work before GymPulse AI's software commissioning appointment.

Ask the distributor to:
1. Mount the terminal at the agreed entry point and install the compatible lock/controller.
2. Wire and test the exit button and door contact.
3. Provide a safe mechanical/emergency egress method and confirm power-loss behaviour.
4. Connect the terminal by Ethernet to the gym's trusted LAN where possible.
5. Reserve a fixed IP address for the terminal and provide the subnet/gateway details.
6. Ensure the GymPulse AI bridge computer (if required by the deployed integration mode) is on the same trusted LAN and can reach the terminal.
7. Confirm the terminal's web interface is reachable from that computer.
8. Hand over the model, serial number, firmware, module part numbers, IP details and administrator access securely.

Do not expose the terminal's web interface or ISAPI port directly to the public internet. Use the approved secure GymPulse AI connection method. Change default passwords and keep administrator credentials private.

## 5. GymPulse AI software commissioning

This section is completed by GymPulse AI, not by the customer.

### 5.1 Device preparation

- Verify the model and firmware against the commissioning record.
- Confirm date/time/time zone (Nigeria: West Africa Time, UTC+01:00).
- Confirm stable network reachability and DNS/time synchronisation as required.
- Set a strong unique device administrator password and store credentials securely.
- Confirm the door number/relay mapping with the installer.
- Confirm the terminal's firmware exposes the required remote-verification settings and API/event behaviour.

### 5.1.1 Short unlock window and automatic relocking

The GymPulse AI bridge targets a **3-second unlock window** on Door 1 (configurable to 2 seconds). This is the time the lock relay is released after a successful authentication; it is not a promise that the physical door will close within 2–3 seconds.

- The bridge reads `/ISAPI/AccessControl/Door/param/1`, changes only `openDuration`, and writes the existing Door 1 parameters back. Other door settings are preserved.
- The default is `"unlock_duration_seconds": 3`. Set it to `2` in `bridge_config.json` if the installer confirms that two seconds gives members enough time to operate the door. Only 2 or 3 is accepted.
- The setting is terminal-level, so it applies to successful face, fingerprint and supported Bluetooth authentication that actuates this same door relay. It does not implement Bluetooth credentials or proximity detection.
- If the terminal rejects the ISAPI parameter update, set it on the device/web interface under **Access Control → Parameter Settings → Door Parameters → Open Duration**, then save. Hikvision documents an available range of 1–255 seconds; use 2–3 seconds only after a supervised test.
- The installer must verify the door closer, door contact and **Lock Door when Door Closed** behaviour (where supported). The physical door must close fully and the lock must re-engage. Keep a separate door-open-timeout alarm for a door that is held open; do not confuse that alarm duration with the unlock window.
- Test with real users and the actual lock. If the member cannot reliably open the door before the relay relocks, increase the setting rather than weakening safe access or egress.

**Bluetooth proximity is separate:** target the closest reliable supported setting (approximately 30–60 cm if the terminal's Bluetooth workflow exposes that range). Do not use a 2-metre trigger for this installation. The exact range and background/locked-phone behaviour still require confirmation from Hikvision's supported SDK and real-device testing.

### 5.2 Remote verification configuration

The supplied ISAPI Face Recognition Terminals Value Series guide documents **Remote Verification in ISAPI listening mode**. The device posts an `AccessControllerEvent` with `remoteCheck=true` to a configured listening host. In synchronous mode, the platform must return the `RemoteCheck` JSON body in that same HTTP response. The response's `serialNo` must match the event and `checkResult` must be `success` or `failed`. The guide documents a remote-verification timeout range of 1–10 seconds and the `ISAPIListen` channel.

**Bridge setup implemented from the supplied guide:** when the bridge starts in `remote` mode, it now:
1. Reads `/ISAPI/AccessControl/capabilities` and refuses setup unless the firmware reports `isSupportRemoteCheck` and `isSupportAcsCfg`.
2. Reads the AcsCfg capabilities and checks that the firmware exposes the required ISAPI listening mode.
3. Reads the current HTTP listening-host list. It creates the GymPulse listener only when no other host is configured, or updates the existing GymPulse callback. It will not silently replace another platform's host.
4. Configures the listener for multipart POST delivery of `AccessControllerEvent` only, with picture attachments disabled.
5. Configures AcsCfg for `checkChannelType=ISAPIListen`, synchronous response, local device credential verification, a 5-second timeout, remote verification mode 6 (face recognition or card swipe) when the terminal lists it, otherwise mode 2 (face recognition), normal users, and offline device unlock disabled.
6. Receives the event at the bridge's tokenised callback path, asks the GymPulse AI `door_check` service to evaluate current membership/access rules, and returns the matching `RemoteCheck` result synchronously in the HTTP response. A timeout or unavailable GymPulse decision is denied by default.

The callback uses the bridge computer's LAN address (auto-detected from its route to the terminal); set `callback_host` in `bridge_config.json` if the computer has multiple network interfaces. The terminal and bridge must be able to communicate on the same trusted LAN. Allow inbound TCP on the configured `listen_port` (default 8099) from the terminal's LAN IP in the bridge computer's firewall; do not create a public port-forward. The callback uses HTTP with a per-gym tokenised path and source-IP matching; do not expose the terminal or bridge listener to the public internet. If the terminal already has another HTTP listening host configured, the bridge deliberately stops short of overwriting it; resolve that configuration with the gym's installer first.

**Important credential limitation from the supplied guide:** the documented `remoteCheckVerifyMode` values cover face, card and QR combinations. Mode `2` is face recognition only; mode `6` is face recognition or card swipe, which the setup picks when offered so cards are checked with GymPulse AI too. The guide does not document a fingerprint-only remote-verification mode. Although the terminal has separate fingerprint-management APIs, that alone does not prove fingerprint attempts can be sent through the same live GymPulse authorisation round-trip. Do not enable fingerprint as a production entry method until the supplied firmware is shown to emit a remote-check event for fingerprint and the complete allow/deny test passes. Bluetooth phone credentials are not covered by this ISAPI guide and remain unimplemented pending Hikvision's third-party SDK/API documentation.

This is code-level integration, not proof of compatibility with every terminal firmware. The exact event payload, response timing, terminal configuration acceptance and physical unlock must pass on the supplied DS-K1T673DBWFX-QR before commissioning. The existing sync mode remains a separate cached-date fallback and is not equivalent to a fresh GymPulse AI decision for every entry.

### 5.3 Member and credential mapping

- Use a stable GymPulse AI member identifier as the terminal's employee/person number where supported by the integration.
- Ensure the mapping is unique within the gym and cannot collide across tenants.
- Enrol only the credential methods confirmed and enabled for that installation.
- Keep biometric templates on the terminal where the Hikvision design supports local template storage; do not export or store raw biometric images in GymPulse AI.
- Ensure member suspension, expiry, deletion and credential revocation are reflected in the access system.

### 5.4 Authentication methods

**Face recognition:** enrol the member on the terminal using the Hikvision procedure and map the terminal person number to the GymPulse AI member record.

**Fingerprint:** first confirm the fingerprint module is installed and operational. The supplied ISAPI guide documents fingerprint enrolment/management endpoints, but its documented remote-verification mode enum does not include a fingerprint-only mode. Do not allow fingerprint to unlock a production door under GymPulse-controlled live access until this exact firmware demonstrably emits a `remoteCheck=true` event for fingerprint and the GymPulse allow/deny response is proven end to end.

**Bluetooth phone authentication:** obtain the vendor's documented app/SDK flow. GymPulse AI must be able to associate and revoke the phone credential, receive the correct member identity and apply the same membership rules. The current bridge source has no Bluetooth-specific phone-credential implementation; this method is not production-ready until developed and tested.

**QR code:** the exact -QR model lists QR support. Enable this only if the gym chooses to offer QR as an additional member credential and GymPulse AI has a secure, member-bound QR flow integrated with the terminal. Prefer short-lived, signed, non-reusable tokens; do not use a static QR code as proof of an active membership. If this integration is not available, leave QR authentication disabled.

**Cards / RFID / key fobs:** not part of the intended GymPulse AI member access experience. Do not issue or configure them as the normal member method.

## 6. Online and automatic offline behaviour

### Online (normal operating mode)

The preferred flow is terminal → local bridge → GymPulse AI verification service → current membership/access decision → synchronous result to terminal → door relay. The local bridge also refreshes and atomically stores the latest verified GymPulse AI membership/access roster every few minutes.

### Internet or GymPulse AI service unavailable

The bridge detects an unavailable live decision when the GymPulse AI request times out, cannot connect, or receives a server-side service error. It automatically switches that access attempt to the locally cached roster; no staff action or manual mode switch is required. When the next live request succeeds, the bridge automatically resumes cloud verification. The local roster refresh loop also continues retrying in the background.

Automatic cached access is governed by the existing **When GymPulse AI is unreachable** setting in Hikvision device settings:
- **Use locally cached permissions:** automatic failover is enabled.
- **Deny entry:** fail closed when the live service is unavailable.

This is a one-time access-policy choice, not a manual online/offline switch. The downloaded bridge configuration carries the selected policy. The local cache has a default maximum age of **96 hours (four days)** (`offline_cache_max_age_hours`). This is deliberately longer than a typical two- or three-day Nigerian internet outage. If the cache is missing, invalid, or older than the configured limit, the bridge denies entry. The age limit can be adjusted in the local `bridge_config.json`; agree the value with the gym owner. The bridge does not use a stale snapshot indefinitely.

For a cached decision, the bridge checks the member's last synchronised non-plan access verdict and membership end date against the current Lagos date, then evaluates plan day/hour restrictions locally at the time of the attempt. Expired, suspended, frozen, stopped, unknown or out-of-hours members are denied. A renewal, suspension, cancellation, balance-rule change or other update made while offline cannot reach the gym until connectivity returns; that is the inherent limitation of any cached snapshot. The gym owner must understand and accept this risk when enabling cached access.

Every access attempt decided locally while offline (allowed or denied) is queued on the bridge computer and uploaded to GymPulse AI after connectivity returns. The bridge marks events as synchronised only after GymPulse AI confirms receipt; an upload attempt or network response alone is not enough. Acknowledged event records remain on the bridge for **at least 24 hours after confirmation**, then are pruned. Events that have not been acknowledged are never deleted by the retention process. The pre-reconnect membership snapshot is also preserved in a separate recovery file during this 24-hour window while the current roster refreshes from GymPulse AI. Duplicate terminal retries are coalesced by terminal IP and event serial number. Online decisions continue to be logged by GymPulse AI directly.

The local bridge computer, terminal, LAN switch/router and lock controller must remain powered and connected to each other. Internet failover cannot help if the bridge or terminal itself is powered off. Use a UPS or other suitable backup supply where needed. Safe exit must remain available independently of GymPulse AI and the bridge.

Test:
- Active member with internet available (live GymPulse AI decision).
- Active member with internet disconnected but local terminal/bridge LAN available (automatic cached allow, if enabled).
- Expired, frozen, suspended and restricted member while offline (deny).
- A member renewed or revoked while offline (last cached state applies until reconnection; verify the owner understands this).
- Cache older than the configured maximum age (deny; default 96 hours).
- Three-day internet outage with the bridge/terminal LAN still working (cached access continues, if enabled).
- Internet restored (live verification resumes, queued events are acknowledged and retained for 24 hours, then pruned; recovery snapshot retained).
- Bridge/computer powered off (no cloud failover; verify the installer's safe egress and power design).
- Internet restored (live verification resumes and queued events synchronise once).
- Duplicate/replayed event delivery.

Never claim that a fresh cloud membership decision is made while the internet is unavailable. Offline decisions use the last verified local snapshot only.
## 7. Acceptance test and go-live sign-off

GymPulse AI and the distributor should jointly test using test accounts before production use.

| Test | Expected result |
|---|---|
| Active member — face | GymPulse AI authorises; correct door opens; one check-in |
| Active member — fingerprint | Same result, if module fitted |
| Active member — Bluetooth | Same result, only after supported phone integration |
| Active member — QR | Same result only if QR is explicitly enabled and integrated |
| Expired / frozen member | Denied with reason logged |
| Restricted-balance member | Follows the gym's configured restriction |
| Unrecognised or revoked credential | Denied |
| Wrong gym/branch/door | Denied |
| GymPulse AI verification timeout | Follows the configured fail-safe policy; no accidental unlock |
| Internet unavailable | Follows the documented and approved offline policy |
| Internet restored | Queued events sync once; no duplicate visits |
| Staff override | Authorised staff only; reason and identity logged |
| Exit button / power failure | Safe egress works as confirmed by installer |

Record the terminal model/serial, firmware, module part numbers, bridge version, network mode, enabled credential methods, offline policy and test results. The gym owner signs off the access rules and offline policy before go-live.

## 8. Current integration status — do not overpromise

- The repository bridge now configures the documented synchronous ISAPI listening / Remote Verification flow when the terminal advertises the required capabilities, and returns the GymPulse decision in the same HTTP response.
- Remote verification mode 6 (face or card), or mode 2 (face) on firmware that lacks 6, is configured from the supplied guide. Fingerprint enrolment APIs exist in the guide, but fingerprint-triggered remote verification is not documented by its mode enum and must be proven on the supplied firmware before enabling it for door entry.
- The bridge currently has no Bluetooth-phone credential implementation; Bluetooth provisioning, background phone behaviour and revocation still require Hikvision's third-party SDK/API.
- QR functionality exists in the device specification, but the GymPulse AI QR flow must be explicitly integrated and tested before it is enabled.
- Existing bridge sync mode can use locally synchronised member validity data. That must not be confused with GymPulse AI making a fresh online decision for every entry.
- Real-device testing on the exact DS-K1T673DBWFX-QR and supplied firmware remains a go-live requirement.
- The current repository contains legacy QR Scan Station/card-related code. This guide does not mean that all legacy paths have been removed from the product.

## Official references

- [Hikvision DS-K1T673DBWFX-QR product page and technical documents](https://securitylab.hikvision.com/sg/products/Access-Control-Products/terminals/face-recognition-terminal/ds-k1t673dbwfx-qr/)
- [Hikvision DS-K1T673DBWFX-QR datasheet](https://assets.hikvision.com/prd/normal/all/doc/m000147401/DS-K1T673DBWFX-QR_Datasheet_20260210.pdf)
- [Hikvision DS-K1T673 Series release notes](https://assets.hikvision.com/prd/public/all/files/202503/releasenote%5CDS-K1T673_Series_MinMoe_Terminal_V4.39.20_build250304_Release_Note.pdf)

Use the user manual supplied by the distributor for the exact firmware revision. Menu names and supported options can vary by firmware. GymPulse AI's software commissioning must be performed against the delivered unit, not assumed from a generic Hikvision model description.
