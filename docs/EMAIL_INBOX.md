# Email replies in GymPulse AI

When a member replies to an email from their gym, the reply appears in **Follow-ups → Inbox**, next to their
WhatsApp and member-app messages. Until this is set up, replies go to the gym's own company email (as before).

## How it works
1. Every gym email goes out with Reply-To `<gym-name>@reply.usegympulseai.com` (gyms.reply_slug)
   (`gympulse_campaigns.inbound_address`).
2. Resend receives the reply (MX record on `reply.usegympulseai.com`) and calls the
   `email-inbound` Supabase function (webhook event `email.received`).
3. The function checks Resend's signature, fetches the text, keeps only what the member wrote (not the quoted
   email) and saves it in `messages` (channel `email`, direction `in`). The sender is matched to a member by email.

## One-time setup (founder)
1. **Resend → Domains → Add domain:** `reply.usegympulseai.com`. Turn on **Receiving**. Resend shows an
   **MX record**. Add it at the domain's DNS provider, exactly as shown, and wait until Resend says verified.
2. **Supabase → Edge Functions:** deploy `email-inbound` with JWT verification **off**.
3. **Resend → Webhooks → Add webhook:**
   - URL: `https://<project>.supabase.co/functions/v1/email-inbound`
   - Event: `email.received`
   - Copy the **signing secret** (starts with `whsec_`).
4. **Supabase → Edge Functions → Secrets:** add `RESEND_WEBHOOK_SECRET` (the signing secret) and
   `RESEND_API_KEY` (the same key Render uses). Paste them there only, never in chat.
5. **Render → Environment:** add `EMAIL_INBOUND_DOMAIN` = `reply.usegympulseai.com`. Render restarts the app.
   From then on, new emails carry the GymPulse reply address.
6. Test: send yourself a template from Follow-ups → Templates → Send me a test, reply to it, and check the Inbox.
   (A reply from an email that isn't a member's shows with the sender's address and can be answered from your
   own email.)

## Notes
- Turning it off: remove `EMAIL_INBOUND_DOMAIN` on Render. Replies go back to the gym's company email.
- Replies are matched once (by Resend's email id), so a retried webhook never creates duplicates.
