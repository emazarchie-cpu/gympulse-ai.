-- =====================================================================
-- GymPulse AI · Phase 69 · Weekly timetable
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
--
-- A weekly class ("HIIT, Mon and Wed, 8:00-9:00am, 12 places, note: Ladies only") is set up once
-- (class_series). GymPulse fills in the real classes for the next 3 weeks by itself (classes.series_id), so
-- members can book them, and the public timetable (?timetable=<gym code>) and the poster stay up to date.
--   classes.minutes  how long the class lasts (shown as 8:00-9:00am)
--   classes.note     e.g. "Ladies only", "Paid class"
-- =====================================================================

begin;

create table if not exists public.class_series (
    id          uuid primary key default gen_random_uuid(),
    gym_id      uuid not null references public.gyms (id) on delete cascade,
    name        text not null,
    days        smallint[] not null,            -- 0 = Monday ... 6 = Sunday
    start_time  time not null,
    minutes     integer not null default 60 check (minutes between 10 and 720),
    capacity    integer check (capacity is null or capacity > 0),
    note        text,
    active      boolean not null default true,
    created_at  timestamptz not null default now()
);
create index if not exists class_series_gym on public.class_series (gym_id, active);
alter table public.class_series enable row level security;
do $$
begin
    if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'class_series'
                   and policyname = 'gp_gym_owner') then
        create policy gp_gym_owner on public.class_series for all to authenticated
            using (public.gp_owns_gym(gym_id)) with check (public.gp_owns_gym(gym_id));
    end if;
end $$;

alter table public.classes add column if not exists series_id uuid references public.class_series (id) on delete set null;
alter table public.classes add column if not exists minutes integer;
alter table public.classes add column if not exists note text;
create unique index if not exists classes_series_once on public.classes (series_id, starts_at) where series_id is not null;

commit;
