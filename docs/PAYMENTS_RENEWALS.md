# Automated membership renewals and Paystack webhooks

GymPulse reuses its existing Paystack checkout and reusable-authorisation flow.
It does not store card numbers. Reusable authorisation codes are kept in the
server-only `platform_settings` record (`member_cards`) and are accessed only
with the Supabase service-role client. Never expose that key or authorisation
codes to Streamlit/browser code, logs, WhatsApp messages, or support tickets.

## 1. Apply the database migration

In Supabase → SQL Editor, run:

`sql/phase62_secure_renewals.sql`

This creates:
- `renewal_preferences`: member consent/status and safe card display metadata.
- `renewal_attempts`: one row per dated charge attempt, with a unique Paystack reference.
- `paystack_webhook_events`: idempotent webhook event journal. The receiver redacts reusable authorisation codes before storing payloads.

All three tables have RLS enabled and no authenticated/anon policies. The webhook and scheduled worker use the service-role key. Existing gym ownership is retained by the `gym_id` foreign keys; gym clients cannot query these operational tables directly.

The existing `platform_settings` table has RLS enabled and only an authenticated read policy for the `pricing` key. Existing `member_cards` and `gym_paystack` values remain inaccessible to authenticated clients.

## 2. Deploy the FastAPI webhook service

Deploy this repository as a separate Render **Web Service** (not the Streamlit service).

- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn webhook_receiver:app --host 0.0.0.0 --port $PORT`
- Health check path: `/`

Set these environment variables on that web service:
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `PAYSTACK_SECRET_KEY`
- `WHATSAPP_VERIFY_TOKEN`
- `WHATSAPP_APP_SECRET` (for the existing Meta WhatsApp receiver)
- `RESEND_API_KEY` and `EMAIL_FROM` (for email fallback receipts/failure notices)
- `EMAIL_WEBHOOK_SECRET` (only if inbound email webhook authentication is used)
- `RESEND_WEBHOOK_SECRET` (required to verify Resend delivery callbacks)

Set `PAYSTACK_SECRET_KEY` on both the main Streamlit Render service (for checkout/verification) and this webhook service (for signature verification). Do not use the public/anon Supabase key as the webhook's database credential. Do not paste secrets into GitHub files or chat.

The Paystack callback is:

`https://<your-webhook-service-domain>/paystack/webhook`

The `/whatsapp` and `/email` routes remain available for deployments already using this FastAPI receiver. If Meta WhatsApp is currently configured to use GymPulse's Supabase `whatsapp-webhook` Edge Function, leave that callback unchanged; the new Paystack route does not replace it.

### Resend delivery-status callback

Configure a Resend webhook in the Resend dashboard (Webhooks) with this endpoint:

`https://<your-webhook-service-domain>/resend/webhook`

Subscribe to these email events:
- `email.sent`
- `email.delivered`
- `email.delivery_delayed`
- `email.bounced`
- `email.complained`
- `email.failed`
- `email.suppressed`
- `email.opened`
- `email.clicked`

Copy the webhook signing secret (starts with `whsec_`) into the Render webhook service as `RESEND_WEBHOOK_SECRET`. This is separate from `RESEND_API_KEY`. The receiver verifies the Svix signature against the raw body and rejects stale or invalid signatures. Events are deduplicated by Resend's `svix-id`; delivery status updates the matching outgoing `messages.provider_id` record. A complaint also opts that member out of future GymPulse email.

Run `sql/phase63_resend_delivery_webhooks.sql` in Supabase before enabling the Resend webhook. Events matching a gym-member outgoing email update its delivery status. Valid Resend events for platform emails that are not stored in the gym-member `messages` table (such as public demo-booking confirmations and founder/admin emails) are acknowledged and recorded as ignored, rather than returning repeated 5xx responses that can cause Resend to disable the webhook.

## 3. Configure Paystack

In Paystack Dashboard → Settings → API Keys & Webhooks:

1. Set the webhook URL to the callback above.
2. Use the same secret key in the service environment as `PAYSTACK_SECRET_KEY`.
3. Enable the transaction and subscription/invoice notifications available to your account, including:
   - `charge.success`
   - `charge.failed` (where available)
   - `subscription.create`
   - `subscription.disable`
   - `invoice.create`
   - `invoice.payment_failed`
4. Save and use Paystack's test mode first.

The receiver verifies `x-paystack-signature` against the raw request body with HMAC-SHA512 and constant-time comparison. It persists an event key before processing, ignores already-processed duplicates, and returns a retryable 5xx if processing fails. A successful charge is independently verified against Paystack before GymPulse applies it to a membership. A browser redirect is never treated as proof of payment.

## 4. Configure scheduled processing

The dedicated GitHub Actions workflow `.github/workflows/membership-renewals.yml` runs the exact-date renewal worker daily at 07:30 UTC (08:30 Lagos), independently of general marketing/engagement messages. It requires these GitHub Actions secrets:

- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `PAYSTACK_SECRET_KEY`
- `WHATSAPP_TOKEN`
- `WHATSAPP_PHONE_ID`
- `RESEND_API_KEY` and `EMAIL_FROM` (email fallback)

The workflow sends renewal choices on the membership expiry date to members without automatic renewal. It charges only members who explicitly opted in during Paystack checkout/bank mandate. General automatic messages run separately and do not trigger a second card charge. It does not depend on anyone opening the dashboard.

Run the workflow manually with `dry_run=true` first. The dry run lists planned charges/messages without sending or charging.

## 5. WhatsApp template approval

In GymPulse AI → Admin → WhatsApp, submit the updated templates to Meta:
- `gp_renewal_reminder` (two reply buttons: Enable auto-renew / Renew manually)
- `gp_renewal_payment_failed` (includes the member's secure manual renewal link)

Meta must approve the templates before out-of-session template messages can be delivered. Until approved, WhatsApp may reject them; the payment system still records the failure and retains the manual renewal link in the member's secure GymPulse payment page.

Members who choose automatic renewal are directed to the existing secure Paystack checkout and must tick the explicit automatic-renewal consent checkbox. The member can turn it off from the same private payment link.

## 6. Security and operational behaviour

- Charge attempts are persisted before calling Paystack. Each attempt has a unique reference and each member/date has a unique attempt number.
- Up to three distinct declined attempts are allowed during the three-day recovery window. An ambiguous timeout remains `processing` and is not blindly retried, avoiding accidental double debit. Verify/reconcile such references before manually clearing an attempt.
- A failed charge never extends a membership. A successful payment is verified server-to-server and applied through the existing revenue/payment logic.
- Duplicate Paystack webhooks are idempotent.
- Do not manually edit `member_cards` or copy authorisation codes out of Supabase.
- Use test keys and Paystack test authorisations before enabling live charging.

## 7. Dashboard

Payments & Renewals → Collect renewals shows renewal health: upcoming, automatic, manual, successful Paystack payments, failed attempts and outstanding/lapsed renewals. The legacy bank-details/payment-page card is removed; the Paystack settlement account connection remains the controlled route for directing gym settlements.
