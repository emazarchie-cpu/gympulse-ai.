-- GymPulse AI · Phase 77 · Shared sales milestones with founder-only equity records
-- Run once in Supabase SQL Editor. Additive; does not modify gym operations or existing compensation.
begin;

create table if not exists public.sales_partner_milestones (
  id uuid primary key default gen_random_uuid(),
  partner_user_id uuid not null references public.sales_partners(user_id) on delete cascade,
  milestone_key text not null,
  title text not null,
  description text,
  metric_key text not null check (metric_key in (
    'gyms_identified','gyms_contacted','meaningful_conversations',
    'demos_booked','demos_completed','trials_activated','conversions'
  )),
  target_value integer not null check (target_value > 0),
  display_order integer not null default 0,
  status text not null default 'in_progress'
    check (status in ('in_progress','pending_review','approved')),
  founder_note text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique(partner_user_id, milestone_key)
);

create index if not exists sales_partner_milestones_partner_idx
  on public.sales_partner_milestones(partner_user_id, display_order, created_at);

-- Equity is deliberately stored separately. There is no authenticated policy,
-- so a partner cannot query percentages, even by calling Supabase directly.
create table if not exists public.sales_partner_equity_milestones (
  id uuid primary key default gen_random_uuid(),
  milestone_id uuid not null unique references public.sales_partner_milestones(id) on delete cascade,
  partner_user_id uuid not null references public.sales_partners(user_id) on delete cascade,
  option_percentage numeric(6,3) check (option_percentage >= 0 and option_percentage <= 10),
  agreement_reference text,
  founder_only_note text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table public.sales_partner_milestones enable row level security;
alter table public.sales_partner_equity_milestones enable row level security;

drop policy if exists sales_partner_milestones_self_read on public.sales_partner_milestones;
create policy sales_partner_milestones_self_read
  on public.sales_partner_milestones for select to authenticated
  using (partner_user_id = auth.uid());

-- No partner insert/update/delete policy. Founder writes use the server service role.
revoke all on public.sales_partner_equity_milestones from anon, authenticated;
grant all on public.sales_partner_equity_milestones to service_role;

-- The partner can read only milestone progress fields. Equity is not in this table.
grant select on public.sales_partner_milestones to authenticated;
revoke insert, update, delete on public.sales_partner_milestones from authenticated;

commit;

select tablename, rowsecurity
from pg_tables
where schemaname='public'
  and tablename in ('sales_partner_milestones','sales_partner_equity_milestones')
order by tablename;
