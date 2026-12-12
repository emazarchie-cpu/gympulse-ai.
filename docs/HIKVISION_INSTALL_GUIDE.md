# GymPulse AI setup guide — Hikvision DS-K1T673DBWFX-QR

This guide is specific to the **Hikvision DS-K1T673DBWFX-QR**, using the DS-K1T673 Series Face Recognition Terminal User Manual as the device reference. It is not a generic guide for every Hikvision terminal.

## GymPulse AI member access methods

The intended member experience has exactly three methods:

1. **Face recognition**
2. **Fingerprint**
3. **Bluetooth phone authentication**

No physical membership cards, RFID cards/key fobs or QR codes are part of the GymPulse AI member access experience. Do not enrol cards or configure QR attendance for this setup.

> **Integration status — read before installation:** The existing GymPulse AI bridge is an initial ISAPI integration, not a completed integration for all three methods. The current bridge has no Bluetooth-phone credential handling. The repository's previous guide also stated that the integration had not been tested on a physical Hikvision terminal. Face/fingerprint operation, terminal event reporting and offline enforcement must be verified on the exact hardware and firmware before a gym relies on it. Bluetooth must not be represented as working until the mobile-app credential flow has been confirmed with Hikvision and implemented/tested in GymPulse AI.

## 1. Confirm the exact device and supplied modules

Before mounting or configuring the terminal, check the label and supplier invoice. The model must read:

`DS-K1T673DBWFX-QR`

Hikvision lists Bluetooth support for this model. Fingerprint capacity is specified as 10,000 **with the fingerprint module**. The DS-K1T673 series uses optional peripheral modules, so ask the supplier to confirm in writing which module(s) are physically included in the delivered unit. Do not assume the fingerprint reader is included just because the model name contains F.

Ask the supplier/Hikvision to confirm all of the following for this exact SKU and firmware:

- The fingerprint module is installed and operational.
- Bluetooth phone authentication is supported, not merely Bluetooth connectivity or remote-key-fob operation.
- Which Hikvision mobile app/SDK issues and presents the Bluetooth credential.
- Whether a third-party application such as GymPulse AI can provision/revoke credentials and receive the authentication result through a documented SDK/API or ISAPI event.
- Whether Bluetooth authentication works without internet, and what local data/permissions it requires.
- Whether the Bluetooth workflow can be used without cards and QR codes.

Do not purchase or promise the complete three-method workflow until these points are demonstrated.

## 2. Hardware and network preparation

You need:

- DS-K1T673DBWFX-QR terminal with the required fingerprint/Bluetooth modules confirmed.
- Compatible electric lock, exit button, door contact and correctly rated power supply.
- A gym computer (Windows 10/11, Linux or macOS) that stays powered on for the GymPulse AI local bridge.
- A router/switch and Ethernet cable. Prefer a wired connection for the terminal and bridge computer.
- GymPulse AI owner access and the terminal administrator credentials.

Have a qualified access-control installer wire the lock, exit button and door contact. Keep a safe mechanical/emergency exit path. Never configure the door so a person can be trapped inside if power or network fails.

Reserve fixed LAN addresses for the terminal and bridge computer in the router. Record the terminal IP, computer IP, subnet mask and gateway. Keep both devices on the same trusted local network.

## 3. Activate and configure the terminal (Hikvision manual)

Use Hikvision SADP to discover and activate the terminal, set a strong administrator password and assign the reserved IP address. Connect to the terminal's web interface using that address.

Follow the DS-K1T673 Series User Manual for the first-start wizard and the web interface. Menu wording can differ by firmware:

1. Select the language and create the administrator password.
2. Configure the wired network (preferred) or Wi-Fi if required.
3. Set the correct date, time and time zone. For Nigeria use West Africa time (UTC+01:00); enable time synchronisation where available.
4. Confirm the device is reachable from the bridge computer.
5. Check the door relay, exit button and door contact with the installer before connecting live member access.

Use the manual's actual menu names on the firmware installed. Do not follow generic instructions for a different DS-K1T673 variant if the screen labels differ.

## 4. Configure the three intended authentication methods

### 4.1 Face recognition

In the terminal's User/Person Management interface, create or locate the person record that corresponds to the GymPulse AI member. Use the GymPulse member code as the terminal's Employee No. where the bridge mapping requires it. Enrol the member's face using the terminal's own instructions and recommended positioning/lighting.

### 4.2 Fingerprint

Confirm the fingerprint peripheral module is physically installed and recognised by the terminal. Enrol the member's fingerprint using the terminal's User/Person Management interface and the manual's fingerprint-scanning guidance. If the module is absent, stop: the fingerprint method is not available until the correct module is supplied and installed.

### 4.3 Bluetooth phone authentication — integration gate

The terminal product information identifies Bluetooth support, and Hikvision's DS-K1T673 series documentation describes Bluetooth functionality associated with a mobile-app workflow. That does **not**, by itself, establish that GymPulse AI can issue its own phone credential or receive an authorised access event.

Before enabling this method for members, obtain the exact Hikvision mobile-app/SDK workflow and integration documentation for the DS-K1T673DBWFX-QR. GymPulse AI must be able to associate a phone credential with the correct GymPulse member, revoke it when required, apply the same membership rules as face/fingerprint, and receive an auditable entry event. Test the workflow with internet disconnected as well.

**Current bridge status:** the existing `door_bridge/gympulse_hikvision_bridge.py` has no Bluetooth-specific implementation. Do not tell members Bluetooth access is available until that implementation exists and has passed the hardware test.

## 5. Connect the GymPulse AI local bridge

The existing bridge is an ISAPI-based integration foundation. Its current setup uses a local gym computer to communicate with the terminal and GymPulse AI.

1. Download the bridge program and gym-specific configuration from GymPulse AI's owner door-access settings.
2. Keep the configuration file private. It contains the gym door link and terminal credentials.
3. Set the terminal's reserved IP address, administrator username and password in the configuration.
4. Configure the bridge listener and firewall according to the current bridge configuration and README.
5. Start the bridge and confirm the local health page responds.
6. Confirm the terminal can reach the bridge and that the bridge can authenticate to the terminal.
7. Confirm the bridge synchronises the correct member identifiers and membership validity data.

The current bridge's sync mode is intended to let the terminal make local access decisions from synchronised data. Verify actual offline behaviour on the delivered device and firmware; do not assume that every GymPulse rule is enforced offline until each rule has been tested.

## 6. GymPulse AI access policy

All three authentication methods must use one shared GymPulse AI access policy. Authentication only proves who the member is; it must not bypass membership eligibility.

The intended policy includes:

- Active membership: allow, subject to the member's plan and branch permissions.
- Expired membership: deny after any explicitly configured grace period.
- Frozen or suspended membership: deny.
- Cancelled membership: deny according to the effective cancellation date and plan rules.
- Restricted outstanding balance: apply the gym's configured restriction.
- Time/day-limited plans: enforce the plan's permitted days and hours.
- Staff override: require authorised staff access and record who granted entry and why.
- Exit: preserve safe egress independently of member authentication.

A successful entry should create one attendance/check-in record. A denied attempt should be logged with its reason. Repeated notifications or duplicate terminal events must not create duplicate visits.

## 7. Offline behaviour

Test offline access rather than relying on a product claim. Disconnect the internet while keeping the local router, terminal and bridge computer powered.

Verify separately:

- Face authentication for an active member.
- Fingerprint authentication for an active member.
- Bluetooth phone authentication for an active member (only after the vendor workflow and GymPulse integration are implemented).
- Expired, frozen and restricted members are denied according to the agreed offline policy.
- Access events are queued locally and synchronised to GymPulse AI after connectivity returns.
- Membership changes made while offline are not assumed to be available at the door until synchronisation resumes.

Document the maximum acceptable stale-data window with the gym owner. Ensure staff know the approved manual emergency procedure.

## 8. Acceptance test before going live

Use test accounts only. Do not enrol real members or rely on the terminal for production entry until all tests pass.

| Test | Expected result |
|---|---|
| Active test member — face | Door opens; one GymPulse check-in is recorded |
| Active test member — fingerprint | Door opens; one GymPulse check-in is recorded |
| Active test member — Bluetooth phone | Door opens through the approved phone credential; one GymPulse check-in is recorded |
| Expired member — each enabled method | Access denied |
| Frozen member — each enabled method | Access denied |
| Restricted-balance member | Access follows the gym's configured restriction |
| Wrong/unregistered credential | Access denied and attempt logged |
| Revoke a member's phone credential | Bluetooth access is denied after the defined revocation/sync behaviour |
| Internet disconnected | Each enabled method follows the tested local policy |
| Internet restored | Offline events synchronise once, without duplicate visits |
| Staff override | Only authorised staff can override; action is audited |
| Exit button / power-loss safety | Safe exit works as designed by the installer |

Record the terminal model, serial number, firmware version, installed peripheral-module part numbers, bridge version and test results.

## 9. Known limitations and support

- This guide is based on the DS-K1T673 Series manual and Hikvision's published specifications for the exact DS-K1T673DBWFX-QR model. Firmware and installed modules can change available menu items and functions.
- The current GymPulse AI bridge is not yet Bluetooth-phone integrated.
- The current repository contains legacy QR Scan Station/card-related code and documentation. This guide does not instruct installers to use those methods; separate code cleanup is required before claiming the entire product has removed them.
- Real-terminal validation is outstanding until the exact device and firmware have passed the acceptance tests above.

Useful references:
- [Hikvision DS-K1T673DBWFX-QR product page](https://www.hikvision.com/en/products/Access-Control-Products/terminals/face-recognition-terminal/ds-k1t673dbwfx-qr/)
- [Hikvision DS-K1T673DBWFX-QR datasheet](https://assets.hikvision.com/prd/normal/all/doc/m000147401/DS-K1T673DBWFX-QR_Datasheet_20250321.pdf)
- [DS-K1T673 Series User Manual](https://device.report/m/7f77e0fd054d01388ac67248c138553af21c37b7f6296ac5232ade1aa99d62a2)

Use the exact model's manual supplied by Hikvision for final installation. If the distributor supplies a newer manual or firmware-specific addendum, use that revision and record it with the installation.
