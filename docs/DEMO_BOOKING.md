# Book a demo

**How it works:**
- Every public **Book a demo** button opens `usegympulseai.com/?start=1`.
- The gym owner completes one form with their name, **work email**, WhatsApp number, gym details, account password and a preferred available demo time.
- The same work email is used for the gym owner's GYMPULSE AI login, demo booking confirmation and future account communication.
- Submitting the form creates the owner's account and books the setup demo in one flow. There is no separate demo-only booking route for new prospects.
- The prospect receives the account confirmation and demo booking emails. The founder receives the booking details and calendar invite.
- After email verification, the owner signs in with their work email and the password they created. Before onboarding is completed, the account shows the booked-demo waiting screen.
- During the Google Meet call, the founder guides the gym through setup. In Admin → Gyms, the founder selects **Set-up done** to unlock the workspace, start the 30-day trial and send the founder welcome email.
- Existing demo cancellation links remain supported.


## Set-up (one time)

1. **Supabase:** run `sql/demo_bookings.sql` in the SQL Editor.
2. **Your Google Meet link:** open Google Calendar, create an event called "GymPulse AI demos" with Google Meet, and copy its Meet link. That link stays the same, so every demo uses it.
3. **Render:** go to your service → Environment and add:

| Name | Value |
|---|---|
| `DEMO_MEET_LINK` | your Meet link, for example `https://meet.google.com/abc-defg-hij` |
| `DEMO_OWNER_EMAIL` | where bookings are sent (default `emmanuel@usegympulseai.com`) |
| Platform sender | `GYMPULSE AI <notification@usegympulseai.com>` (or `PLATFORM_EMAIL_FROM` if overridden) |
| `DEMO_DAYS` | optional, default `Mon,Tue,Wed,Thu,Fri` |
| `DEMO_HOURS` | optional, first and last start time, default `10:00-16:30` |
| `RESEND_API_KEY`, `EMAIL_FROM` | email sending, from resend.com (also used by Follow-ups) |

Without the email settings, bookings are still saved and the confirmation page still gives the client the Meet link and calendar invite, but no emails are sent.

You can see every booking in Supabase → Table Editor → `demo_bookings`.
