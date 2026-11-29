-- =====================================================================
-- GymPulse AI · Phase 71 · Plan builder: your own plans, with days, hours and class packs
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
--
-- gym_plans: the gym's own plans ("Monthly Premium", "Weekend only", "10-class pack"), each with
--   length (renews like Monthly/Quarterly/...), price, when the member may come in (any time, weekdays,
--   weekends, or off-peak hours), class credits (a class pack), and whether it's valid at every branch.
-- members.plan_id: the member's plan from this list; members.class_credits: classes left on a pack.
-- door_verdict: a weekday, weekend or off-peak plan only opens the door on those days and hours.
-- =====================================================================

begin;

create table if not exists public.gym_plans (
    id             uuid primary key default gen_random_uuid(),
    gym_id         uuid not null references public.gyms (id) on delete cascade,
    name           text not null,
    length         text not null default 'Monthly',
    price          numeric(12, 2) not null default 0 check (price >= 0),
    access         text not null default 'any' check (access in ('any', 'weekdays', 'weekends', 'offpeak')),
    offpeak_start  time,
    offpeak_end    time,
    class_credits  integer check (class_credits is null or class_credits > 0),
    all_branches   boolean not null default false,
    active         boolean not null default true,
    created_at     timestamptz not null default now()
);
create index if not exists gym_plans_gym on public.gym_plans (gym_id, active);
alter table public.gym_plans enable row level security;
do $$
begin
    if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'gym_plans'
                   and policyname = 'gp_gym_owner') then
        create policy gp_gym_owner on public.gym_plans for all to authenticated
            using (public.gp_owns_gym(gym_id)) with check (public.gp_owns_gym(gym_id));
    end if;
end $$;

alter table public.members add column if not exists plan_id uuid references public.gym_plans (id) on delete set null;
alter table public.members add column if not exists class_credits integer;

-- The door: plan days and hours
create or replace function public.gp_plan_access(p_member uuid, p_day date)
returns text language plpgsql stable security definer set search_path = public as $$
declare p public.gym_plans%rowtype; dow int; t time;
begin
    select g.* into p from members m join gym_plans g on g.id = m.plan_id where m.id = p_member;
    if p.id is null or p.access = 'any' then return null; end if;
    dow := extract(isodow from p_day);
    if p.access = 'weekdays' and dow > 5 then return p.name || ': weekdays only'; end if;
    if p.access = 'weekends' and dow < 6 then return p.name || ': weekends only'; end if;
    if p.access = 'offpeak' and p.offpeak_start is not null and p.offpeak_end is not null
       and p_day = (now() at time zone 'Africa/Lagos')::date then
        t := (now() at time zone 'Africa/Lagos')::time;
        if t < p.offpeak_start or t > p.offpeak_end then
            return p.name || ': ' || to_char(p.offpeak_start, 'HH12:MIam') || ' to ' || to_char(p.offpeak_end, 'HH12:MIam');
        end if;
    end if;
    return null;
end $$;
revoke all on function public.gp_plan_access(uuid, date) from public;
grant execute on function public.gp_plan_access(uuid, date) to service_role;

create or replace function public.door_verdict(p_member uuid, p_day date default null, out action text, out reason text, out until date)
returns record language plpgsql stable security definer set search_path to 'public' as $function$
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

    -- the member's plan days and hours (weekday, weekend or off-peak plans), sql/phase71
    pa := public.gp_plan_access(m.id, d);
    if pa is not null then action := 'stop'; reason := pa; until := null; return; end if;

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
end $function$;

commit;
