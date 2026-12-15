-- Keep demo bookings mutually exclusive even if duration settings differ.
-- Run after sql/demo_bookings.sql in Supabase SQL Editor.
create or replace function public.book_demo(
    p_name text, p_email text, p_phone text, p_gym text, p_members text,
    p_notes text, p_starts_at timestamptz, p_duration int default 30)
returns table (booking_id uuid, cancel_token uuid, starts_at timestamptz)
language plpgsql security definer set search_path = public as $$
declare
    r public.demo_bookings;
    v_duration int := greatest(15, least(coalesce(p_duration, 30), 90));
begin
    if coalesce(trim(p_name), '') = '' or coalesce(trim(p_gym), '') = '' then
        raise exception 'missing_fields';
    end if;
    if p_email !~* '^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$' then
        raise exception 'bad_email';
    end if;
    if p_starts_at < now() + interval '1 hour' or p_starts_at > now() + interval '90 days' then
        raise exception 'bad_time';
    end if;

    -- Serialize slot checks so simultaneous requests cannot both pass.
    perform pg_advisory_xact_lock(hashtext('gympulse_demo_booking'));

    if exists (
        select 1 from public.demo_bookings b
        where b.status = 'booked'
          and b.starts_at < p_starts_at + make_interval(mins => v_duration)
          and b.starts_at + make_interval(mins => b.duration_min) > p_starts_at
    ) then
        raise exception 'slot_taken';
    end if;

    if (select count(*) from public.demo_bookings b
        where lower(b.email) = lower(trim(p_email)) and b.status = 'booked'
          and b.starts_at > now()) >= 2 then
        raise exception 'too_many';
    end if;

    insert into public.demo_bookings (full_name, email, phone, gym_name, members_count,
                                      notes, starts_at, duration_min)
    values (left(trim(p_name), 120), lower(left(trim(p_email), 200)), left(trim(p_phone), 40),
            left(trim(p_gym), 160), left(trim(p_members), 40), left(trim(p_notes), 1000),
            p_starts_at, v_duration)
    returning * into r;

    return query select r.id, r.cancel_token, r.starts_at;
end $$;
