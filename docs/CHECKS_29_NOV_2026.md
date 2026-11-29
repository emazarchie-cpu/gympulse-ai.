# Checks: everything shipped on 29 November 2026

Try each one on the live site (usegympulseai.com) with a test member, not a real one. Tick as you go.
Pull requests #288 to #302.

Before you start:
- Use your test gym and a test member (for example "Test renew").
- Open their **member app** on your phone: **Member Management → Member tools → Member app**, pick the
  member, then **Open their app**.
- Things marked **needs set-up** won't work until a key or template is added. That's expected.

---

## 1. Front desk follows the door rules (#288)
- [ ] **Check-in → Check in**: search a member whose plan has ended. You see a red stop box with the reason,
      and **Let them in anyway**. They are not checked in until you press it.
- [ ] A member who is fine checks in straight away.

## 2. Gym colour (#288)
**Follow-ups → Templates**, open a template, then **Design**.
- [ ] Your logo's colours appear as swatches. Tap one.
- [ ] Type a code such as `#1F2A44`. The preview changes.
- [ ] **Pick by eye** lets you choose without knowing the code.

## 3. Pay on the spot: no owing (#289)
- [ ] **Check-in → Shop**: add an item. **Pay by QR** shows a QR code. Pay it with a test card or transfer and
      the sale marks itself paid within a few seconds.
- [ ] There is no "On their balance" or "Add a balance owed" option anywhere. The front desk says members
      can't owe.

## 4. Gym buddies, groups of up to 10 (#289)
- [ ] **Grow → Engagement → Gym buddies**: make a group from the suggestions, add a member, then end it.
- [ ] The member app shows their buddy group.

## 5. Personal training paid in parts (#289)
- [ ] Member profile → **Membership → Personal training in parts**: create a package (for example 12 sessions in 4 parts).
- [ ] In the member app, only the sessions already paid for can be booked.
- [ ] Paying the next part unlocks the next sessions.

## 6. Member app upgrades (#290, #297)
- [ ] The door code on the home screen is bigger, with a white border, and changes every 30 seconds.
- [ ] Turn on aeroplane mode: the code still shows and still changes (it's made on the phone).
- [ ] **Freeze** it yourself: pick a start date and length (if the gym allows freezes under **Grow → Freeze**).
- [ ] After a check-in, "How was your workout?" asks for 1 to 5. A low rating shows on the **Dashboard**.
- [ ] Book a full class: you join the **waitlist**. When someone cancels, the first person moves in.
- [ ] **Settings → Preferences → Sunday summary to members**: switch on. Members get a summary on Sundays
      (by WhatsApp **needs set-up**: approved templates).

## 7. Classes (#291, #292, #293)
- [ ] **Check-in → Classes → Add class**: the date starts on tomorrow. A time that has passed is refused.
- [ ] In the member app, a class that ended less than 24 hours ago shows as **Ended**. Older ones disappear.
- [ ] **Weekly timetable**: add a repeating class (for example Mondays and Wednesdays at 6pm). The next 3 weeks
      fill in by themselves.
- [ ] **Share the timetable → Open the timetable**: the public page opens with no login.
- [ ] Download the **poster**: a full week fits, with a "Scan to book" QR.

## 8. Front desk and member app extras (#294)
- [ ] Check in a member on a milestone visit (10th, 25th, 50th...) or back after 14+ days. The front desk sees
      a line to say to them.
- [ ] Member app: **Book a class** and **Renew** shortcuts jump to the right place.
- [ ] **Add this app to your home screen** explains the steps for iPhone and Android. Follow them.
- [ ] SMS when WhatsApp can't reach someone. **Needs set-up:** a Termii key and sender ID in Render.

## 9. Plans, branches, trainers, receipts (#295)
- [ ] **Settings → Plans → Add a plan**: make "Weekend only", then give it to the test member on their profile
      (**Plan**). On a weekday, the door and the Scan Station refuse them with "weekends only".
- [ ] Make a 10-class pack. Booking a class uses one; paying refills it.
- [ ] With 2 branches: a plan marked **Valid at all my branches** checks in at the other branch.
- [ ] **Grow → Team & reports → Trainer results**: shows each trainer's sessions, results and pay. CSV
      download works.
- [ ] WhatsApp receipt after a payment. **Needs set-up:** the `gp_payment_receipt` template approved by Meta.

## 10. Staff access levels (#296)
- [ ] **Grow → Team & reports → Team**: add someone as **Receptionist**. Log in as them: they see only
      Check-in, members, payments, Settings and FAQs.
- [ ] Add an **Accountant**: they see payments and members only.
- [ ] A **Manager** sees what staff always saw.

## 11. Scan Station (#296, #298, #299, #300)
**Settings → Check-in devices → Scan Station → Open the Scan Station link**, on a tablet or second phone.
- [ ] Allow the camera. Hold up the member app's live code: a full-screen green **Welcome** with a tick, and
      the phone vibrates.
- [ ] At the same moment, the member's phone shows **"You're checked in"**.
- [ ] A screenshot of the code, shown a minute later: red screen, "Old or copied code".
- [ ] The 8-character code typed or shown as a picture: refused, "Use the live code in your member app".
- [ ] A member whose plan has ended: red screen with the reason.
- [ ] With the door bridge running, the green screen says **Door open**. **Needs set-up:** Hikvision terminal
      and bridge (Robo Fitness install).

## 12. Scan Station without internet (#301, #302)
**Needs set-up:** the door bridge on the gym computer. Follow [the install guide](HIKVISION_INSTALL_GUIDE.md), Part 8.
- [ ] Android tablet on the gym Wi-Fi opens `http://<computer IP>:8099/scan`.
- [ ] Unplug the internet. A paid member's live code: green, door opens.
- [ ] An expired member: refused. A screenshot a minute old: refused.
- [ ] Plug the internet back in: the offline check-ins appear in **Door access → At the door today**.

---

## Still waiting on set-up (not bugs)
- WhatsApp templates approved in Meta (`gp_owner_morning`, `gp_payment_receipt`).
- `ANTHROPIC_API_KEY` in Supabase for the WhatsApp assistant.
- Termii key and sender ID in Render for SMS.
- A real Hikvision terminal for the door tests.

Found something wrong? Note the check number, what you did and a screenshot (hide any keys or passwords).
