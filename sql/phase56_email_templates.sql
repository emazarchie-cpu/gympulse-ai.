-- =====================================================================
-- GymPulse AI · Phase 56 · The gym's own email templates
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- Safe to run again. It adds one table; it deletes nothing.
--
-- Owners write their own emails in Follow-ups -> Templates, with fields such as {First name} or {Plan ends}
-- that are filled in for each member, then send them to one member or a group.
-- Replies to these emails come back into Follow-ups -> Inbox (supabase/functions/email-inbound).
-- =====================================================================

begin;

create table if not exists public.email_templates (
    id          uuid primary key default gen_random_uuid(),
    gym_id      uuid not null references public.gyms (id) on delete cascade,
    name        text not null check (length(trim(name)) between 1 and 80),
    subject     text not null default '' check (length(subject) <= 200),
    body        text not null default '' check (length(body) <= 8000),
    button      text,                          -- null, 'pay' (renew online) or 'portal' (member app)
    times_sent  integer not null default 0,
    last_sent_at timestamptz,
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);
-- How it looks: {"style": personal|letter|headline|photo, "theme": light|dark, "accent": "#hex",
--               "headline": text, "button_label": text, "signoff": text}
alter table public.email_templates add column if not exists design jsonb not null default '{}'::jsonb;
create index if not exists email_templates_gym on public.email_templates (gym_id, updated_at desc);

alter table public.email_templates enable row level security;
do $$
begin
    if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'email_templates'
                   and policyname = 'gp_gym_owner') then
        create policy gp_gym_owner on public.email_templates for all to authenticated
            using (public.gp_owns_gym(gym_id)) with check (public.gp_owns_gym(gym_id));
    end if;
end $$;

-- Replies that arrive by email are matched to the email they answer (messages.provider_id = Resend id)
create index if not exists messages_provider_id on public.messages (provider_id) where provider_id is not null;

commit;
