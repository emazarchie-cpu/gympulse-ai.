# Smart Communications queue setup

The queue worker runs independently of the Streamlit owner session.

## One-time Supabase setup

Run these SQL files in order in the Supabase SQL editor:

1. `sql/smart_communications.sql` (base campaigns and delivery ledger)
2. `sql/smart_communications_queue.sql` (durable queue and queue metadata)

The queue migration is additive and safe to re-run. It does not alter member, payment, renewal, or existing message records.

## Background processing

GitHub Actions runs `.github/workflows/smart-communications-queue.yml` every five minutes. It requires the existing repository secrets:

- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `RESEND_API_KEY`
- `WHATSAPP_TOKEN`
- `WHATSAPP_PHONE_ID`

Termii secrets are optional and are only used for existing SMS fallback.

## Delivery behavior

- Scheduled email campaigns are snapshotted into one queue row per recipient when saved.
- Automatic renewal, inactivity, welcome, birthday, loyalty and related messages are queued by the existing daily trigger scan.
- Expiry-day renewal notices are queued by the existing renewal orchestrator; Paystack charging remains unchanged.
- Payment receipts and failed automatic-renewal notices enter the same queue.
- Queue rows use a unique idempotency key, bounded retries, worker leases, and provider-level email idempotency.
- Database triggers cancel queued inactivity follow-ups after a member checks in and cancel pending renewal notices when membership dates change. Cancellations are written to the communication event ledger.
- Email and WhatsApp retain their existing unsubscribe / STOP behavior. Marketing queue sends observe a seven-day cap; operational messages are not subject to that cap.
- The existing `messages` table remains the member inbox ledger. Smart Communications history combines it with queue delivery events, so manual replies and legacy member senders are visible too.

## Operational notes

- A scheduled email campaign is queued for its selected audience at save time. Editing the audience later does not rewrite that snapshot.
- WhatsApp campaigns are not scheduled from the generic campaign composer. They require an approved Meta template mapping.
- A worker job is retried after transient failures up to the configured maximum. Permanent opt-outs and missing channel configuration are recorded as skipped/final outcomes.
- This worker does not run Paystack charges. The renewal orchestrator continues to own charging and only queues member-facing renewal notifications.
- Manual one-to-one and bulk sends remain immediate so the owner/staff experience is not delayed; they continue to write to the shared `messages` ledger shown in Message History.
