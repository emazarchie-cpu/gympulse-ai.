-- GymPulse AI sales compensation
begin;
create table if not exists public.sales_partner_settings (partner_user_id uuid primary key references public.sales_partners(user_id) on delete cascade, first_payment_rate numeric(5,2) not null default 100 check(first_payment_rate between 0 and 100), recurring_rate numeric(5,2) not null default 20 check(recurring_rate between 0 and 100), milestone_targets jsonb not null default '{"gyms_identified":30,"gyms_contacted":25,"demos_completed":5,"trials_activated":3,"conversions":1}'::jsonb, updated_at timestamptz not null default now());
create table if not exists public.sales_commissions (id uuid primary key default gen_random_uuid(), partner_user_id uuid not null references public.sales_partners(user_id) on delete cascade, prospect_id uuid not null references public.sales_prospects(id) on delete cascade, gym_name text not null, payment_reference text not null unique, payment_amount numeric(14,2) not null check(payment_amount>0), commission_rate numeric(5,2) not null check(commission_rate between 0 and 100), commission_amount numeric(14,2) not null check(commission_amount>=0), payment_sequence integer not null check(payment_sequence>=1), payment_verified boolean not null default false, paid_at timestamptz not null, created_at timestamptz not null default now());
create index if not exists sales_commissions_partner_paid_idx on public.sales_commissions(partner_user_id,paid_at desc);
alter table public.sales_partner_settings enable row level security;
alter table public.sales_commissions enable row level security;
drop policy if exists sales_partner_settings_own_read on public.sales_partner_settings;
create policy sales_partner_settings_own_read on public.sales_partner_settings for select to authenticated using(partner_user_id=auth.uid());
drop policy if exists sales_commissions_own_read on public.sales_commissions;
create policy sales_commissions_own_read on public.sales_commissions for select to authenticated using(partner_user_id=auth.uid());
commit;
select tablename,rowsecurity from pg_tables where schemaname='public' and tablename in ('sales_partner_settings','sales_commissions');