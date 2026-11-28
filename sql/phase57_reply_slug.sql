-- =====================================================================
-- GymPulse AI · Phase 57 · A reply address in the gym's name
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again.
--
-- Members' replies go to <gym-name>@reply.usegympulseai.com (e.g. demo-fitness-lagos@...), and the
-- email-inbound function finds the gym by that name. Each gym gets its own name once; if two gyms share a
-- name, the second gets "-2". It doesn't change when the gym is renamed, so old emails still reach it.
-- =====================================================================

begin;

alter table public.gyms add column if not exists reply_slug text;
create unique index if not exists gyms_reply_slug on public.gyms (reply_slug) where reply_slug is not null;

create or replace function public.gp_make_reply_slug(p_name text, p_gym uuid)
returns text language plpgsql set search_path = public as $$
declare
    base text := left(trim(both '-' from regexp_replace(lower(coalesce(p_name, '')), '[^a-z0-9]+', '-', 'g')), 40);
    s    text;
    n    integer := 1;
begin
    if base is null or base = '' or base ~ '^reply' then
        base := 'gym-' || left(replace(p_gym::text, '-', ''), 6);
    end if;
    s := base;
    while exists (select 1 from gyms where reply_slug = s and id <> p_gym) loop
        n := n + 1;
        s := base || '-' || n;
    end loop;
    return s;
end $$;

create or replace function public.gp_gyms_reply_slug() returns trigger
language plpgsql set search_path = public as $$
begin
    if new.reply_slug is null then
        new.reply_slug := public.gp_make_reply_slug(new.business_name, new.id);
    end if;
    return new;
end $$;

drop trigger if exists gyms_reply_slug on public.gyms;
create trigger gyms_reply_slug before insert or update of business_name on public.gyms
    for each row execute function public.gp_gyms_reply_slug();

-- Existing gyms, oldest first so the first gym keeps the plain name
do $$
declare g record;
begin
    for g in select id, business_name from gyms where reply_slug is null order by created_at nulls last, id loop
        update gyms set reply_slug = public.gp_make_reply_slug(g.business_name, g.id) where id = g.id;
    end loop;
end $$;

commit;
