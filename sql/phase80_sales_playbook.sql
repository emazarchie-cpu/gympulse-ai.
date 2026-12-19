-- GymPulse AI · Sales assistant: the cold-call pitch every call script starts from (gympulse_sales_coach.py)
-- Additive. The founder writes it from Admin -> Sales (server key); sales partners can read it.
begin;

create table if not exists public.sales_playbook (
  key        text primary key,
  body       text not null default '',
  updated_at timestamptz not null default now()
);

alter table public.sales_playbook enable row level security;

do $$
begin
  if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'sales_playbook'
                 and policyname = 'sales_partners_read_playbook') then
    create policy sales_partners_read_playbook on public.sales_playbook for select to authenticated
      using (exists (select 1 from public.sales_partners sp where sp.user_id = auth.uid()));
  end if;
end $$;

commit;
