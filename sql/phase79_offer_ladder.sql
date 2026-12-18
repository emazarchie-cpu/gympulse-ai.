-- =====================================================================
-- GymPulse AI · Phase 79 · Bring-back offers (the offer ladder)
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- Safe to run again. It adds one table; it deletes nothing.
--
-- One row per member per ladder. The ladder offers the member's own plan at the usual price, paid in parts,
-- a few times (the gym chooses how many and how far apart). Only when that hasn't worked does it offer a
-- discount on the same plan, at most once per member in 12 months. gympulse_ladder.py reads and writes it.
-- =====================================================================

begin;

create table if not exists public.offer_ladder (
    id            uuid primary key default gen_random_uuid(),
    gym_id        uuid not null references public.gyms (id) on delete cascade,
    member_id     uuid not null references public.members (id) on delete cascade,
    reason        text not null default 'lapsed' check (reason in ('lapsed', 'at_risk', 'price')),
    step          text not null default 'parts' check (step in ('parts', 'reminder', 'discount')),
    tries         integer not null default 0,
    last_sent     date,
    end_at_start  date,                       -- the member's plan end when the ladder started
    status        text not null default 'active'
                  check (status in ('active', 'won', 'back', 'ended', 'stopped')),
    won_step      text,                       -- e.g. 'parts 2', 'discount'
    discount_at   timestamptz,                -- when a discount was offered (once in 12 months)
    created_at    timestamptz not null default now(),
    updated_at    timestamptz not null default now()
);
create index if not exists offer_ladder_gym on public.offer_ladder (gym_id, status);
create index if not exists offer_ladder_member on public.offer_ladder (member_id, created_at desc);
alter table public.offer_ladder enable row level security;
do $$
begin
    if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'offer_ladder'
                   and policyname = 'gp_gym_owner') then
        create policy gp_gym_owner on public.offer_ladder for all to authenticated
            using (public.gp_owns_gym(gym_id)) with check (public.gp_owns_gym(gym_id));
    end if;
end $$;

commit;
