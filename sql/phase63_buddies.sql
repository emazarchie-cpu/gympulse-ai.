-- =====================================================================
-- GymPulse AI · Phase 63 · Gym buddies
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
--
-- Two members who train at the same times, paired with both members' agreement (Grow -> Gym buddies).
-- Each sees the other's first name, visits and a WhatsApp link in their member app, and is told when the
-- other has stopped coming. Either member can stop it in their member app; staff can end it too.
-- =====================================================================

begin;

create table if not exists public.gym_buddies (
    id          uuid primary key default gen_random_uuid(),
    gym_id      uuid not null references public.gyms (id) on delete cascade,
    member_a    uuid not null references public.members (id) on delete cascade,
    member_b    uuid not null references public.members (id) on delete cascade,
    status      text not null default 'active' check (status in ('active', 'ended')),
    created_by  text,
    created_at  timestamptz not null default now(),
    ended_at    timestamptz,
    ended_by    text,
    nudged_at   timestamptz,
    check (member_a <> member_b)
);
create index if not exists gym_buddies_gym on public.gym_buddies (gym_id, status);
create unique index if not exists gym_buddies_one_pair on public.gym_buddies
    (gym_id, least(member_a, member_b), greatest(member_a, member_b)) where status = 'active';

alter table public.gym_buddies enable row level security;
do $$
begin
    if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'gym_buddies'
                   and policyname = 'gp_gym_owner') then
        create policy gp_gym_owner on public.gym_buddies for all to authenticated
            using (public.gp_owns_gym(gym_id)) with check (public.gp_owns_gym(gym_id));
    end if;
end $$;

commit;
