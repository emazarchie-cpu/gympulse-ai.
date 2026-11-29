-- GymPulse AI · Phase 73 · Trainer pay (Grow → Team & reports → Trainer results)
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
--   trainers.pay_per_session  naira per PT session marked done
--   trainers.pay_percent      percent of the PT money their clients paid that month
begin;
alter table public.trainers add column if not exists pay_per_session numeric(12, 2) check (pay_per_session is null or pay_per_session >= 0);
alter table public.trainers add column if not exists pay_percent numeric(5, 2) check (pay_percent is null or (pay_percent >= 0 and pay_percent <= 100));
commit;
