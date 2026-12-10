-- Smart Communications: campaign approval queue and per-member delivery ledger.
-- Run once in the Supabase SQL editor before opening the workspace.

create table if not exists public.communication_campaigns (
    id uuid primary key default gen_random_uuid(),
    gym_id uuid not null references public.gyms(id) on delete cascade,
    owner_id uuid not null references auth.users(id) on delete cascade,
    name text not null,
    gym_name text not null default '',
    category text not null check (category in ('operational', 'marketing')),
    purpose text not null,
    channel text not null check (channel in ('email', 'whatsapp')),
    subject text not null default '',
    body text not null,
    audience text not null,
    status text not null default 'draft'
        check (status in ('draft', 'approved', 'scheduled', 'sent', 'cancelled')),
    scheduled_for timestamptz,
    approved_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists communication_campaigns_gym_created_idx
    on public.communication_campaigns (gym_id, created_at desc);

create table if not exists public.communication_events (
    id uuid primary key default gen_random_uuid(),
    gym_id uuid not null references public.gyms(id) on delete cascade,
    member_id uuid not null references public.members(id) on delete cascade,
    campaign_id uuid references public.communication_campaigns(id) on delete set null,
    category text not null check (category in ('operational', 'marketing')),
    channel text not null check (channel in ('email', 'whatsapp', 'sms')),
    status text not null check (status in ('sent', 'skipped', 'failed')),
    detail text not null default '',
    created_at timestamptz not null default now()
);

create index if not exists communication_events_member_recent_idx
    on public.communication_events (gym_id, member_id, category, created_at desc);
create unique index if not exists communication_events_campaign_member_sent_uidx
    on public.communication_events (campaign_id, member_id)
    where campaign_id is not null and status = 'sent';

alter table public.communication_campaigns enable row level security;
alter table public.communication_events enable row level security;

drop policy if exists communication_campaigns_owner_all on public.communication_campaigns;
create policy communication_campaigns_owner_all
    on public.communication_campaigns for all
    using (owner_id = auth.uid())
    with check (owner_id = auth.uid());

drop policy if exists communication_events_owner_all on public.communication_events;
create policy communication_events_owner_all
    on public.communication_events for all
    using (exists (
        select 1 from public.gyms g
        where g.id = communication_events.gym_id
          and g.owner_id = auth.uid()
    ))
    with check (exists (
        select 1 from public.gyms g
        where g.id = communication_events.gym_id
          and g.owner_id = auth.uid()
    ));

grant select, insert, update, delete on public.communication_campaigns to authenticated;
grant select, insert, update, delete on public.communication_events to authenticated;
