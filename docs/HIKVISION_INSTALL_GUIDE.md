# Installing GymPulse AI door access at a gym (Hikvision + Scan Station)

A step-by-step manual for the person setting up the gym computer: the founder, a gym's IT person or the
installer. Follow it in order. It takes about an hour once the lock is fitted.

When you finish:
- Members open the door with their **face, finger or card** at the Hikvision terminal.
- Members can also open it by holding the **live QR code in their member app** up to a **Scan Station tablet**.
- Only members with an **active membership** get in, and every entry counts as a check-in.
- **It keeps working when the internet is down.** Check-ins made offline reach GymPulse AI when it's back.

> This setup has been tested in software but not yet on a real Hikvision terminal. Do the checks in
> Part 9 before members rely on it, and keep the exit button and break-glass release working.

---

## Contents
1. [What you need](#part-1-what-you-need)
2. [Network: fixed addresses](#part-2-network-fixed-addresses)
3. [Set up the Hikvision terminal](#part-3-set-up-the-hikvision-terminal)
4. [Prepare the gym computer](#part-4-prepare-the-gym-computer)
5. [Download and fill in the GymPulse files](#part-5-download-and-fill-in-the-gympulse-files)
6. [Start the bridge and make it start by itself](#part-6-start-the-bridge-and-make-it-start-by-itself)
7. [Add faces, fingers and cards](#part-7-add-faces-fingers-and-cards)
8. [Set up the Scan Station tablet](#part-8-set-up-the-scan-station-tablet)
9. [Check everything works](#part-9-check-everything-works)
10. [Staff phone page](#part-10-staff-phone-page)
11. [Problems and fixes](#part-11-problems-and-fixes)

---

## Part 1: What you need

| Item | Notes |
|---|---|
| Hikvision face terminal | For example the DS-K1T341, DS-K1T343, DS-K1T670 or DS-K1T673 series. It must support ISAPI (most current models do). |
| Electric lock, exit button, power supply | Fitted and wired to the terminal by an electrician or installer. The lock must be **fail-safe**: it releases when the power goes off. |
| One computer that stays on | A mini PC or the front-desk computer. Windows 10 or 11, Linux or macOS. It must not sleep. |
| A router or Wi-Fi network | The terminal, the computer and the Scan Station tablet must all be on the **same network**. |
| An Android tablet or phone (for the Scan Station) | Android 8 or newer with Chrome, and a front camera. On a stand, facing members as they walk in. |
| GymPulse AI owner login | To download the files from Settings. |

The steps below use Windows. Linux and macOS notes are at the end of each part.

---

## Part 2: Network: fixed addresses

The bridge and the tablet find each other by IP address, so the addresses must not change.

1. Log in to the gym's router (usually `http://192.168.1.1` or `http://192.168.0.1`; the login is on a
   sticker underneath).
2. Find **DHCP reservation**, **Address reservation** or **Static lease**.
3. Reserve a fixed address for:
   - the **gym computer**, for example `192.168.1.20`
   - each **Hikvision terminal**, for example `192.168.1.64`
4. Write both addresses down. You need them in Parts 3, 5 and 8.

If you can't change the router, give the terminal a fixed address in its own settings (Part 3) and set a
fixed address on the computer: Windows **Settings → Network & internet → Ethernet or Wi-Fi → IP assignment →
Edit → Manual**.

To see the computer's current address on Windows: press the Windows key, type `cmd`, press Enter, type
`ipconfig` and press Enter. Look for **IPv4 Address**.

---

## Part 3: Set up the Hikvision terminal

Hikvision's free tools help here. Download them from Hikvision's own website:
- **SADP**: finds terminals on the network, activates them and sets their IP address.
- **iVMS-4200** (optional): manages faces and users from the computer.

Menu names differ a little between models and firmware versions. Look for the closest match.

### 3.1 Activate the terminal and set its address
1. Connect the terminal to the router with a network cable, then power it on.
2. Open **SADP** on the computer. The terminal appears in the list.
3. If its status is **Inactive**, select it, choose a strong admin password and click **Activate**.
   Write the password down somewhere safe. You need it in Part 5. Never send it in a chat or email.
4. Set its **IPv4 address** to the fixed address from Part 2 (for example `192.168.1.64`), the
   **gateway** to the router's address and the **subnet mask** to `255.255.255.0`. Click **Modify**
   and enter the admin password.

### 3.2 Point the terminal at the gym computer
1. In a browser on the computer, type the terminal's address (for example `http://192.168.1.64`) and log in
   as `admin`.
2. Go to **Configuration → Network → Advanced → HTTP Listening** (some models: **Event Alarm IP / Alarm
   Server** or **Network Service → HTTP(S) Listening**).
3. Enter:
   - **Destination IP or host**: the gym computer's address, for example `192.168.1.20`
   - **Port**: `8099`
   - **URL**: `/` (leave it blank if there's no URL field)
   - **Protocol**: HTTP
4. Save. Press **Test** once the bridge is running (Part 6).

### 3.3 Settings to check
- **Remote Verification**: **Off**. In the normal "sync" mode the terminal decides by itself, which is what
  lets it work without the internet.
- **Time**: set the terminal's time zone to **UTC+01:00 (West Africa)** and turn on NTP time sync if
  available. Plans end at midnight Lagos time.
- **Door**: check the lock opens when you press **Open Door** in the terminal's web page.

---

## Part 4: Prepare the gym computer

### 4.1 Install Python (free)
1. Go to **python.org → Downloads** and download the latest Python 3 for Windows.
2. Run the installer. On the first screen, **tick "Add python.exe to PATH"**, then click **Install Now**.
3. To check it worked: open `cmd` and type `py --version`. It should show `Python 3.x`.

The bridge uses only Python's built-in parts. Nothing else to install.

### 4.2 Stop the computer sleeping
**Settings → System → Power & battery → Screen and sleep**: set **"When plugged in, put my device to sleep
after"** to **Never**. The screen can still turn off.

### 4.3 Make a folder
Create `C:\GymPulse`. Everything for the door goes in here.

*Linux:* `sudo apt install python3` (usually already there). Use a folder such as `/opt/gympulse`.
*macOS:* Python 3 from python.org. Turn off sleep in **System Settings → Energy**.

---

## Part 5: Download and fill in the GymPulse files

### 5.1 Download
1. On the gym computer, log in to GymPulse AI as the **owner**.
2. Go to **Settings → Door access devices → Door access**. Switch door access on if it isn't already.
3. Open **Hikvision terminals (fingerprint, face or card)**.
4. Download all 3 files into `C:\GymPulse`:
   - **Bridge program**: `gympulse_hikvision_bridge.py`
   - **Config file**: `bridge_config.json` (your gym's door link is already inside)
   - **Setup guide**: the short version of this manual

The config file holds your gym's door link. Keep it private: don't email it, post it or put it on GitHub.

### 5.2 Fill in the config file
Right-click `bridge_config.json` → **Open with → Notepad**. It looks like this:

```json
{
  "gympulse_link": "(already filled in, don't change it)",
  "mode": "sync",
  "sync_minutes": 3,
  "listen_port": 8099,
  "terminals": [
    {"ip": "192.168.1.64", "user": "admin", "password": "TERMINAL PASSWORD", "door": "Main door"}
  ],
  "staff": [{"name": "Front desk", "pin": "CHOOSE A PIN"}],
  "public_key": "(already filled in)"
}
```

Change only these:
- `"ip"`: the terminal's address from Part 2.
- `"password"`: the terminal's admin password from Part 3.1.
- `"door"`: a name for the door, for example `Main door`. A terminal on the way **out** must be called
  `Exit`, so everyone can always leave.
- `"staff"`: one line per staff member who may open the door from their phone, each with a PIN of 4 to 8
  digits. No birthdays, no 1234.

**More than one terminal:** copy the `{ ... }` line inside `"terminals"`, separate them with a comma, and
change the IP, password and door name on each.

Keep `"mode": "sync"`. It's the mode that keeps working offline.

Save the file. Then check it in a JSON checker if you're unsure: every `{` and `[` needs its closing pair,
and every line inside a list except the last ends with a comma.

The passwords and PINs stay on this computer. They are never sent to GymPulse AI.

---

## Part 6: Start the bridge and make it start by itself

### 6.1 First start (with internet)
1. Open `C:\GymPulse` in File Explorer. Click the address bar, type `cmd` and press Enter.
2. Type:
   ```
   py gympulse_hikvision_bridge.py
   ```
3. If Windows asks **"Allow Python to communicate on these networks?"**, tick **Private networks** and click
   **Allow**. The terminal and the tablet can't reach the bridge without this.
4. Within a minute you should see lines like:
   - `GymPulse AI door bridge (sync mode) listening on port 8099 for 1 terminal(s)`
   - `Scan Station for a tablet on the gym's Wi-Fi: http://<this computer's IP>:8099/scan`
   - `Terminal 192.168.1.64 (Main door): updated 42 member(s)`
5. In a browser on the computer, open `http://localhost:8099`. It should say
   **GymPulse AI door bridge is running**.
6. Go back to the terminal's **HTTP Listening** page (Part 3.2) and press **Test**. It should succeed.

On the first start, with internet, the bridge also saves:
- the member list (`roster_cache.json`), used by the Scan Station and the staff page when offline;
- the QR reader for the Scan Station (`jsQR.js`).

Leave the window open for now.

### 6.2 If Windows didn't ask about the firewall
Open `cmd` **as administrator** (right-click → Run as administrator) and type:
```
netsh advfirewall firewall add rule name="GymPulse door bridge" dir=in action=allow protocol=TCP localport=8099 profile=private
```
Also make sure the gym network is set to **Private**: **Settings → Network & internet → (your network) →
Network profile type → Private**.

### 6.3 Start it automatically when the computer turns on
1. In `C:\GymPulse`, create a file called `start-bridge.bat` (Notepad → Save as → "All files") containing:
   ```
   @echo off
   cd /d C:\GymPulse
   py gympulse_hikvision_bridge.py >> bridge.log 2>&1
   ```
2. Open **Task Scheduler** (Windows key, type "Task Scheduler").
3. Click **Create Task...** (not "Basic Task").
   - **General** tab: name it `GymPulse door bridge`. Choose **Run whether user is logged on or not**.
     Tick **Run with highest privileges**.
   - **Triggers** tab: **New → Begin the task: At startup → OK**.
   - **Actions** tab: **New → Start a program**. Program: `C:\GymPulse\start-bridge.bat`.
     Start in: `C:\GymPulse`. **OK**.
   - **Conditions** tab: untick **Start the task only if the computer is on AC power**.
   - **Settings** tab: tick **If the task fails, restart every 1 minute**, up to 999 times. Untick
     **Stop the task if it runs longer than**.
4. Click **OK** and enter the Windows password.
5. Close the window from 6.1, restart the computer, and check `http://localhost:8099` again. It should say the
   bridge is running. `C:\GymPulse\bridge.log` shows what it's doing.

*Linux (systemd):* create `/etc/systemd/system/gympulse-bridge.service` with
`ExecStart=/usr/bin/python3 /opt/gympulse/gympulse_hikvision_bridge.py`, `WorkingDirectory=/opt/gympulse`,
`Restart=always`, then `sudo systemctl enable --now gympulse-bridge`.

---

## Part 7: Add faces, fingers and cards

GymPulse AI has already put every current member on the terminal by name, with their member code as the
**Employee No.** and their paid-until date. You only add the face, finger or card.

Only for members who agreed: **GymPulse AI → Settings → Door access devices → Door access → Face and fingerprint
consent**.

1. On the terminal (or in its web page, or iVMS-4200), open **User** (or **Person Management**).
2. Find the member by name. Don't create a new user: it would have the wrong Employee No.
3. Add their **face** (look at the screen), **fingerprint** or **card**. Save.
4. Ask them to try the door.

New members appear on the terminal within a few minutes of being added in GymPulse AI.

---

## Part 8: Set up the Scan Station tablet

Members who haven't added a face, or who prefer their phone, check in with the live QR code in their member
app. There are two ways to run the Scan Station:

| | Online Scan Station | Offline Scan Station (through the bridge) |
|---|---|---|
| Link | From **Settings → Check-in devices → Scan Station** | `http://<computer IP>:8099/scan` |
| Works without internet | No | **Yes** |
| Opens the Hikvision door | Yes, while the bridge is running | Yes |
| Devices | Any tablet or iPad | **Android with Chrome** |

**Use the offline one** at gyms with the bridge, so the door keeps opening when the internet drops.

### 8.1 Offline Scan Station (Android tablet)
1. Connect the tablet to the **same Wi-Fi network** as the gym computer.
2. Chrome only lets a page use the camera on secure (https) addresses. The bridge's page is on the gym
   network (http), so tell Chrome to trust it, once:
   1. In Chrome on the tablet, open `chrome://flags/#unsafely-treat-insecure-origin-as-secure`
   2. In the box, type `http://192.168.1.20:8099` (your computer's address, with `:8099`).
   3. Set the option to **Enabled**, then tap **Relaunch**.
3. Open `http://192.168.1.20:8099/scan` (your computer's address). Tap **Allow** when Chrome asks for the
   camera.
4. Tap Chrome's menu **⋮ → Add to Home screen**, so it's one tap after a restart.
5. Put the tablet on a stand at chest height, facing people as they come in. Keep it plugged in.
6. Stop the screen turning off: **Settings → Display → Screen timeout → longest**, or use the tablet's
   **Stay awake while charging** option (in Developer options).
7. Optional: use Android's **App pinning** (Settings → Security → App pinning) so members can't leave the
   page.

### 8.2 How it decides
- **With internet:** GymPulse AI decides, using everything: door rules, plans, branches and freezes.
- **Without internet:** the gym computer decides with the same rules, using the member list it saved:
  - only the **live code** from the member app works. It changes every 30 seconds. Screenshots, old codes
    and the 8-character saved code are refused;
  - the member must have an **active membership**: paid until today or later, not frozen, not stopped by
    the gym's door rules;
  - **weekday, weekend and off-peak plans** only work on their days and hours.
- A green screen means the door opened and the member is checked in. A red screen says why not and sends
  them to the front desk.
- Check-ins made offline reach GymPulse AI when the internet is back.
- A renewal or freeze done in GymPulse AI while the internet is down reaches the gym computer when the
  internet returns.

### 8.3 iPads
Safari only gives the camera to secure (https) pages, so an iPad can't use the offline page. An iPad can use
the online Scan Station link from Settings. It works while the internet is up.

---

## Part 9: Check everything works

Do these with the owner or manager watching. Tick each one.

**Face, finger, card**
- [ ] A paid member with a face added: the door opens.
- [ ] A member whose plan has ended: the door stays shut.
- [ ] Both appear in GymPulse AI under **Door access → At the door today** within a minute.

**Scan Station, with internet**
- [ ] A paid member holds up the live code in their member app: green screen, the door opens, and a pop-up
      on their phone says they're checked in.
- [ ] A screenshot of a code taken over a minute ago: red screen, "Old or copied code".
- [ ] A member whose plan has ended: red screen with the reason.

**Unplug the internet** (pull the cable out of the router, keep the router on)
- [ ] Face/finger/card still opens the door for a paid member.
- [ ] Scan Station: a paid member's live code opens the door (green screen).
- [ ] Scan Station: an expired member is refused.
- [ ] Staff phone page (`:8099/open`) opens the door with a PIN.

**Plug the internet back in**
- [ ] Within a few minutes, the offline entries appear in **Door access → At the door today** and as
      check-ins.

**Restart test**
- [ ] Restart the gym computer. Without logging in, the bridge starts by itself
      (`http://<computer IP>:8099` from the tablet shows "door bridge is running").

**Safety**
- [ ] The exit button opens the door from inside.
- [ ] With the lock's power switched off, the door releases.

---

## Part 10: Staff phone page

Staff open the door for guests, deliveries, or a member whose face won't read, even with no internet:
1. On the gym Wi-Fi, open `http://<computer IP>:8099/open` and add it to the home screen.
2. Enter the staff PIN from the config file.
3. **Open door** opens it. **Let a member in** finds a member and opens the door and checks them in.

Each opening shows in GymPulse AI with the staff member's name. After 5 wrong PINs the page waits 5 minutes.
If you can, put members on a separate guest Wi-Fi, so only staff phones can reach this page and the bridge.
The Scan Station tablet must stay on the staff network.

---

## Part 11: Problems and fixes

| Problem | Fix |
|---|---|
| `py` is not recognised | Python isn't on PATH. Reinstall it and tick **Add python.exe to PATH**. |
| "Put your GymPulse door link in bridge_config.json" | The config file is missing or not next to the program. Download it again from Settings. |
| `json.decoder.JSONDecodeError` when starting | A typo in `bridge_config.json`, usually a missing comma or quote. Download a fresh copy and fill it in again. |
| "GymPulse AI not reachable" in the log | No internet. The door keeps working from the saved list; this goes away when the internet is back. |
| "GymPulse AI refused the door link" | The door link changed or door access was switched off. Download a new config file and copy your terminals and PINs into it. |
| Terminal **Test** fails in HTTP Listening | Check the bridge is running, the IP and port `8099` are right, and the firewall rule (Part 6.2). |
| Members don't appear on the terminal | Check the terminal IP and admin password in the config file. The log shows "terminal did not answer" if they're wrong. |
| Scan Station says "Camera blocked" | Redo Part 8.1 step 2 with the exact address, including `http://` and `:8099`, then relaunch Chrome. |
| Scan Station page won't load | The tablet isn't on the same Wi-Fi as the computer, or the computer's address changed (Part 2). |
| Scan Station: "The door computer is not answering" | The bridge stopped. Check Task Scheduler, or restart the computer. |
| Green screen but the door didn't open | Check the terminal IP and password in the config file, and that **Open Door** works in the terminal's web page. |
| A member who just renewed is refused while offline | Their renewal reaches the computer when the internet is back. Staff can let them in from the phone page. |
| Times look wrong | Set the terminal and the computer to West Africa time (UTC+01:00). |

Still stuck? Send a screenshot of the error, never of the config file, to GymPulse AI support.
