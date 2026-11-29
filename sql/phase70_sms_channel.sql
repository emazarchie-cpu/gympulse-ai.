-- GymPulse AI · Phase 70 · SMS in the Inbox (gympulse_sms: when WhatsApp can't reach someone)
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again.
begin;
alter table public.messages drop constraint if exists messages_channel_check;
alter table public.messages add constraint messages_channel_check
    check (channel = any (array['whatsapp'::text, 'email'::text, 'portal'::text, 'sms'::text]));
commit;
