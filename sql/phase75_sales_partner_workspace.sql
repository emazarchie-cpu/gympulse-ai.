-- GymPulse AI · Sales Partner workspace
-- Additive migration. Does not alter gym staff, members, payments, renewals or retention tables.
begin;

create table if not exists public.sales_partners (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null unique references auth.users(id) on delete cascade,
  full_name text not null,
  email text not null unique,
  status text not null default 'active' check (status in ('active','inactive')),
  created_at timestamptz not null default now()
);

create table if not exists public.sales_daily_checkins (
  id uuid primary key default gen_random_uuid(),
  partner_user_id uuid not null references public.sales_partners(user_id) on delete cascade,
  checkin_date date not null default (now() at time zone 'Africa/Lagos')::date,
  start_note text,
  end_note text,
  wins text,
  blockers text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique(partner_user_id, checkin_date)
);

create table if not exists public.sales_prospects (
  id uuid primary key default gen_random_uuid(),
  partner_user_id uuid not null references public.sales_partners(user_id) on delete cascade,
  gym_name text not null,
  city text,
  contact_name text,
  contact_role text,
  email text,
  phone text,
  source text,
  status text not null default 'Identified'
    check (status in ('Identified','Contacted','Conversation','Demo booked','Demo completed','Trial active','Won','Not now','Lost')),
  pain_points text,
  ideal_solution text,
  conversation_notes text,
  next_follow_up_at timestamptz,
  last_contacted_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.sales_activities (
  id uuid primary key default gen_random_uuid(),
  partner_user_id uuid not null references public.sales_partners(user_id) on delete cascade,
  prospect_id uuid references public.sales_prospects(id) on delete set null,
  activity_date date not null default (now() at time zone 'Africa/Lagos')::date,
  activity_type text not null check (activity_type in ('outreach','meaningful_conversation','demo_booked','demo_completed','trial_activated','follow_up','conversion')),
  notes text,
  created_at timestamptz not null default now()
);

create table if not exists public.sales_weekly_reports (
  id uuid primary key default gen_random_uuid(),
  partner_user_id uuid not null references public.sales_partners(user_id) on delete cascade,
  week_start date not null,
  week_end date not null,
  metrics jsonb not null default '{}'::jsonb,
  sent_at timestamptz,
  created_at timestamptz not null default now(),
  unique(partner_user_id, week_start)
);

create index if not exists sales_prospects_partner_created_idx on public.sales_prospects(partner_user_id, created_at desc);
create index if not exists sales_prospects_partner_status_idx on public.sales_prospects(partner_user_id, status);
create index if not exists sales_activities_partner_date_idx on public.sales_activities(partner_user_id, activity_date desc);
create index if not exists sales_followups_due_idx on public.sales_prospects(partner_user_id, next_follow_up_at)
  where next_follow_up_at is not null;

alter table public.sales_partners enable row level security;
alter table public.sales_daily_checkins enable row level security;
alter table public.sales_prospects enable row level security;
alter table public.sales_activities enable row level security;
alter table public.sales_weekly_reports enable row level security;

drop policy if exists sales_partner_self_read on public.sales_partners;
create policy sales_partner_self_read on public.sales_partners for select to authenticated using (user_id = auth.uid());

drop policy if exists sales_checkin_own on public.sales_daily_checkins;
create policy sales_checkin_own on public.sales_daily_checkins for all to authenticated
  using (partner_user_id = auth.uid())
  with check (partner_user_id = auth.uid());

drop policy if exists sales_prospects_own on public.sales_prospects;
create policy sales_prospects_own on public.sales_prospects for all to authenticated
  using (partner_user_id = auth.uid())
  with check (partner_user_id = auth.uid());

drop policy if exists sales_activities_own on public.sales_activities;
create policy sales_activities_own on public.sales_activities for all to authenticated
  using (partner_user_id = auth.uid())
  with check (partner_user_id = auth.uid());

drop policy if exists sales_reports_own_read on public.sales_weekly_reports;
create policy sales_reports_own_read on public.sales_weekly_reports for select to authenticated
  using (partner_user_id = auth.uid());

-- No authenticated insert/update/delete policy on sales_weekly_reports.
-- Weekly reporting is written by the server-side service role only.

commit;

select tablename, rowsecurity from pg_tables
where schemaname='public' and tablename like 'sales_%'
order by tablename;
