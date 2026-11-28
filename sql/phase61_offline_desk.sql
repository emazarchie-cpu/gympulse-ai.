-- =====================================================================
-- GymPulse AI · Phase 61 · The front desk keeps working when the internet is down
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
--
-- The door box's staff page (http://<gym computer>:8099/open on the gym Wi-Fi) works with no internet: staff
-- let members in, check them in without opening the door, and note cash taken. The box keeps everything and
-- sends it when the internet is back:
--   check-ins     door_record with door "Front desk": logged as "Checked in by <staff> at the front desk"
--   cash taken    door_cash() -> offline_cash, waiting in Check-in for a signed-in staff member to confirm as a
--                 renewal or a balance payment (money is never added to a record without a person checking it)
-- =====================================================================

begin;

create table if not exists public.offline_cash (
    id            uuid primary key default gen_random_uuid(),
    gym_id        uuid not null references public.gyms (id) on delete cascade,
    member_id     uuid references public.members (id) on delete set null,
    code          text,
    amount        numeric(12, 2) not null check (amount > 0 and amount <= 10000000),
    taken_by      text,
    taken_at      timestamptz not null default now(),
    status        text not null default 'pending' check (status in ('pending', 'confirmed', 'dismissed')),
    confirmed_as  text,
    confirmed_by  text,
    confirmed_at  timestamptz
);
create index if not exists offline_cash_gym on public.offline_cash (gym_id, status, taken_at desc);
create unique index if not exists offline_cash_once on public.offline_cash (gym_id, code, taken_at);

alter table public.offline_cash enable row level security;
do $$
begin
    if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'offline_cash'
                   and policyname = 'gp_gym_owner') then
        create policy gp_gym_owner on public.offline_cash for all to authenticated
            using (public.gp_owns_gym(gym_id)) with check (public.gp_owns_gym(gym_id));
    end if;
end $$;

create or replace function public.door_cash(p_device_key text, p_code text, p_amount numeric, p_by text,
                                            p_at timestamptz default null)
returns json
language plpgsql security definer set search_path = public as $$
declare
    g      uuid;
    m      uuid;
    v_code text := upper(regexp_replace(coalesce(p_code, ''), '[^A-Za-z0-9]', '', 'g'));
    v_at   timestamptz := least(coalesce(p_at, now()), now());
begin
    if coalesce(p_device_key, '') = '' then return json_build_object('ok', false, 'error', 'invalid key'); end if;
    select id into g from gyms where device_key = p_device_key;
    if g is null then return json_build_object('ok', false, 'error', 'invalid key'); end if;
    if coalesce(p_amount, 0) <= 0 or p_amount > 10000000 or v_at < now() - interval '30 days' then
        return json_build_object('ok', true, 'logged', false);
    end if;
    select id into m from members where gym_id = g and upper(left(replace(id::text, '-', ''), 8)) = v_code limit 1;
    insert into offline_cash (gym_id, member_id, code, amount, taken_by, taken_at)
    values (g, m, left(v_code, 40), round(p_amount, 2), left(coalesce(p_by, ''), 40), v_at)
    on conflict (gym_id, code, taken_at) do nothing;
    return json_build_object('ok', true, 'logged', true);
end $$;

revoke all on function public.door_cash(text, text, numeric, text, timestamptz) from public;
grant execute on function public.door_cash(text, text, numeric, text, timestamptz) to service_role;

-- door_record: check-ins from the front desk say so
create or replace function public.door_record(p_device_key text, p_code text, p_door text, p_allowed boolean,
                                              p_at timestamptz default null, p_by text default null)
returns json
language plpgsql security definer set search_path = public as $$
declare
    g        uuid;
    m        public.members%rowtype;
    v_code   text := upper(regexp_replace(coalesce(p_code, ''), '[^A-Za-z0-9]', '', 'g'));
    v_door   text := left(coalesce(nullif(p_door, ''), 'Main door'), 60);
    v_at     timestamptz := least(coalesce(p_at, now()), now());
    v_exit   boolean;
    v_day    date;
    v        record;
    why      text;
    v_flag   text;
begin
    if coalesce(p_device_key, '') = '' then return json_build_object('ok', false, 'error', 'invalid key'); end if;
    select id into g from gyms where device_key = p_device_key;
    if g is null then return json_build_object('ok', false, 'error', 'invalid key'); end if;
    if length(v_code) < 4 then return json_build_object('ok', true, 'logged', false); end if;
    if v_at < now() - interval '14 days' then return json_build_object('ok', true, 'logged', false, 'why', 'too old'); end if;
    v_day := (v_at at time zone 'Africa/Lagos')::date;
    v_exit := lower(v_door) like '%exit%';

    select * into m from members mm
     where mm.gym_id = g and (upper(left(replace(mm.id::text, '-', ''), 8)) = v_code
                              or upper(regexp_replace(coalesce(mm.door_card, ''), '[^A-Za-z0-9]', '', 'g')) = v_code)
     order by mm.archived nulls first limit 1;

    if exists (select 1 from door_events e where e.gym_id = g and e.code = left(v_code, 40)
                 and e.at between v_at - interval '2 seconds' and v_at + interval '2 seconds') then
        return json_build_object('ok', true, 'logged', false, 'why', 'already logged');
    end if;

    if v_exit then
        why := 'Left the gym';
    elsif m.id is null then
        why := 'Code not recognised'; v_flag := 'stop';
    elsif p_allowed and coalesce(trim(p_by), '') <> '' and lower(v_door) like 'front desk%' then
        why := 'Checked in by ' || left(trim(p_by), 40) || ' at the front desk';
    elsif p_allowed and coalesce(trim(p_by), '') <> '' then
        why := 'Let in by ' || left(trim(p_by), 40);
    else
        select * into v from public.door_verdict(m.id, v_day);
        if p_allowed then
            why := v.reason;
            v_flag := case when v.action = 'allow' then null else 'warn' end;
            if v.action = 'stop' then why := 'Let in before the door list updated: ' || v.reason; end if;
        else
            why := case when v.action = 'stop' then v.reason else 'Refused by the terminal' end;
            v_flag := 'stop';
        end if;
    end if;

    insert into door_events (gym_id, member_id, code, door, allowed, reason, at, flag)
    values (g, m.id, left(v_code, 40), v_door, coalesce(p_allowed, false) or v_exit, why, v_at, v_flag);

    if p_allowed and m.id is not null and not v_exit
       and not exists (select 1 from checkins c where c.member_id = m.id
                         and c.checked_in_at between v_at - interval '10 minutes' and v_at + interval '10 minutes') then
        insert into checkins (gym_id, member_id, source, checked_in_at)
        values (g, m.id, case when coalesce(trim(p_by), '') <> '' then 'front_desk' else 'device' end, v_at);
    end if;
    return json_build_object('ok', true, 'logged', true, 'reason', why);
end $$;

commit;
