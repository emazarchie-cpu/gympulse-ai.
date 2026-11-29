-- =====================================================================
-- GymPulse AI · Phase 75 · Scan Station opens the door, live codes only
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
--  * At the Scan Station (door 'Scan Station') only the member app's live 30-second code is accepted: saved passes
--    and screenshots are refused, so only members with an active membership can get in.
--  * When the gym's door bridge is running (seen in the last 2 minutes), an allowed Scan Station check queues a
--    door command; the bridge opens the Hikvision door within about 2 seconds (door_commands, taken within 20s).
--    Without a bridge, the door opener link (smart relay) is used as before.
-- =====================================================================

begin;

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
    home    text;
    hk      text;
    station boolean := lower(coalesce(p_door, '')) = 'scan station';
    via_bridge boolean := false;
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
        -- signed with the member's home branch key (another branch's member on an all-branches plan)
        select hg.device_key into hk from members x join gyms hg on hg.id = x.gym_id
         where hg.owner_id = (select owner_id from gyms where id = g)
           and upper(left(replace(x.id::text, '-', ''), 8)) = substr(code, 2, 8)
         order by (x.gym_id = g) desc limit 1;
        hk := coalesce(hk, p_device_key);
        if lower(substr(code, 18, 6)) = left(encode(extensions.hmac(substr(code, 2, 16),
               case when left(code, 1) = 'P'
                    then encode(extensions.hmac('P' || substr(code, 2, 8), hk, 'sha256'), 'hex')
                    else hk end, 'sha256'), 'hex'), 6)
           and abs(v_win - floor(extract(epoch from now()) / 30)::bigint) <= 2 then
            code := substr(code, 2, 8);
        else
            insert into door_events (gym_id, member_id, code, door, allowed, reason, flag)
            values (g, null, left(code, 40), left(coalesce(p_door, 'Main door'), 60), false,
                    'Old or copied code: open the member app for a fresh one', 'stop');
            return json_build_object('ok', true, 'allow', false,
                                     'reason', 'Old or copied code: open the member app for a fresh one');
        end if;
    elsif station then
        -- the Scan Station only takes the live 30-second code: a saved pass or a screenshot can't open the door
        insert into door_events (gym_id, member_id, code, door, allowed, reason, flag)
        values (g, null, left(code, 40), 'Scan Station', false, 'Saved code: use the live code in the member app', 'stop');
        return json_build_object('ok', true, 'allow', false, 'reason', 'Use the live code in your member app');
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
    if m.id is null then                         -- a member of another branch on an all-branches plan
        select * into m from members where id = public.gp_branch_member(g, code);
        if m.id is not null then
            select coalesce(business_name, 'another branch') into home from gyms where id = m.gym_id;
        end if;
    end if;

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
    values (g, m.id, left(code, 40), left(coalesce(p_door, 'Main door'), 60), ok,
            case when home is not null then 'Member of ' || home || ': ' || v.reason else v.reason end,
            case when v.action = 'allow' then null else v.action end);
    if ok and not exists (select 1 from checkins c where c.member_id = m.id
                            and c.checked_in_at > now() - interval '10 minutes') then
        insert into checkins (gym_id, member_id, source, at_gym) values (m.gym_id, m.id, 'device', g);
    end if;
    -- a Scan Station check at a gym with the door bridge running: the bridge opens the Hikvision door
    if ok and station and cfg.bridge_seen_at > now() - interval '2 minutes' then
        insert into door_commands (gym_id, member_id, door, requested_by) values (g, m.id, 'Scan Station', 'Scan Station');
        via_bridge := true;
    end if;
    return json_build_object('ok', true, 'allow', ok, 'reason', v.reason, 'name', m.full_name,
                             'until', v.until, 'opener', case when ok and not via_bridge then cfg.opener_url end,
                             'bridge', via_bridge);
end $$;

commit;
