-- =====================================================================
-- GymPulse AI · Phase 60 · The member's phone as a key (a live code that changes every 30 seconds)
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
--
-- The member app shows a QR code that changes every 30 seconds: L + member code + time window + a signature
-- made with the gym's secret door key (gympulse_door.live_code). The door screen and any reader that asks
-- GymPulse (door_check) accept it for about a minute, so a screenshot or a forwarded photo stops working.
-- door_config.live_qr_only: when on, saved or printed member codes are refused at the door (cards and fobs
-- still work), so only the live code opens it. Off by default.
-- Hikvision terminals work without internet with face, finger and card, not QR codes, so they're unchanged.
-- =====================================================================

begin;

alter table public.door_config add column if not exists live_qr_only boolean not null default false;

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
    if length(code) = 23 and left(code, 1) = 'L' and substr(code, 10, 8) ~ '^[0-9]{8}$' then
        v_win := substr(code, 10, 8)::bigint;
        if lower(substr(code, 18, 6)) = left(encode(extensions.hmac(substr(code, 2, 16), p_device_key, 'sha256'), 'hex'), 6)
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

commit;
