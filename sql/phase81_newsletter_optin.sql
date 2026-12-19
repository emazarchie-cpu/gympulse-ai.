-- Phase 81: the gym newsletter goes only to members who joined it.
-- Members join from their member app or from the link at the bottom of the gym's emails,
-- and leave the same way. Joining also turns their emails back on if they had unsubscribed.
alter table public.members add column if not exists newsletter_at timestamptz;
alter table public.members add column if not exists newsletter_source text;

create or replace function public.newsletter_status(p_token uuid)
returns table (business_name text, joined boolean)
language sql stable security definer set search_path = public as $$
    select g.business_name, (m.newsletter_at is not null and not m.email_opt_out)
    from public.members m join public.gyms g on g.id = m.gym_id
    where m.unsub_token = p_token;
$$;

create or replace function public.newsletter_join(p_token uuid)
returns table (business_name text)
language sql security definer set search_path = public as $$
    with m as (
        update public.members
        set newsletter_at = coalesce(newsletter_at, now()), newsletter_source = 'Email link',
            email_opt_out = false
        where unsub_token = p_token
        returning gym_id
    )
    select g.business_name from m join public.gyms g on g.id = m.gym_id;
$$;

create or replace function public.newsletter_leave(p_token uuid)
returns table (business_name text)
language sql security definer set search_path = public as $$
    with m as (
        update public.members set newsletter_at = null, newsletter_source = null
        where unsub_token = p_token
        returning gym_id
    )
    select g.business_name from m join public.gyms g on g.id = m.gym_id;
$$;

revoke all on function public.newsletter_status(uuid) from public;
revoke all on function public.newsletter_join(uuid) from public;
revoke all on function public.newsletter_leave(uuid) from public;
grant execute on function public.newsletter_status(uuid) to anon, authenticated;
grant execute on function public.newsletter_join(uuid) to anon, authenticated;
grant execute on function public.newsletter_leave(uuid) to anon, authenticated;
