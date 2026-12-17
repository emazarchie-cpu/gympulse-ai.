# Book a demo

**How it works:**
- Every public **Book a demo** button opens `usegympulseai.com/?start=1`.
- The gym owner completes one form with their name, **work email**, WhatsApp number, gym details, account password and a preferred available demo time.
- The same work email is used for the gym owner's GYMPULSE AI login, demo booking confirmation and future account communication.
- Submitting the form creates the owner's account and books the setup demo in one flow. There is no separate demo-only booking route for new prospects.
- The prospect receives the account confirmation and demo booking emails. The founder receives the booking details and calendar invite.
- After email verification, the owner signs in with their work email and the password they created. Before onboarding is completed, the account shows the booked-demo waiting screen.
- During the Zoho Meeting call, the founder guides the gym through setup. In Admin → Gyms, the founder selects **Set-up done** to unlock the workspace, start the 30-day trial and send the founder welcome email.
- Existing demo cancellation links remain supported.


## Set-up (one time)

1. **Supabase:** run `sql/demo_bookings.sql` in the SQL Editor.
2. **Zoho API Console:** create a server-based OAuth client for your Zoho account. Generate a refresh token with offline access and these scopes: `ZohoCalendar.event.CREATE`, `ZohoCalendar.event.READ`, `ZohoCalendar.event.DELETE`, `ZohoCalendar.calendar.READ`, and `ZohoMeeting.meeting.ALL`. Keep the client secret and refresh token private; they belong only in Render environment variables.
3. **Zoho Calendar:** choose the calendar where demo events should be created and obtain its Calendar UID using the Zoho Calendar API's list-calendars endpoint.
4. **Supabase:** run `sql/zoho_demo_booking_migration.sql` in SQL Editor once before enabling demo bookings. It stores each Zoho event UID against its booking so cancellation removes the Zoho Calendar event as well.
5. **Render:** go to your service → Environment and add:

| Name | Value |
|---|---|
| `ZOHO_CLIENT_ID` | OAuth client ID from Zoho API Console |
| `ZOHO_CLIENT_SECRET` | OAuth client secret from Zoho API Console |
| `ZOHO_REFRESH_TOKEN` | offline refresh token with the scopes above |
| `ZOHO_CALENDAR_UID` | UID of the calendar that should receive demo events |
| `ZOHO_ACCOUNTS_URL` | optional; defaults to `https://accounts.zoho.com`; use your Zoho data-centre accounts URL if different |
| `ZOHO_CALENDAR_API_BASE` | optional; defaults to `https://calendar.zoho.com`; use your Zoho data-centre Calendar API base if different |
| `GYMPULSE_BOOKING_TIMEZONE` | optional; defaults to `Africa/Lagos`
| `DEMO_OWNER_EMAIL` | where bookings are sent (default `emmanuel@usegympulseai.com`) |
| Platform sender | `GYMPULSE AI <notification@usegympulseai.com>` (or `PLATFORM_EMAIL_FROM` if overridden) |
| `DEMO_DAYS` | optional, default `Mon,Tue,Wed,Thu,Fri` |
| `DEMO_HOURS` | optional, first and last start time, default `10:00-16:30` |
| `RESEND_API_KEY`, `EMAIL_FROM` | email sending, from resend.com (also used by Follow-ups) |

With Zoho configured, each booking creates a calendar event and a unique Zoho Meeting link. The client and founder continue to receive the existing confirmation emails and attached .ics invites through Resend. If Zoho event creation fails, the booking is retained, the founder notification records the error, and the meeting link must be followed up manually. When a client cancels, the booking is cancelled in Supabase and the matching Zoho Calendar event is deleted. Without the email settings, calendar events can still be created, but confirmation emails are not sent.

You can see every booking in Supabase → Table Editor → `demo_bookings`.
