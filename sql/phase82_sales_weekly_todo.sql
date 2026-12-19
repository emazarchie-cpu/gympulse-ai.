-- GymPulse AI · Founder's weekly sales to-do (gympulse_sales_planner.py, Admin -> Sales)
-- One row per week (Monday). tasks is a list of {day, task, status, notes}. Additive.
-- Only the server key (Admin) reads and writes it: RLS on, no policies.
begin;

create table if not exists public.sales_weekly_todos (
  week_start date primary key,
  tasks      jsonb not null default '[]'::jsonb,
  notes      text not null default '',
  updated_at timestamptz not null default now()
);

alter table public.sales_weekly_todos enable row level security;

commit;

-- Check: should return one row with rls_on = true
select relname, relrowsecurity as rls_on from pg_class where relname = 'sales_weekly_todos';
