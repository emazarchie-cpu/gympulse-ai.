-- GymPulse AI · Resend delivery webhook events
-- Run once in Supabase SQL Editor. Safe to run repeatedly.
begin;

create table if not exists public.resend_webhook_events (
    event_id text primary key,
    event text not null,
    email_id text not null,
    payload jsonb not null default '{}'::jsonb,
    status text not null default 'processing',
    received_at timestamptz not null default now(),
    processed_at timestamptz,
    error text
);

create index if not exists resend_webhook_email_idx
    on public.resend_webhook_events (email_id, received_at desc);

alter table public.resend_webhook_events enable row level security;
revoke all on public.resend_webhook_events from anon, authenticated;
grant select, insert, update on public.resend_webhook_events to service_role;

commit;

select to_regclass('public.resend_webhook_events') as resend_webhook_events_table;
