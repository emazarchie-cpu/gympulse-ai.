-- GymPulse AI · Phase 74 · Staff access levels: manager, receptionist, accountant (Owner → Team & access)
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
begin;
alter table public.gym_staff add column if not exists access text not null default 'manager';
do $$
begin
    if not exists (select 1 from pg_constraint where conname = 'gym_staff_access_check') then
        alter table public.gym_staff add constraint gym_staff_access_check
            check (access in ('manager', 'receptionist', 'accountant'));
    end if;
end $$;
create or replace function public.gp_staff_context()
returns json language sql stable security definer set search_path to 'public' as $function$
    select json_build_object(
        'staff', json_build_object('id', s.id, 'full_name', s.full_name, 'email', s.email, 'status', s.status,
                                   'role', s.role, 'trainer_id', s.trainer_id, 'access', s.access),
        'gym', row_to_json(g),
        'owner', json_build_object('id', p.id, 'full_name', p.full_name, 'business_name', p.business_name,
                                   'settings', p.settings))
    from public.gym_staff s
    join public.gyms g on g.id = s.gym_id
    left join public.profiles p on p.id = g.owner_id
    where s.user_id = auth.uid()
    limit 1;
$function$;
commit;
