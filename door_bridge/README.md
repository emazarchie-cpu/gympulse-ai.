# GymPulse AI door setup (Hikvision)

## What this does
A member shows their face, finger or card at the terminal by the door.
- **Paid:** the door opens.
- **Not paid** (expired, suspended or on hold): the door stays shut.

Every entry also counts as a check-in in GymPulse AI.

**Remote access fails over automatically when GymPulse AI cannot be reached.** While online, the
local bridge refreshes a verified membership-and-access snapshot every few minutes. If a live GymPulse AI
decision times out or the service is unavailable, the bridge automatically checks that local snapshot and
returns allow/deny to the terminal. No staff member has to switch modes. Offline access follows the saved
"Use locally cached permissions" policy and uses a cache refreshed within the configured age limit
(default: 96 hours / four days, configurable in bridge_config.json). This allows a two- or three-day
internet outage without automatically expiring the last verified roster. Offline attempts are queued locally,
uploaded when service returns, and kept on the bridge for 24 hours after GymPulse AI acknowledges receipt.
The pre-reconnect roster snapshot is also retained during that recovery window; unacknowledged events are
never pruned.

> The full step-by-step install manual (Windows, starting by itself, firewall, Scan Station tablet) is
> `docs/HIKVISION_INSTALL_GUIDE.md` in the GymPulse AI repository.

## What you need
1. **A Hikvision face terminal**, for example the DS-K1T343, DS-K1T341, DS-K1T670 or DS-K1T673 series.
2. **An electric lock** wired to the terminal, plus an exit button inside. Your installer does this.
   The lock must be **fail-safe**: the door releases if the power fails.
3. **One computer at the gym that stays on.** A mini PC or the front-desk laptop. It needs Python 3.8 or newer
   (free from python.org). Ask your installer to give the computer and the terminal fixed IP addresses on
   the router.

## Step 1: Download the files
In GymPulse AI, go to **Settings → Door access devices → Door access → Hikvision terminals**.
Download all 3 files and put them in one folder on the computer:
- `gympulse_hikvision_bridge.py` (the bridge)
- `bridge_config.json` (your settings, with your door link already in it)
- this guide

## Step 2: Fill in the config file
Open `bridge_config.json` in Notepad. For each terminal, change:
- `"ip"`: the terminal's IP address, for example `192.168.1.64`
- `"password"`: the terminal's admin password
- `"door"`: a name for the door, for example `Main door`. If you also have a terminal on the way out,
  call it **Exit**: everyone can always leave.

Then set the staff PINs under `"staff"`: one line per person, with their name and a PIN of 4 to 8 digits,
for example `{"name": "Front desk", "pin": "…"}`. Choose PINs that aren't birthdays or 1234.

Save the file. The passwords and PINs stay on this computer. They are never sent to GymPulse AI.

## Step 3: Set up the terminal
Open the terminal's web page (type its IP address in a browser) or use iVMS-4200.
1. Find **HTTP Listening** (sometimes called *Event Alarm IP / Alarm Server*).
   Enter the computer's IP address and port **8099**. Press **Test**.
2. Enable **Remote Verification** for the configured door/person authentication flow. Configure the terminal's event destination to the bridge computer on port **8099**. The exact menu labels and callback/result settings vary by firmware; follow the DS-K1T673 series manual and verify the round-trip with the installer. Do not proceed if the terminal cannot return the bridge's decision.

## Step 4: Start the bridge
Double-click `gympulse_hikvision_bridge.py`, or open a terminal in the folder and type:
```
python3 gympulse_hikvision_bridge.py
```
The bridge starts listening for terminal authentication events and periodically refreshes the local member roster cache. In **remote** mode, it asks GymPulse AI for every online access decision and automatically falls back to the last verified local snapshot if the service/network is unavailable and cached permissions are enabled.
Keep it running. To start it by itself when the computer turns on, ask your installer to add it to
*Task Scheduler* (Windows) or as a service (Linux).

## Step 5: Scan each member's face, finger or card
Only for members who agreed (GymPulse AI → Door access → Face and fingerprint consent).
1. On the terminal, open **User** and find the member by name. GymPulse AI already added them.
2. Add their face, then their fingerprint or card if they want one.

In **remote** mode the terminal asks GymPulse AI about every face and, on terminals that offer it, every card
(the setup picks Hikvision's "face recognition or card swipe" check). Hikvision's remote check has no
fingerprint option, so a fingerprint is checked by the terminal alone: use faces or cards for members in remote
mode. If the bridge log says the terminal can only check faces, don't add cards to that terminal either.

**Faces from the member app.** Members who agreed can scan their own face in the member app instead. With
`public_key` filled in, the bridge collects each scan within a few seconds, adds the member to every
terminal if needed, and uploads the face. GymPulse AI deletes the photo as soon as the terminal has it.
When a member withdraws consent, the bridge deletes their face from every terminal. You'll see each scan
under Door access → Faces from the member app, and you can choose to approve each face first.
Before the first face, the bridge does the checks in Hikvision's guide: the terminal supports faces, it is in
normal face mode (deep mode matches infrared pictures, which a phone can't take), and face library 1 exists.
It creates the library if it's missing.

New members appear on the terminal by themselves within a few minutes of being added in GymPulse AI.
Cards linked to a member in GymPulse AI are copied to the terminal too.

## Step 6: Let members in from GymPulse AI (with internet)
On any member's profile, staff and the owner see **Open door and check in** while the bridge is running.
The door opens within a few seconds and the member is checked in. The door log shows "Let in by" and the
staff member's name. Members never see this button.

## Step 7: Open the door from a phone (works with no internet)
For a guest, a delivery, or a member whose face won't read.
1. Connect the phone to the **gym's Wi-Fi**.
2. Open `http://<the computer's IP address>:8099/open`, for example `http://192.168.1.20:8099/open`.
   Add it to the home screen so it's one tap next time.
3. Enter your staff PIN, then tap **Open door**.
4. To let a member in and check them in, type their name under **Let a member in** and tap **Let in**.
   **Check in** records the visit without opening the door. **Cash taken** notes money paid at the desk; the
   computer keeps it while the internet is down, and GymPulse AI shows it on the Check-in page for staff to
   confirm as a renewal or a balance payment. All of this works on the gym Wi-Fi with no internet.
   Their status shows next to their name (paid until, or expired). The list comes from the gym computer,
   so it works offline too.

The phone stays signed in for 12 hours. Tap **Lock this phone** to sign out.
After 5 wrong PINs, the page waits 5 minutes.
Each opening shows in GymPulse AI under **Door access → At the door today** as "Opened by staff", with the
person's name (sent when the internet is up).

If you can, put members on a separate guest Wi-Fi, so only staff phones can reach this page.

## Step 8: Scan Station on a tablet (works with no internet)
Members check in by holding the live QR code in their member app up to a tablet. The door opens for members
with an active plan, even when the internet is down.

1. Use an **Android tablet or phone** with Chrome, on the **gym's Wi-Fi** (the same network as this computer).
2. The tablet needs a one-time setting so Chrome lets this page use the camera:
   open `chrome://flags/#unsafely-treat-insecure-origin-as-secure`, type `http://<the computer's IP>:8099`
   (for example `http://192.168.1.20:8099`), set it to **Enabled**, and tap **Relaunch**.
3. Open `http://<the computer's IP>:8099/scan` and allow the camera. Add it to the home screen.
4. Give this computer a fixed IP address on the router, so the link doesn't change.
5. Start the bridge once with internet: it downloads the QR reader (`jsQR.js`) and the member list.

How it decides:
- **With internet**, GymPulse AI decides, exactly like the Scan Station link in Settings.
- **Without internet**, this computer decides with the same rules, from the member list it saved:
  the code must be the live 30-second code from the member app (screenshots and saved codes are refused),
  the member must have an active plan (paid until today or later, not frozen, not stopped by your door rules),
  and a weekday, weekend or off-peak plan only works on its days and hours.
- When it's allowed, the door opens and the tablet shows a green welcome. The check-in is sent to GymPulse AI
  when the internet is back.
- Changes made in GymPulse AI while the internet is down (a renewal, a freeze) reach this computer when the
  internet returns. The list refreshes every few minutes while online.

iPads: Safari only allows the camera on secure pages, so an iPad can't use this offline page. An iPad can
still use the Scan Station link from Settings while the internet is up.

## Check it works
1. Ask a paid member to try the door. It should open.
2. Ask a member whose plan has expired to try. It should stay shut.
3. In GymPulse AI, **Door access → At the door today** shows both, within a minute.
4. Unplug the internet and try again. The door still opens for the paid member, and **Open door** on a staff
   phone still works. Plug it back in: both appear in GymPulse AI within a minute.
5. With the internet still unplugged, scan a paid member's live code at the Scan Station tablet. The door
   opens. Then try a screenshot of the code a minute later: it's refused.

## Good to know
- **The computer must stay on** to send new dates and entries. If it's off, the terminal keeps using the
  last dates it had, so the door still works.
- **Renewals during an internet outage** reach the terminal when the internet is back. Until then, staff
  let the member in with **Open door** on their phone.
- **No power to the router or the computer:** the phone page can't reach the door. Use the exit button.
- **If the door ever won't open** (power cut, fault), the lock releases when the power goes off. Keep the
  break-glass release by the door.
- **Live check instead** (needs internet on every tap): set `"mode": "remote"` in the config file and turn
  Remote Verification on in the terminal. Most gyms should keep `"sync"`.
