-- Phase 82: members scan their own face in the member app; the gym's door bridge puts it on the
-- Hikvision terminal(s) and GymPulse AI deletes the photo as soon as the terminal has it.
--
--   face_enrolments       one row per scan (kind 'add') or per removal (kind 'remove').
--                         photo is a base64 JPEG, kept only until the terminal confirms or the job ends.
--   door_config.face_approval  true: the gym checks each scan before it goes to the door.
--   face_jobs_take(key)   the bridge collects scans and removals for its gym (device key, like door commands).
--   face_job_done(...)    the bridge reports back; the photo is cleared either way.
create table if not exists public.face_enrolments (
    id          uuid primary key default gen_random_uuid(),
    gym_id      uuid not null references public.gyms (id) on delete cascade,
    member_id   uuid not null references public.members (id) on delete cascade,
    kind        text not null default 'add' check (kind in ('add', 'remove')),
    status      text not null default 'queued'
                check (status in ('waiting', 'queued', 'sending', 'on_door', 'failed', 'rejected', 'removed', 'cancelled')),
    photo       text,
    note        text,
    taken_at    timestamptz,
    done_at     timestamptz,
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);
create index if not exists face_enrolments_gym_status on public.face_enrolments (gym_id, status);
create index if not exists face_enrolments_member on public.face_enrolments (member_id, created_at desc);
alter table public.face_enrolments enable row level security;

drop policy if exists face_enrolments_owner_read on public.face_enrolments;
create policy face_enrolments_owner_read on public.face_enrolments for select to authenticated
    using (public.gp_owns_gym(gym_id));
drop policy if exists face_enrolments_owner_update on public.face_enrolments;
create policy face_enrolments_owner_update on public.face_enrolments for update to authenticated
    using (public.gp_owns_gym(gym_id)) with check (public.gp_owns_gym(gym_id));

alter table public.door_config add column if not exists face_approval boolean not null default false;

create or replace function public.face_jobs_take(p_device_key text)
returns json
language plpgsql security definer set search_path = public as $$
declare
    g     uuid;
    rows  json;
begin
    if coalesce(p_device_key, '') = '' then return json_build_object('ok', false, 'error', 'invalid key'); end if;
    select id into g from gyms where device_key = p_device_key;
    if g is null then return json_build_object('ok', false, 'error', 'invalid key'); end if;
    with taken as (
        update face_enrolments f set status = 'sending', taken_at = now(), updated_at = now()
         where f.id in (select x.id from face_enrolments x
                         where x.gym_id = g
                           and (x.status = 'queued'
                                or (x.status = 'sending' and x.taken_at < now() - interval '10 minutes'))
                         order by x.created_at limit 10)
        returning f.id, f.member_id, f.kind, f.photo
    )
    select coalesce(json_agg(json_build_object(
               'id', t.id, 'kind', t.kind, 'photo', t.photo, 'name', m.full_name,
               'code', upper(left(replace(m.id::text, '-', ''), 8)),
               'until', m.membership_end)), '[]'::json)
      into rows
      from taken t join members m on m.id = t.member_id;
    return json_build_object('ok', true, 'jobs', rows);
end $$;

create or replace function public.face_job_done(p_device_key text, p_id uuid, p_ok boolean, p_note text default null)
returns json
language plpgsql security definer set search_path = public as $$
declare
    g  uuid;
    k  text;
begin
    select id into g from gyms where device_key = coalesce(p_device_key, '');
    if g is null then return json_build_object('ok', false, 'error', 'invalid key'); end if;
    select kind into k from face_enrolments where id = p_id and gym_id = g;
    if k is null then return json_build_object('ok', false, 'error', 'not found'); end if;
    if k = 'add' then
        update face_enrolments
           set status = case when p_ok then 'on_door' else 'failed' end, photo = null,
               note = left(p_note, 300), done_at = now(), updated_at = now()
         where id = p_id;
    else                                  -- an offline terminal is retried by the bridge; a refusal is shown to the gym
        update face_enrolments
           set status = case when p_ok then 'removed' else 'failed' end,
               note = left(p_note, 300), done_at = now(), updated_at = now()
         where id = p_id;
    end if;
    return json_build_object('ok', true);
end $$;

revoke all on function public.face_jobs_take(text) from public;
revoke all on function public.face_job_done(text, uuid, boolean, text) from public;
grant execute on function public.face_jobs_take(text) to anon, service_role;
grant execute on function public.face_job_done(text, uuid, boolean, text) to anon, service_role;
