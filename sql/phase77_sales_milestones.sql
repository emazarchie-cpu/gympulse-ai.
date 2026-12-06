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


-- Lifetime counts keep milestone progress cumulative instead of resetting every Monday.
create or replace function public.sales_partner_lifetime_metrics(p_partner_user_id uuid)
returns jsonb language plpgsql stable security definer set search_path = public as $function$
begin
  if auth.uid() is distinct from p_partner_user_id and coalesce(auth.role(), '') <> 'service_role' then
    raise exception 'Not authorized to read these sales metrics';
  end if;
  return jsonb_build_object(
    'gyms_identified', (select count(*) from public.sales_prospects where partner_user_id = p_partner_user_id),
    'gyms_contacted', (select count(*) from public.sales_activities where partner_user_id = p_partner_user_id and activity_type = 'outreach'),
    'meaningful_conversations', (select count(*) from public.sales_activities where partner_user_id = p_partner_user_id and activity_type = 'meaningful_conversation'),
    'demos_booked', (select count(*) from public.sales_activities where partner_user_id = p_partner_user_id and activity_type = 'demo_booked'),
    'demos_completed', (select count(*) from public.sales_activities where partner_user_id = p_partner_user_id and activity_type = 'demo_completed'),
    'trials_activated', (select count(*) from public.sales_activities where partner_user_id = p_partner_user_id and activity_type = 'trial_activated'),
    'conversions', (select count(*) from public.sales_activities where partner_user_id = p_partner_user_id and activity_type = 'conversion')
  );
end;
$function$;
revoke all on function public.sales_partner_lifetime_metrics(uuid) from public, anon;
grant execute on function public.sales_partner_lifetime_metrics(uuid) to authenticated, service_role;


-- Enforce the agreed 10% maximum across all milestone option records for one partner.
create or replace function public.enforce_sales_partner_equity_cap()
returns trigger language plpgsql security definer set search_path = public as $function$
declare
  committed_total numeric(8,3);
begin
  perform 1 from public.sales_partners where user_id = new.partner_user_id for update;
  select coalesce(sum(option_percentage), 0) into committed_total
    from public.sales_partner_equity_milestones
    where partner_user_id = new.partner_user_id and milestone_id <> new.milestone_id;
  if committed_total + coalesce(new.option_percentage, 0) > 10 then
    raise exception 'Total contractual options for a partner cannot exceed 10%%';
  end if;
  return new;
end;
$function$;
drop trigger if exists sales_partner_equity_cap on public.sales_partner_equity_milestones;
create trigger sales_partner_equity_cap before insert or update on public.sales_partner_equity_milestones
for each row execute function public.enforce_sales_partner_equity_cap();
revoke all on function public.enforce_sales_partner_equity_cap() from public, anon, authenticated;

commit;

select tablename, rowsecurity
from pg_tables
where schemaname='public'
  and tablename in ('sales_partner_milestones','sales_partner_equity_milestones')
order by tablename;
