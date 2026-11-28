-- =====================================================================
-- GymPulse AI · Phase 62 · The WhatsApp assistant, and member-app messages in the Inbox
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run again; it deletes nothing.
--
-- * messages.channel also allows 'portal' (messages from and to the member app), so replies from the Inbox's
--   "Member app" option save. (The member app itself used to fall back to 'email'.)
-- * The assistant's replies are messages with meta.assistant = true (supabase/functions/whatsapp-webhook).
-- =====================================================================

begin;

alter table public.messages drop constraint if exists messages_channel_check;
alter table public.messages add constraint messages_channel_check
    check (channel = any (array['whatsapp'::text, 'email'::text, 'portal'::text]));

create index if not exists messages_wa_to_recent on public.messages (gym_id, wa_to, created_at desc) where wa_to is not null;

commit;
