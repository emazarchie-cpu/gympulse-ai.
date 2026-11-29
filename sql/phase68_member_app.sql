-- =====================================================================
-- GymPulse AI · Phase 68 · Member app: door code made on the phone, class places and waitlists
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
--   * door_check also accepts 'P' live codes, made on the member's phone every 30 seconds with the member's own
--     key, so the code keeps changing with no signal (the gym's door key never leaves the server);
--   * classes.capacity (optional) and class_bookings.waitlist: a full class takes a waitlist, and the first
--     person waiting moves in when someone cancels.
-- =====================================================================

begin;

alter table public.classes add column if not exists capacity integer check (capacity is null or capacity > 0);
alter table public.class_bookings add column if not exists waitlist boolean not null default false;

create or replace function public.door_check(p_device_key text, p_code text, p_door text default 'Main door')
returns json
language plpgsql security definer set search_path = public as $$
declare
    g       uuid;
    cfg     public.door_config%rowtype;
    m       public.members%rowtype;
    code    text := upper(regexp_replace(coalesce(p_code, ''), '[^A-Za-z0-9]', '', 'g'));
    today   date := (now() at time zone 'Africa/Lagos')::date;
    v       record;
    ok      boolean;
    v_win   bigint;
    by_card boolean := false;
begin
    if coalesce(p_device_key, '') = '' then return json_build_object('ok', false, 'error', 'invalid key'); end if;
    select id into g from gyms where device_key = p_device_key;
    if g is null then return json_build_object('ok', false, 'error', 'invalid key'); end if;
    select * into cfg from door_config where gym_id = g;
    if length(code) < 4 then return json_build_object('ok', true, 'allow', false, 'reason', 'Code not recognised'); end if;

    -- A live code from the member app: L + member code (8) + 30-second window (8) + signature (6).
    -- It changes every 30 seconds, so a screenshot or a shared photo stops working within a minute.
    -- 'P' codes are made on the member's phone (works with no signal) with the member's own key,
    -- HMAC(device_key, 'P' + member code), so the gym's door key never sits on a phone.
    if length(code) = 23 and left(code, 1) in ('L', 'P') and substr(code, 10, 8) ~ '^[0-9]{8}$' then
        v_win := substr(code, 10, 8)::bigint;
        if lower(substr(code, 18, 6)) = left(encode(extensions.hmac(substr(code, 2, 16),
               case when left(code, 1) = 'P'
                    then encode(extensions.hmac('P' || substr(code, 2, 8), p_device_key, 'sha256'), 'hex')
                    else p_device_key end, 'sha256'), 'hex'), 6)
           and abs(v_win - floor(extract(epoch from now()) / 30)::bigint) <= 2 then
            code := substr(code, 2, 8);
        else
            insert into door_events (gym_id, member_id, code, door, allowed, reason, flag)
            values (g, null, left(code, 40), left(coalesce(p_door, 'Main door'), 60), false,
                    'Old or copied code: open the member app for a fresh one', 'stop');
            return json_build_object('ok', true, 'allow', false,
                                     'reason', 'Old or copied code: open the member app for a fresh one');
        end if;
    elsif coalesce(cfg.live_qr_only, false) and code ~ '^[0-9A-F]{8}$' then
        -- a printed or saved member code: only allowed when it's really a card or fob
        by_card := exists (select 1 from members x where x.gym_id = g
                             and upper(regexp_replace(coalesce(x.door_card, ''), '[^A-Za-z0-9]', '', 'g')) = code);
        if not by_card then
            insert into door_events (gym_id, member_id, code, door, allowed, reason, flag)
            values (g, null, left(code, 40), left(coalesce(p_door, 'Main door'), 60), false,
                    'Saved code: use the live code in the member app', 'stop');
            return json_build_object('ok', true, 'allow', false,
                                     'reason', 'Use the live code in your member app');
        end if;
    end if;

    select * into m from members
     where gym_id = g and (upper(left(replace(id::text, '-', ''), 8)) = code
                           or upper(regexp_replace(coalesce(door_card, ''), '[^A-Za-z0-9]', '', 'g')) = code)
     order by archived nulls first limit 1;

    if lower(coalesce(p_door, '')) like '%exit%' then
        insert into door_events (gym_id, member_id, code, door, allowed, reason)
        values (g, m.id, left(code, 40), left(p_door, 60), true, 'Left the gym');
        return json_build_object('ok', true, 'allow', true, 'reason', 'Left the gym', 'name', m.full_name,
                                 'opener', cfg.opener_url);
    end if;
    if m.id is null then
        insert into door_events (gym_id, member_id, code, door, allowed, reason, flag)
        values (g, null, left(code, 40), left(coalesce(p_door, 'Main door'), 60), false, 'Code not recognised', 'stop');
        return json_build_object('ok', true, 'allow', false, 'reason', 'Code not recognised');
    end if;

    select * into v from public.door_verdict(m.id, today);
    ok := v.action in ('allow', 'warn');
    insert into door_events (gym_id, member_id, code, door, allowed, reason, flag)
    values (g, m.id, left(code, 40), left(coalesce(p_door, 'Main door'), 60), ok, v.reason,
            case when v.action = 'allow' then null else v.action end);
    if ok and not exists (select 1 from checkins c where c.member_id = m.id
                            and c.checked_in_at > now() - interval '10 minutes') then
        insert into checkins (gym_id, member_id, source) values (g, m.id, 'device');
    end if;
    return json_build_object('ok', true, 'allow', ok, 'reason', v.reason, 'name', m.full_name,
                             'until', v.until, 'opener', case when ok then cfg.opener_url end);
end $$;

-- "How was your workout?" in the member app: one 1-5 rating a day; 1 or 2 shows on the owner's Dashboard
create table if not exists public.workout_ratings (
    id          uuid primary key default gen_random_uuid(),
    gym_id      uuid not null references public.gyms (id) on delete cascade,
    member_id   uuid not null references public.members (id) on delete cascade,
    day         date not null,
    score       smallint not null check (score between 1 and 5),
    comment     text,
    created_at  timestamptz not null default now(),
    unique (member_id, day)
);
create index if not exists workout_ratings_gym on public.workout_ratings (gym_id, day desc);
alter table public.workout_ratings enable row level security;
do $$
begin
    if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'workout_ratings'
                   and policyname = 'gp_gym_owner') then
        create policy gp_gym_owner on public.workout_ratings for all to authenticated
            using (public.gp_owns_gym(gym_id)) with check (public.gp_owns_gym(gym_id));
    end if;
end $$;

commit;
