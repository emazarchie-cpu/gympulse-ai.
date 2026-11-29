-- GymPulse AI · phase 76: the Scan Station keeps working offline through the door bridge.
-- The bridge saves the member list (door_roster). Plan rules (weekdays, weekends, off-peak hours) depend on
-- the day and time, so the list now carries them separately: the bridge checks them at the moment of the scan.
--   scan_until: paid-until date with every rule except the plan's days and hours (null = stopped)
--   access, off_from, off_to: the plan's days and hours, checked by the bridge at the door

-- door_verdict with a switch for the plan's days and hours (the 2-argument version is unchanged)
create or replace function public.door_verdict(p_member uuid, p_day date, p_plan boolean,
                                               out action text, out reason text, out until date)
returns record
language plpgsql stable security definer set search_path = public as $$
declare
    m      public.members%rowtype;
    cfg    public.door_config%rowtype;
    d      date := coalesce(p_day, (now() at time zone 'Africa/Lagos')::date);
    owed   numeric;
    trial  boolean;
    r_act  text;
    r_why  text;
    pa     text;
begin
    select * into m from members where id = p_member;
    if m.id is null then action := 'stop'; reason := 'Code not recognised'; return; end if;
    select * into cfg from door_config where gym_id = m.gym_id;
    if cfg.gym_id is not null and not cfg.enabled then
        action := 'allow'; reason := 'Checked in'; until := date '2037-12-31'; return;
    end if;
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
    if p_plan then
        pa := public.gp_plan_access(m.id, d);
        if pa is not null then action := 'stop'; reason := pa; until := null; return; end if;
    end if;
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

create or replace function public.door_verdict(p_member uuid, p_day date default null,
                                               out action text, out reason text, out until date)
returns record
language sql stable security definer set search_path = public as $$
    select v.action, v.reason, v.until from public.door_verdict(p_member, p_day, true) v
$$;

create or replace function public.door_roster(p_device_key text)
returns json
language plpgsql stable security definer set search_path = public as $$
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
               v.action as rule, v.reason as reason,
               case when s.action = 'stop' then null else s.until end as scan_until,
               s.reason as scan_reason,
               coalesce(p.access, 'any') as access,
               to_char(p.offpeak_start, 'HH24:MI') as off_from, to_char(p.offpeak_end, 'HH24:MI') as off_to,
               p.name as plan
          from members m
          cross join lateral public.door_verdict(m.id, today) v
          cross join lateral public.door_verdict(m.id, today, false) s
          left join gym_plans p on p.id = m.plan_id
         where m.gym_id = g and coalesce(m.archived, false) = false
    ) r;
    return json_build_object('ok', true, 'today', today, 'members', rows);
end $$;

revoke all on function public.door_verdict(uuid, date, boolean) from public, anon, authenticated;
grant execute on function public.door_verdict(uuid, date, boolean) to service_role;
