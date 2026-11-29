-- =====================================================================
-- GymPulse AI · Phase 65 · Gym buddy groups (2 to 10 members)
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
--
-- Buddies were pairs (gym_buddies, phase 63). Now a group can have 2 to 10 members who train at the same times.
-- Each member is in at most one active group. Existing active pairs become groups of two.
-- =====================================================================

begin;

create table if not exists public.buddy_groups (
    id          uuid primary key default gen_random_uuid(),
    gym_id      uuid not null references public.gyms (id) on delete cascade,
    name        text,
    status      text not null default 'active' check (status in ('active', 'ended')),
    created_by  text,
    created_at  timestamptz not null default now(),
    nudged_at   timestamptz
);
create table if not exists public.buddy_group_members (
    group_id    uuid not null references public.buddy_groups (id) on delete cascade,
    gym_id      uuid not null references public.gyms (id) on delete cascade,
    member_id   uuid not null references public.members (id) on delete cascade,
    added_at    timestamptz not null default now(),
    left_at     timestamptz,
    primary key (group_id, member_id)
);
create index if not exists buddy_groups_gym on public.buddy_groups (gym_id, status);
create unique index if not exists buddy_one_group on public.buddy_group_members (member_id) where left_at is null;

alter table public.buddy_groups enable row level security;
alter table public.buddy_group_members enable row level security;
do $$
begin
    if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'buddy_groups'
                   and policyname = 'gp_gym_owner') then
        create policy gp_gym_owner on public.buddy_groups for all to authenticated
            using (public.gp_owns_gym(gym_id)) with check (public.gp_owns_gym(gym_id));
    end if;
    if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'buddy_group_members'
                   and policyname = 'gp_gym_owner') then
        create policy gp_gym_owner on public.buddy_group_members for all to authenticated
            using (public.gp_owns_gym(gym_id)) with check (public.gp_owns_gym(gym_id));
    end if;
end $$;

-- at most 10 people in a group
create or replace function public.gp_buddy_cap()
returns trigger language plpgsql as $$
begin
    if new.left_at is null and (select count(*) from buddy_group_members
                                 where group_id = new.group_id and left_at is null and member_id <> new.member_id) >= 10 then
        raise exception 'A buddy group can have up to 10 members.' using errcode = 'P0001';
    end if;
    return new;
end $$;
drop trigger if exists gp_buddy_cap on public.buddy_group_members;
create trigger gp_buddy_cap before insert or update on public.buddy_group_members
    for each row execute function public.gp_buddy_cap();

-- existing pairs become groups of two (once)
do $$
declare p record; g uuid;
begin
    if to_regclass('public.gym_buddies') is null then return; end if;
    for p in select * from gym_buddies b where b.status = 'active'
               and not exists (select 1 from buddy_group_members x where x.member_id in (b.member_a, b.member_b)
                                 and x.left_at is null) loop
        insert into buddy_groups (gym_id, created_by, created_at, nudged_at)
        values (p.gym_id, p.created_by, p.created_at, p.nudged_at) returning id into g;
        insert into buddy_group_members (group_id, gym_id, member_id, added_at)
        values (g, p.gym_id, p.member_a, p.created_at), (g, p.gym_id, p.member_b, p.created_at);
        update gym_buddies set status = 'ended', ended_at = now(), ended_by = 'moved to groups' where id = p.id;
    end loop;
end $$;

commit;
