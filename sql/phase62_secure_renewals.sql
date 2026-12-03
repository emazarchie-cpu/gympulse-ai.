-- GymPulse AI · secure membership renewals
-- Run once in Supabase SQL Editor. All operational/payment-reference tables
-- are service-role only; authenticated gym users cannot read reusable tokens.
begin;

create table if not exists public.renewal_preferences (
    member_id uuid primary key references public.members(id) on delete cascade,
    gym_id uuid not null references public.gyms(id) on delete cascade,
    automatic_enabled boolean not null default false,
    consent_at timestamptz,
    consent_source text,
    subscription_reference text,
    authorization_last4 text,
    authorization_brand text,
    next_renewal_date date,
    updated_at timestamptz not null default now()
);
create index if not exists renewal_preferences_gym_due_idx
    on public.renewal_preferences(gym_id, next_renewal_date);
alter table public.renewal_preferences enable row level security;
revoke all on public.renewal_preferences from anon, authenticated;

create table if not exists public.renewal_attempts (
    id uuid primary key default gen_random_uuid(),
    gym_id uuid not null references public.gyms(id) on delete cascade,
    member_id uuid not null references public.members(id) on delete cascade,
    renewal_date date not null,
    attempt_number integer not null default 1 check (attempt_number between 1 and 5),
    amount numeric(12,2) not null check (amount >= 0),
    currency text not null default 'NGN',
    paystack_reference text not null unique,
    status text not null default 'processing'
        check (status in ('processing','succeeded','failed','needs_review','cancelled')),
    gateway_message text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique(member_id, renewal_date, attempt_number)
);
create index if not exists renewal_attempts_gym_created_idx
    on public.renewal_attempts(gym_id, created_at desc);
create index if not exists renewal_attempts_member_due_idx
    on public.renewal_attempts(member_id, renewal_date desc);

-- Prevent a service-side bug from ever attaching a member's payment state
-- to a different gym.
create or replace function public.gp_check_renewal_gym()
returns trigger language plpgsql security definer set search_path = public as $gp$
declare actual_gym uuid;
begin
    select gym_id into actual_gym from public.members where id = new.member_id;
    if actual_gym is null or actual_gym <> new.gym_id then
        raise exception 'Renewal member/gym ownership mismatch';
    end if;
    return new;
end $gp$;
revoke all on function public.gp_check_renewal_gym() from public, anon, authenticated;
drop trigger if exists gp_renewal_preferences_gym on public.renewal_preferences;
create trigger gp_renewal_preferences_gym before insert or update on public.renewal_preferences
    for each row execute function public.gp_check_renewal_gym();
drop trigger if exists gp_renewal_attempts_gym on public.renewal_attempts;
create trigger gp_renewal_attempts_gym before insert or update on public.renewal_attempts
    for each row execute function public.gp_check_renewal_gym();

alter table public.renewal_attempts enable row level security;
revoke all on public.renewal_attempts from anon, authenticated;

create table if not exists public.paystack_webhook_events (
    id uuid primary key default gen_random_uuid(),
    event_key text not null unique,
    event text not null,
    reference text,
    payload jsonb not null default '{}'::jsonb,
    status text not null default 'processing'
        check (status in ('processing','processed','failed')),
    error text,
    received_at timestamptz not null default now(),
    processed_at timestamptz
);
create index if not exists paystack_webhook_events_reference_idx
    on public.paystack_webhook_events(reference) where reference is not null;
alter table public.paystack_webhook_events enable row level security;
revoke all on public.paystack_webhook_events from anon, authenticated;

-- The legacy member_cards authorisation values remain in platform_settings.
-- That table has RLS enabled and deliberately has no authenticated policy for
-- member_cards/gym_paystack; only the server service-role client can read them.
commit;

select table_name, rowsecurity
from pg_tables
where schemaname='public'
  and tablename in ('renewal_preferences','renewal_attempts','paystack_webhook_events');
