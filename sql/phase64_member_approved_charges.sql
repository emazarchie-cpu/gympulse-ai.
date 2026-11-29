-- =====================================================================
-- GymPulse AI · Phase 64 · Charges to a member's balance need the member's OK
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
--
-- Members complained that staff added things to their balance they never bought. From now on nobody at the gym
-- can raise a member's balance directly:
--   * a shop sale "on their balance", or a balance staff add, is saved as a PENDING charge (balance_charges);
--   * it only reaches the member's balance when the member approves it: in their member app, or at the desk
--     by showing the live code from their app (which proves they're there);
--   * the member can say "This isn't mine", and the owner sees it as disputed;
--   * a database trigger refuses any other increase of members.balance_owed by a gym login, so no screen,
--     script or mistake can get round it. Payments (decreases) work as before.
-- Importing balances from GymMaster during a switch uses balance_import (owner only), which says so in the history.
-- =====================================================================

begin;

create table if not exists public.balance_charges (
    id           uuid primary key default gen_random_uuid(),
    gym_id       uuid not null references public.gyms (id) on delete cascade,
    member_id    uuid not null references public.members (id) on delete cascade,
    amount       numeric(12, 2) not null check (amount > 0 and amount <= 10000000),
    what         text not null,
    source       text not null default 'staff' check (source in ('shop', 'staff')),
    sale_id      uuid,
    status       text not null default 'pending' check (status in ('pending', 'approved', 'declined', 'cancelled')),
    created_by   text,
    created_at   timestamptz not null default now(),
    decided_at   timestamptz,
    decided_how  text
);
create index if not exists balance_charges_gym on public.balance_charges (gym_id, status, created_at desc);
create index if not exists balance_charges_member on public.balance_charges (member_id, status);

alter table public.balance_charges enable row level security;
do $$
begin
    if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'balance_charges'
                   and policyname = 'gp_gym_read') then
        create policy gp_gym_read on public.balance_charges for select to authenticated
            using (public.gp_owns_gym(gym_id));
    end if;
end $$;
-- gym logins read charges; every write goes through the functions below

-- 1 · the guard: a gym login can't raise a balance unless one of the functions below is doing it
create or replace function public.gp_balance_guard()
returns trigger language plpgsql as $$
begin
    if coalesce(new.balance_owed, 0) > coalesce(old.balance_owed, 0)
       and current_user = 'authenticated'
       and coalesce(current_setting('gp.balance_ok', true), '') <> '1' then
        raise exception 'A member''s balance can only go up when the member approves the charge.'
            using errcode = 'P0001';
    end if;
    return new;
end $$;

drop trigger if exists gp_balance_guard on public.members;
create trigger gp_balance_guard before update of balance_owed on public.members
    for each row execute function public.gp_balance_guard();

-- 2 · staff ask for a charge (pending until the member says yes)
create or replace function public.balance_charge_request(p_gym_id uuid, p_member_id uuid, p_amount numeric,
                                                         p_what text, p_by text, p_source text default 'staff',
                                                         p_sale_id uuid default null)
returns json language plpgsql security definer set search_path = public as $$
declare v uuid;
begin
    if not public.gp_owns_gym(p_gym_id) then return json_build_object('ok', false, 'error', 'not allowed'); end if;
    if not exists (select 1 from members where id = p_member_id and gym_id = p_gym_id) then
        return json_build_object('ok', false, 'error', 'Member not found');
    end if;
    if coalesce(p_amount, 0) <= 0 then return json_build_object('ok', false, 'error', 'Enter an amount'); end if;
    insert into balance_charges (gym_id, member_id, amount, what, source, sale_id, created_by)
    values (p_gym_id, p_member_id, round(p_amount, 2), left(coalesce(nullif(trim(p_what), ''), 'Charge'), 300),
            case when p_source = 'shop' then 'shop' else 'staff' end, p_sale_id, left(coalesce(p_by, ''), 60))
    returning id into v;
    return json_build_object('ok', true, 'charge_id', v);
end $$;
revoke all on function public.balance_charge_request(uuid, uuid, numeric, text, text, text, uuid) from public;
grant execute on function public.balance_charge_request(uuid, uuid, numeric, text, text, text, uuid) to authenticated, service_role;

-- 3 · the member decides (member app, or the desk after checking their live code: both server side only)
create or replace function public.balance_charge_decide(p_charge uuid, p_approve boolean, p_how text)
returns json language plpgsql security definer set search_path = public as $$
declare c public.balance_charges%rowtype;
begin
    select * into c from balance_charges where id = p_charge for update;
    if c.id is null then return json_build_object('ok', false, 'error', 'Charge not found'); end if;
    if c.status <> 'pending' then return json_build_object('ok', false, 'error', 'Already ' || c.status); end if;
    update balance_charges set status = case when p_approve then 'approved' else 'declined' end,
                               decided_at = now(), decided_how = left(coalesce(p_how, ''), 60)
     where id = c.id;
    if p_approve then
        perform set_config('gp.balance_ok', '1', true);
        update members set balance_owed = coalesce(balance_owed, 0) + c.amount,
                           balance_note = left(trim(both ' ;' from coalesce(balance_note, '') || '; ' || c.what), 200)
         where id = c.member_id;
    end if;
    return json_build_object('ok', true, 'approved', p_approve);
end $$;
revoke all on function public.balance_charge_decide(uuid, boolean, text) from public;
grant execute on function public.balance_charge_decide(uuid, boolean, text) to service_role;

-- 4 · staff can cancel a pending charge they made by mistake
create or replace function public.balance_charge_cancel(p_charge uuid)
returns json language plpgsql security definer set search_path = public as $$
declare g uuid;
begin
    select gym_id into g from balance_charges where id = p_charge and status = 'pending';
    if g is null or not public.gp_owns_gym(g) then return json_build_object('ok', false, 'error', 'not allowed'); end if;
    update balance_charges set status = 'cancelled', decided_at = now(), decided_how = 'staff' where id = p_charge;
    return json_build_object('ok', true);
end $$;
revoke all on function public.balance_charge_cancel(uuid) from public;
grant execute on function public.balance_charge_cancel(uuid) to authenticated, service_role;

-- 5 · balances brought over from GymMaster or another system when switching (owner's import only)
create or replace function public.balance_import(p_gym_id uuid, p_rows jsonb)
returns json language plpgsql security definer set search_path = public as $$
declare r jsonb; n integer := 0;
begin
    if not public.gp_owns_gym(p_gym_id) then return json_build_object('ok', false, 'error', 'not allowed'); end if;
    perform set_config('gp.balance_ok', '1', true);
    for r in select * from jsonb_array_elements(coalesce(p_rows, '[]'::jsonb)) loop
        update members set balance_owed = greatest(0, coalesce((r ->> 'amount')::numeric, 0)),
                           balance_note = 'Brought over from your previous software'
         where id = (r ->> 'id')::uuid and gym_id = p_gym_id
           and coalesce(balance_owed, 0) <> greatest(0, coalesce((r ->> 'amount')::numeric, 0));
        if found then n := n + 1; end if;
    end loop;
    return json_build_object('ok', true, 'updated', n);
end $$;
revoke all on function public.balance_import(uuid, jsonb) from public;
grant execute on function public.balance_import(uuid, jsonb) to authenticated, service_role;

-- 6 · shop sales "on their balance" become a pending charge instead of going straight on the balance
create or replace function public.shop_sell(p_gym_id uuid, p_member_id uuid, p_buyer_name text, p_buyer_phone text,
                                            p_items jsonb, p_method text, p_staff text)
returns json language plpgsql set search_path to 'public' as $function$
declare
    it        jsonb;
    p         public.shop_products%rowtype;
    q         integer;
    lines     jsonb := '[]'::jsonb;
    v_total   numeric(12, 2) := 0;
    v_passes  integer := 0;
    v_sale    uuid;
    v_phone   text := nullif(regexp_replace(coalesce(p_buyer_phone, ''), '[^0-9+]', '', 'g'), '');
    v_name    text := nullif(trim(coalesce(p_buyer_name, '')), '');
    v_note    text;
    v_what    text;
begin
    if not public.gp_owns_gym(p_gym_id) then
        return json_build_object('ok', false, 'error', 'not allowed');
    end if;
    if p_method not in ('cash', 'transfer', 'pos', 'account') then
        return json_build_object('ok', false, 'error', 'Choose how they paid');
    end if;
    if p_method = 'account' and p_member_id is null then
        return json_build_object('ok', false, 'error', 'Only a member can add it to their balance');
    end if;
    for it in select * from jsonb_array_elements(coalesce(p_items, '[]'::jsonb)) loop
        q := greatest(coalesce((it ->> 'qty')::integer, 0), 0);
        continue when q = 0;
        p := null;
        select * into p from shop_products where id = (it ->> 'product_id')::uuid and gym_id = p_gym_id;
        if p.id is null then
            raise exception 'A product was removed. Refresh and try again.';
        end if;
        lines := lines || jsonb_build_object('product_id', p.id, 'name', p.name, 'qty', q, 'price', p.price);
        v_total := v_total + p.price * q;
        if p.category = 'day_pass' then v_passes := v_passes + q; end if;
        if p.stock is not null then
            update shop_products set stock = stock - q where id = p.id;
        end if;
    end loop;
    if jsonb_array_length(lines) = 0 then
        return json_build_object('ok', false, 'error', 'Add at least one item');
    end if;

    insert into shop_sales (gym_id, member_id, buyer_name, buyer_phone, items, total, method, day_passes, staff)
    values (p_gym_id, p_member_id, v_name, v_phone, lines, v_total, p_method, v_passes, left(p_staff, 60))
    returning id into v_sale;

    if p_method = 'account' then
        select 'Shop: ' || string_agg((l ->> 'qty') || ' x ' || (l ->> 'name'), ', ') into v_what
          from jsonb_array_elements(lines) l;
        insert into balance_charges (gym_id, member_id, amount, what, source, sale_id, created_by)
        values (p_gym_id, p_member_id, v_total, left(v_what, 300), 'shop', v_sale, left(p_staff, 60));
    end if;

    if v_passes > 0 and p_member_id is null and v_phone is not null
       and not exists (select 1 from prospects x where x.gym_id = p_gym_id
                         and regexp_replace(coalesce(x.phone, ''), '[^0-9]', '', 'g')
                             = regexp_replace(v_phone, '[^0-9]', '', 'g')) then
        v_note := 'Bought a day pass on ' || to_char(now() at time zone 'Africa/Lagos', 'DD Mon YYYY') || '.';
        insert into prospects (gym_id, full_name, phone, source, stage, notes, next_follow_up)
        values (p_gym_id, coalesce(v_name, 'Day pass visitor'), v_phone, 'walk_in', 'visited', v_note,
                (now() at time zone 'Africa/Lagos')::date + 1);
    end if;

    return json_build_object('ok', true, 'sale_id', v_sale, 'total', v_total, 'day_passes', v_passes,
                             'pending', p_method = 'account');
end $function$;

commit;

-- 7 · undoing a shop sale: a charge not yet approved is cancelled; an approved one comes off the balance
create or replace function public.shop_void(p_sale_id uuid)
returns json language plpgsql set search_path to 'public' as $function$
declare
    s   public.shop_sales%rowtype;
    it  jsonb;
    was_approved boolean;
begin
    select * into s from shop_sales where id = p_sale_id;
    if s.id is null or not public.gp_owns_gym(s.gym_id) then
        return json_build_object('ok', false, 'error', 'Sale not found');
    end if;
    if s.voided then
        return json_build_object('ok', true, 'already', true);
    end if;
    for it in select * from jsonb_array_elements(s.items) loop
        update shop_products set stock = stock + coalesce((it ->> 'qty')::integer, 0)
         where id = (it ->> 'product_id')::uuid and gym_id = s.gym_id and stock is not null;
    end loop;
    if s.method = 'account' and s.member_id is not null then
        update balance_charges set status = 'cancelled', decided_at = now(), decided_how = 'sale undone'
         where sale_id = s.id and status = 'pending';
        select exists (select 1 from balance_charges where sale_id = s.id and status = 'approved') into was_approved;
        if was_approved or not exists (select 1 from balance_charges where sale_id = s.id) then
            update members set balance_owed = greatest(coalesce(balance_owed, 0) - s.total, 0)
             where id = s.member_id and gym_id = s.gym_id;
        end if;
    end if;
    update shop_sales set voided = true where id = s.id;
    return json_build_object('ok', true);
end $function$;
