# Smart Communications queue setup

The queue is a reliability layer, not a waiting period. A message becomes eligible at its scheduled_for time; the worker picks the earliest due message first. For near-real-time delivery, run the continuous worker as a dedicated Render Background Worker. GitHub Actions remains a five-minute safety-net runner if the always-on worker is temporarily unavailable.

## One-time Supabase setup

Run these SQL files in order in the Supabase SQL editor:

1. sql/smart_communications.sql (base campaigns and delivery ledger)
2. sql/smart_communications_queue.sql (durable queue and queue metadata)

The queue migration is additive and safe to re-run. It does not alter member, payment, renewal, or existing message records.

## Near-real-time worker (recommended)

Create a separate Background Worker in the Render dashboard using the same GymPulse AI repository and deployment branch:

- Build command: pip install -r requirements.txt
- Start command: python scripts/process_communication_queue.py --continuous --poll-seconds 1 --workers 4
- Add the environment variables listed below.
- Keep the worker running independently of the web service. Do not replace the existing GymPulse AI web service start command.

The continuous worker checks for due messages approximately every second and runs up to four independent consumers. Each consumer claims one job at a time using the database atomic status/lock check, so multiple consumers cannot intentionally claim the same job. Under normal load, queue pickup should be close to the scheduled time; provider/network processing can still affect final arrival.

## Fallback runner

GitHub Actions also runs .github/workflows/smart-communications-queue.yml every five minutes and can be manually triggered. It is a recovery fallback, not the primary delivery clock. It shares the same atomic job-claim logic with the continuous worker, so both can safely be active.

Required environment variables / GitHub secrets:

- SUPABASE_URL
- SUPABASE_SERVICE_ROLE_KEY
- RESEND_API_KEY
- WHATSAPP_TOKEN
- WHATSAPP_PHONE_ID

Termii secrets are optional and are only used for existing SMS fallback.

## Delivery behavior

- Scheduled email campaigns are snapshotted into one queue row per recipient when saved.
- Jobs are not processed before scheduled_for; due jobs are ordered by intended delivery time, then creation time.
- Automatic renewal, inactivity, welcome, birthday, loyalty and related messages are queued by the existing daily trigger scan.
- Expiry-day renewal notices are queued by the existing renewal orchestrator; Paystack charging remains unchanged.
- Payment receipts and failed automatic-renewal notices enter the same queue.
- Queue rows use a unique idempotency key, bounded retries, worker leases, and provider-level email idempotency.
- Transient provider failures retry after 30 seconds, then 60 seconds, 120 seconds and increasing intervals up to 30 minutes. Permanent opt-outs and missing channel configuration are recorded as skipped/final outcomes.
- Database triggers cancel queued inactivity follow-ups after a member checks in and cancel pending renewal notices when membership dates change. Cancellations are written to the communication event ledger.
- Email and WhatsApp retain their existing unsubscribe / STOP behavior. Marketing queue sends observe a seven-day cap; operational messages are not subject to that cap.
- The existing messages table remains the member inbox ledger. Smart Communications history combines it with queue delivery events, so manual replies and legacy member senders are visible too.

## Operational notes

- A scheduled email campaign is queued for its selected audience at save time. Editing the audience later does not rewrite that snapshot.
- WhatsApp campaigns are not scheduled from the generic campaign composer. They require an approved Meta template mapping.
- This worker does not run Paystack charges. The renewal orchestrator continues to own charging and only queues member-facing renewal notifications.
- This is a near-real-time processing target, not a guarantee of exact recipient-device arrival. Resend, Meta/WhatsApp, SMS carriers, recipient connectivity, and provider rate limits remain outside GymPulse AI's control.
