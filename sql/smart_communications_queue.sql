-- Smart Communications central delivery queue.
-- Run after sql/smart_communications.sql. Safe to re-run.
begin;

alter table public.communication_events
    add column if not exists source text not null default 'campaign',
    add column if not exists queue_id uuid,
    add column if not exists provider_id text;

create table if not exists public.communication_queue (
    id uuid primary key default gen_random_uuid(),
    gym_id uuid not null references public.gyms(id) on delete cascade,
    member_id uuid not null references public.members(id) on delete cascade,
    campaign_id uuid references public.communication_campaigns(id) on delete set null,
    channel text not null check (channel in ('email','whatsapp','sms')),
    category text not null check (category in ('operational','marketing')),
    purpose text not null default 'Member communication',
    payload jsonb not null default '{}'::jsonb,
    status text not null default 'queued'
        check (status in ('queued','processing','sent','failed','skipped','cancelled')),
    scheduled_for timestamptz not null default now(),
    next_attempt_at timestamptz not null default now(),
    idempotency_key text not null unique,
    attempts integer not null default 0 check (attempts >= 0),
    max_attempts integer not null default 5 check (max_attempts between 1 and 10),
    locked_at timestamptz,
    lock_token uuid,
    provider_id text,
    last_error text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    sent_at timestamptz
);

create index if not exists communication_queue_due_idx
    on public.communication_queue(status, next_attempt_at, created_at)
    where status in ('queued','processing');
create index if not exists communication_queue_gym_idx
    on public.communication_queue(gym_id, created_at desc);

alter table public.communication_queue enable row level security;
drop policy if exists communication_queue_owner_read on public.communication_queue;
create policy communication_queue_owner_read on public.communication_queue
    for select to authenticated
    using (exists (select 1 from public.gyms g where g.id = communication_queue.gym_id
                   and g.owner_id = auth.uid()));
drop policy if exists communication_queue_owner_insert on public.communication_queue;
create policy communication_queue_owner_insert on public.communication_queue
    for insert to authenticated
    with check (exists (select 1 from public.gyms g where g.id = communication_queue.gym_id
                        and g.owner_id = auth.uid()));
drop policy if exists communication_queue_owner_update on public.communication_queue;
create policy communication_queue_owner_update on public.communication_queue
    for update to authenticated
    using (exists (select 1 from public.gyms g where g.id = communication_queue.gym_id
                   and g.owner_id = auth.uid()))
    with check (exists (select 1 from public.gyms g where g.id = communication_queue.gym_id
                        and g.owner_id = auth.uid()));
grant select, insert, update on public.communication_queue to authenticated;
grant all on public.communication_queue to service_role;
grant all on public.communication_events to service_role;

commit;
