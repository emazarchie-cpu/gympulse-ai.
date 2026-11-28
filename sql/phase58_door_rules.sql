-- =====================================================================
-- GymPulse AI · Phase 58 · Door rules: warn or stop at the door
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- Safe to run again. It adds columns and replaces four door functions; it deletes nothing.
--
-- One function, door_verdict(), decides for every door path, so they always agree:
--   door_check   the live check (terminals that ask GymPulse each time)
--   door_roster  the list the Hikvision bridge writes onto the terminal every 3 minutes, so the terminal itself
--                refuses a stopped member even with no internet
--   door_record  the door log, with the reason for every warn or stop
--
-- Always on (as before): plan ended (after the gym's grace days), frozen, suspended, no longer a member.
-- The gym's door rules (Owner -> Door, off until switched on):
--   owes money   warn from ₦A, stop from ₦B (the owner sets both; no stop amount = never stop)
--   no waiver    off, warn or stop
--   cancelled    off, warn or stop (cancellation notice whose last day has passed)
--   trial week   for 7 days after the rules are switched on, a rule that would stop only warns
-- Staff are never stopped: staff open the door from the staff page or tap Let in.
-- =====================================================================

begin;

alter table public.door_config add column if not exists rules_on boolean not null default false;
alter table public.door_config add column if not exists trial_until date;
alter table public.door_config add column if not exists owes_warn_from numeric(12, 2) not null default 1;
alter table public.door_config add column if not exists owes_stop_from numeric(12, 2);
alter table public.door_config add column if not exists waiver_rule text not null default 'warn';
alter table public.door_config add column if not exists cancelled_rule text not null default 'stop';
do $$
begin
    if not exists (select 1 from pg_constraint where conname = 'door_config_rules_check') then
        alter table public.door_config add constraint door_config_rules_check
            check (waiver_rule in ('off', 'warn', 'stop') and cancelled_rule in ('off', 'warn', 'stop')
                   and owes_warn_from >= 0 and (owes_stop_from is null or owes_stop_from >= 0));
    end if;
end $$;

-- warn = let in, front desk told; stop = refused
alter table public.door_events add column if not exists flag text;
create index if not exists door_events_flag on public.door_events (gym_id, at desc) where flag is not null;

-- ---------------------------------------------------------------- the one decision
create or replace function public.door_verdict(p_member uuid, p_day date default null,
                                               out action text, out reason text, out until date)
language plpgsql stable security definer set search_path = public as $$
declare
    m      public.members%rowtype;
    cfg    public.door_config%rowtype;
    d      date := coalesce(p_day, (now() at time zone 'Africa/Lagos')::date);
    owed   numeric;
    trial  boolean;
    r_act  text;
    r_why  text;
begin
    select * into m from members where id = p_member;
    if m.id is null then action := 'stop'; reason := 'Code not recognised'; return; end if;
    select * into cfg from door_config where gym_id = m.gym_id;

    -- Door access off: the terminal only records visits
    if cfg.gym_id is not null and not cfg.enabled then
        action := 'allow'; reason := 'Checked in'; until := date '2037-12-31'; return;
    end if;

    -- Always on
    if coalesce(m.archived, false) then action := 'stop'; reason := 'Not a current member'; return; end if;
    if coalesce(m.suspended, false) then action := 'stop'; reason := 'Membership suspended'; return; end if;
    if exists (select 1 from member_freezes f where f.member_id = m.id
                 and coalesce(f.status, 'active') not in ('cancelled', 'ended')
                 and d between f.starts_on and coalesce(f.ends_on, f.starts_on)) then
        action := 'stop'; reason := 'Membership on hold (frozen)'; return;
    end if;
    if coalesce(m.hmo_provider, '') <> '' and m.hmo_valid_until >= d then
        action := 'allow'; reason := 'HMO cover active'; until := m.hmo_valid_until;
    elsif m.membership_end is null then
        action := 'stop'; reason := 'No membership plan recorded'; return;
    elsif m.membership_end + coalesce(cfg.grace_days, 0) < d then
        action := 'stop'; reason := 'Plan ended ' || to_char(m.membership_end, 'DD Mon YYYY'); return;
    else
        action := 'allow'; until := m.membership_end + coalesce(cfg.grace_days, 0);
        reason := case when m.membership_end >= d then 'Membership active'
                       else 'Plan ended ' || to_char(m.membership_end, 'DD Mon') || ', within grace days' end;
        if m.membership_end < d then action := 'warn'; end if;
    end if;

    -- The gym's own rules
    if cfg.gym_id is null or not cfg.rules_on then return; end if;
    trial := cfg.trial_until is not null and d <= cfg.trial_until;

    r_act := null;
    if coalesce(m.cancel_status, '') in ('pending', 'left') and m.cancel_effective is not null
       and m.cancel_effective < d and cfg.cancelled_rule <> 'off' then
        r_act := cfg.cancelled_rule; r_why := 'Cancelled from ' || to_char(m.cancel_effective, 'DD Mon YYYY');
    end if;
    owed := coalesce(m.balance_owed, 0);
    if r_act is distinct from 'stop' and owed > 0 then
        if cfg.owes_stop_from is not null and owed >= cfg.owes_stop_from then
            r_act := 'stop'; r_why := 'Owes ₦' || to_char(owed, 'FM999,999,999');
        elsif owed >= cfg.owes_warn_from and r_act is null then
            r_act := 'warn'; r_why := 'Owes ₦' || to_char(owed, 'FM999,999,999');
        end if;
    end if;
    if r_act is null and cfg.waiver_rule <> 'off'
       and not exists (select 1 from member_waivers w where w.member_id = m.id) then
        r_act := cfg.waiver_rule; r_why := 'Agreement not signed';
    end if;

    if r_act = 'stop' and trial then
        action := 'warn'; reason := 'Trial week, would stop: ' || r_why;
    elsif r_act = 'stop' then
        action := 'stop'; reason := r_why; until := null;
    elsif r_act = 'warn' then
        action := 'warn'; reason := r_why || case when reason like 'Plan ended%' then '; ' || reason else '' end;
    end if;
end $$;

revoke all on function public.door_verdict(uuid, date) from public;
grant execute on function public.door_verdict(uuid, date) to service_role;

-- ---------------------------------------------------------------- what the terminal holds (works offline)
create or replace function public.door_roster(p_device_key text)
returns json
language plpgsql security definer set search_path = public stable as $$
declare
    g      uuid;
    today  date := (now() at time zone 'Africa/Lagos')::date;
    rows   json;
begin
    if coalesce(p_device_key, '') = '' then return json_build_object('ok', false, 'error', 'invalid key'); end if;
    select id into g from gyms where device_key = p_device_key;
    if g is null then return json_build_object('ok', false, 'error', 'invalid key'); end if;

    select coalesce(json_agg(r order by r.code), '[]'::json) into rows from (
        select upper(left(replace(m.id::text, '-', ''), 8)) as code,
               nullif(upper(regexp_replace(coalesce(m.door_card, ''), '[^A-Za-z0-9]', '', 'g')), '') as card,
               left(coalesce(m.full_name, ''), 32) as name,
               case when v.action = 'stop' then null else v.until end as until,
               v.action as rule, v.reason as reason
          from members m
          cross join lateral public.door_verdict(m.id, today) v
         where m.gym_id = g and coalesce(m.archived, false) = false
    ) r;
    return json_build_object('ok', true, 'today', today, 'members', rows);
end $$;

revoke all on function public.door_roster(text) from public;
grant execute on function public.door_roster(text) to service_role;

-- ---------------------------------------------------------------- the live check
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
begin
    if coalesce(p_device_key, '') = '' then return json_build_object('ok', false, 'error', 'invalid key'); end if;
    select id into g from gyms where device_key = p_device_key;
    if g is null then return json_build_object('ok', false, 'error', 'invalid key'); end if;
    select * into cfg from door_config where gym_id = g;
    if length(code) < 4 then return json_build_object('ok', true, 'allow', false, 'reason', 'Code not recognised'); end if;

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

-- ---------------------------------------------------------------- the door log (entries the terminal decided)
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
