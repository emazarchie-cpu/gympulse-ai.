-- =====================================================================
-- GYMPULSE AI · Zoho Calendar event tracking for demo bookings
-- Run once in Supabase SQL Editor before enabling the Zoho booking flow.
-- Safe to run again.
-- =====================================================================

begin;

alter table public.demo_bookings
    add column if not exists zoho_event_uid text,
    add column if not exists zoho_event_etag text,
    add column if not exists zoho_meeting_url text,
    add column if not exists zoho_calendar_url text;

-- The booking id and private cancellation token together authorize storing
-- the Zoho identifiers for that booking. Drop the earlier draft signature so
-- re-running this migration cannot leave an obsolete overload behind.
drop function if exists public.save_demo_zoho_event(uuid, uuid, text, text, text);
create or replace function public.save_demo_zoho_event(
    p_booking_id uuid,
    p_cancel_token uuid,
    p_event_uid text,
    p_event_etag text,
    p_meeting_url text,
    p_calendar_url text default null
)
returns boolean
language plpgsql security definer set search_path = public as $$
declare changed int;
begin
    update public.demo_bookings
       set zoho_event_uid = left(p_event_uid, 500),
           zoho_event_etag = left(p_event_etag, 100),
           zoho_meeting_url = left(p_meeting_url, 1000),
           zoho_calendar_url = left(coalesce(p_calendar_url, ''), 1000)
     where id = p_booking_id
       and cancel_token = p_cancel_token
       and status = 'booked'
       and starts_at > now();
    get diagnostics changed = row_count;
    return changed = 1;
end $$;

-- Return the event UID so cancellation also removes the corresponding
-- Zoho Calendar event, rather than leaving an orphaned calendar invitation.
drop function if exists public.cancel_demo(uuid);
create function public.cancel_demo(p_token uuid)
returns table (
    starts_at timestamptz,
    full_name text,
    gym_name text,
    email text,
    zoho_event_uid text,
    zoho_event_etag text
)
language sql security definer set search_path = public as $$
    update public.demo_bookings b set status = 'cancelled'
    where b.cancel_token = p_token and b.status = 'booked' and b.starts_at > now()
    returning b.starts_at, b.full_name, b.gym_name, b.email, b.zoho_event_uid, b.zoho_event_etag;
$$;

revoke all on function public.save_demo_zoho_event(uuid, uuid, text, text, text, text) from public;
revoke all on function public.cancel_demo(uuid) from public;
grant execute on function public.save_demo_zoho_event(uuid, uuid, text, text, text, text) to anon, authenticated;
grant execute on function public.cancel_demo(uuid) to anon, authenticated;

notify pgrst, 'reload schema';

commit;
