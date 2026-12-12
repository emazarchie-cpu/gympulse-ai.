-- GymPulse AI · Phase 77 · Hikvision device registry and owner access settings
-- Run once in Supabase SQL Editor. Safe to re-run.
begin;
alter table public.door_config
  add column if not exists hikvision_devices jsonb not null default '[]'::jsonb,
  add column if not exists hikvision_offline_policy text not null default 'deny'
    check (hikvision_offline_policy in ('deny','allow')),
  add column if not exists hikvision_unlock_seconds integer not null default 3
    check (hikvision_unlock_seconds between 1 and 10);
commit;
