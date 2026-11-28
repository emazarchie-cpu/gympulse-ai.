-- =====================================================================
-- GymPulse AI · Phase 59 · Pay in parts, and one payer for a family
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
--
--   payment_plans     a plan split into weekly or monthly parts. Each part paid moves the member's plan end
--                     forward by its share of days, so the door lets them in for exactly what they've paid.
--   members.payer_id  the member who pays for this one (a parent, a spouse): their pay link renews everyone.
-- Companies that pay for staff already use members.company_id (phase 5).
-- =====================================================================

begin;

alter table public.members add column if not exists payer_id uuid references public.members (id) on delete set null;
create index if not exists members_payer on public.members (payer_id) where payer_id is not null;

create table if not exists public.payment_plans (
    id           uuid primary key default gen_random_uuid(),
    gym_id       uuid not null references public.gyms (id) on delete cascade,
    member_id    uuid not null references public.members (id) on delete cascade,
    plan         text not null,
    total        numeric(12, 2) not null check (total > 0),
    parts        integer not null check (parts between 2 and 52),
    every        text not null default 'month' check (every in ('week', 'month')),
    part_amount  numeric(12, 2) not null check (part_amount > 0),
    days_each    integer not null check (days_each > 0),
    paid_parts   integer not null default 0,
    next_due     date not null,
    status       text not null default 'active' check (status in ('active', 'done', 'cancelled')),
    note         text,
    created_by   text,
    created_at   timestamptz not null default now()
);
create index if not exists payment_plans_gym on public.payment_plans (gym_id, status, next_due);
create unique index if not exists payment_plans_one_active on public.payment_plans (member_id) where status = 'active';

alter table public.payment_plans enable row level security;
do $$
begin
    if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'payment_plans'
                   and policyname = 'gp_gym_owner') then
        create policy gp_gym_owner on public.payment_plans for all to authenticated
            using (public.gp_owns_gym(gym_id)) with check (public.gp_owns_gym(gym_id));
    end if;
end $$;

commit;
