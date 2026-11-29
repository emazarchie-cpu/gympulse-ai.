-- =====================================================================
-- GymPulse AI · Phase 66 · Personal training paid in parts (pay before you train)
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
--
-- A PT package (say 12 sessions for ₦60,000) can be paid weekly or monthly in parts. Each part paid unlocks its
-- share of sessions (4 weekly parts: 3 sessions each). A trainer can't book a session the member hasn't paid
-- for, so if a member stops paying after week 1 they've only had week 1's sessions: the gym is never owed.
--   payment_plans.kind      'membership' (as before) or 'pt'
--   payment_plans.sessions  sessions in the PT package
--   payment_plans.trainer_id the trainer (optional)
-- A member can have one active membership plan and one active PT plan at the same time.
-- =====================================================================

begin;

alter table public.payment_plans add column if not exists kind text not null default 'membership';
alter table public.payment_plans add column if not exists sessions integer;
alter table public.payment_plans add column if not exists trainer_id uuid;
do $$
begin
    if not exists (select 1 from pg_constraint where conname = 'payment_plans_kind_check') then
        alter table public.payment_plans add constraint payment_plans_kind_check check (kind in ('membership', 'pt'));
    end if;
end $$;
drop index if exists public.payment_plans_one_active;
create unique index if not exists payment_plans_one_active_kind on public.payment_plans (member_id, kind)
    where status = 'active';

commit;
