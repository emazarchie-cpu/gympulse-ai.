-- =====================================================================
-- GymPulse AI · Phase 72 · Visits at any branch
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
-- A member on a plan marked "Valid at all my branches" (gym_plans.all_branches) can check in at any branch the
-- same owner runs: at the door (door_check) or the front desk (branch_checkin). The visit counts at their home
-- gym, and checkins.at_gym records the branch they visited.
-- =====================================================================

begin;

alter table public.checkins add column if not exists at_gym uuid references public.gyms (id) on delete set null;

create or replace function public.gp_branch_member(p_gym uuid, p_code text)
returns uuid language sql stable security definer set search_path = public as $$
    select m.id from members m
      join gyms hg on hg.id = m.gym_id
      join gym_plans p on p.id = m.plan_id
     where hg.owner_id = (select owner_id from gyms where id = p_gym)
       and m.gym_id <> p_gym and p.all_branches and not coalesce(m.archived, false)
       and upper(left(replace(m.id::text, '-', ''), 8)) = upper(regexp_replace(coalesce(p_code, ''), '[^A-Za-z0-9]', '', 'g'))
     limit 1
$$;
revoke all on function public.gp_branch_member(uuid, text) from public;
grant execute on function public.gp_branch_member(uuid, text) to service_role;

-- the front desk of one branch checks in a member of another branch (all-branches plan)
create or replace function public.branch_checkin(p_gym uuid, p_code text)
returns json language plpgsql security definer set search_path = public as $$
declare mid uuid; m public.members%rowtype; v record; home text;
begin
    if not public.gp_owns_gym(p_gym) then return json_build_object('ok', false, 'error', 'not allowed'); end if;
    mid := public.gp_branch_member(p_gym, p_code);
    if mid is null then return json_build_object('ok', false, 'error', 'not found'); end if;
    select * into m from members where id = mid;
    select coalesce(business_name, 'another branch') into home from gyms where id = m.gym_id;
    select * into v from public.door_verdict(m.id, (now() at time zone 'Africa/Lagos')::date);
    if v.action in ('allow', 'warn') and not exists (select 1 from checkins c where c.member_id = m.id
                                                      and c.checked_in_at > now() - interval '10 minutes') then
        insert into checkins (gym_id, member_id, source, at_gym) values (m.gym_id, m.id, 'front_desk', p_gym);
    end if;
    return json_build_object('ok', true, 'name', m.full_name, 'home', home, 'action', v.action, 'reason', v.reason);
end $$;
revoke all on function public.branch_checkin(uuid, text) from public;
grant execute on function public.branch_checkin(uuid, text) to authenticated, service_role;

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
    return json_build_object('ok', true, 'allow', ok, 'reason', v.reason, 'name', m.full_name,
                             'until', v.until, 'opener', case when ok then cfg.opener_url end);
end $$;

commit;
