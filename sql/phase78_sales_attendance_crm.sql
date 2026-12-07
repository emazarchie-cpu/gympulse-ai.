-- GymPulse AI · Sales workspace attendance and CRM next actions
-- Additive migration. Sales-partner data only; no gym-owner/member operations are changed.
begin;

alter table public.sales_daily_checkins
  add column if not exists clock_in_at timestamptz,
  add column if not exists clock_out_at timestamptz,
  add column if not exists work_status text not null default 'not_started'
    check (work_status in ('not_started','clocked_in','clocked_out'));

alter table public.sales_prospects
  add column if not exists next_action text;

create index if not exists sales_daily_checkins_partner_date_idx
  on public.sales_daily_checkins(partner_user_id, checkin_date desc);

commit;

select column_name, data_type
from information_schema.columns
where table_schema='public'
  and ((table_name='sales_daily_checkins' and column_name in ('clock_in_at','clock_out_at','work_status'))
    or (table_name='sales_prospects' and column_name='next_action'))
order by table_name, column_name;
