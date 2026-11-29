-- =====================================================================
-- GymPulse AI · Phase 67 · Pay on the spot: members can't owe
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
--
-- Gym owners want no debts at all: everything is paid at the time, by QR (recorded by itself), cash, transfer
-- or POS. Nothing can be added to a member's balance any more:
--   * shop_sell refuses "on their balance";
--   * balance_charge_request refuses (no new charges to approve);
--   * the phase 64 trigger still blocks any other way of raising a balance from a gym login.
-- Balances brought over from old software (balance_import) can still be paid off.
-- =====================================================================

begin;

create or replace function public.balance_charge_request(p_gym_id uuid, p_member_id uuid, p_amount numeric,
                                                         p_what text, p_by text, p_source text default 'staff',
                                                         p_sale_id uuid default null)
returns json language plpgsql security definer set search_path = public as $$
begin
    return json_build_object('ok', false, 'error', 'Members pay on the spot: nothing can be added to a balance.');
end $$;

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
    if p_method = 'account' then          -- members pay on the spot: nothing goes on a balance
        return json_build_object('ok', false, 'error',
                                 'Members pay on the spot: use Pay by QR, cash, transfer or POS.');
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
