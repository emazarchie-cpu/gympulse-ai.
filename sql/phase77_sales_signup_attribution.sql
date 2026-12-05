-- GymPulse AI · sales prospect signup attribution
-- Additive: does not alter gym/member operations or payment records.
begin;

alter table public.sales_prospects
  add column if not exists gym_id uuid references public.gyms(id) on delete set null,
  add column if not exists referral_token text,
  add column if not exists attributed_at timestamptz,
  add column if not exists attribution_method text;

update public.sales_prospects
set referral_token = 'GP-' || upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 12))
where referral_token is null or btrim(referral_token) = '';

alter table public.sales_prospects
  alter column referral_token set default ('GP-' || upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 12))),
  alter column referral_token set not null;

create unique index if not exists sales_prospects_referral_token_uidx
  on public.sales_prospects(referral_token);
create unique index if not exists sales_prospects_gym_id_uidx
  on public.sales_prospects(gym_id) where gym_id is not null;
create index if not exists sales_prospects_attribution_partner_idx
  on public.sales_prospects(partner_user_id, gym_id) where gym_id is not null;

-- Sales partners may edit their prospect notes/stage, but never attribution ownership or tokens.
create or replace function public.gp_protect_sales_attribution()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  if coalesce(auth.role(), '') = 'authenticated' and pg_trigger_depth() <= 1 and (
    new.gym_id is distinct from old.gym_id
    or new.referral_token is distinct from old.referral_token
    or new.attributed_at is distinct from old.attributed_at
    or new.attribution_method is distinct from old.attribution_method
  ) then
    raise exception 'Sales attribution can only be changed by GymPulse AI administrators.';
  end if;
  return new;
end;
$$;

drop trigger if exists sales_attribution_protected on public.sales_prospects;
create trigger sales_attribution_protected
before update on public.sales_prospects
for each row execute function public.gp_protect_sales_attribution();

-- When a gym account is created from a partner's unique signup URL, the signup
-- metadata carries sales_ref. The database resolves it server-side and links
-- the new gym once. The browser never supplies a partner ID or gym ID.
create or replace function public.gp_attribute_new_gym_from_sales_ref()
returns trigger
language plpgsql
security definer
set search_path = public, auth, pg_temp
as $$
declare
  v_sales_ref text;
begin
  select nullif(btrim(raw_user_meta_data ->> 'sales_ref'), '')
    into v_sales_ref
  from auth.users
  where id = new.owner_id;

  if v_sales_ref is not null then
    update public.sales_prospects
       set gym_id = new.id,
           attributed_at = now(),
           attribution_method = 'signup_link',
           updated_at = now()
     where referral_token = v_sales_ref
       and gym_id is null;
  end if;
  return new;
end;
$$;

drop trigger if exists gyms_sales_ref_attribution on public.gyms;
create trigger gyms_sales_ref_attribution
after insert on public.gyms
for each row execute function public.gp_attribute_new_gym_from_sales_ref();

commit;

select column_name, data_type, is_nullable
from information_schema.columns
where table_schema = 'public' and table_name = 'sales_prospects'
  and column_name in ('gym_id','referral_token','attributed_at','attribution_method')
order by ordinal_position;
