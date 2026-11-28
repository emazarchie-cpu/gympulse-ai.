// GymPulse AI · Email replies (Supabase Edge Function)
//
// Gym emails go out with Reply-To: <gym-name>@<EMAIL_INBOUND_DOMAIN>, e.g. demo-fitness-lagos@reply.usegympulseai.com
// (gympulse_campaigns.inbound_address, gyms.reply_slug). Older emails used reply-<gym id>@..., which still works.
// When a member replies, Resend receives it and calls this function (webhook event "email.received").
// It:
//   * checks the call really comes from Resend (Svix signature, RESEND_WEBHOOK_SECRET)
//   * fetches the email's text from Resend (GET /emails/receiving/{id})
//   * works out the gym from the address and the member from the sender's email
//   * saves it in Follow-ups -> Inbox (messages, channel "email", direction "in"), once
//
// Secrets (Supabase -> Edge Functions -> Secrets): RESEND_API_KEY, RESEND_WEBHOOK_SECRET (whsec_...).
// SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are provided by Supabase.
// Deploy with JWT verification OFF (Resend can't send a Supabase login). Setup: docs/EMAIL_INBOX.md.

import { createClient } from "https://esm.sh/@supabase/supabase-js@2.45.4";

const sb = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!);
const RESEND_KEY = Deno.env.get("RESEND_API_KEY") ?? "";
const SECRET = Deno.env.get("RESEND_WEBHOOK_SECRET") ?? "";
const TOLERANCE_S = 5 * 60;

function b64ToBytes(s: string): Uint8Array {
  const clean = s.replace(/-/g, "+").replace(/_/g, "/");
  const bin = atob(clean + "=".repeat((4 - (clean.length % 4)) % 4));
  return Uint8Array.from(bin, (c) => c.charCodeAt(0));
}

// The signing secret as pasted: tolerate spaces, line breaks and quote marks around it
const KEY_TEXT = SECRET.trim().replace(/^["']|["']$/g, "").trim().replace(/^whsec_/, "").replace(/\s+/g, "");

async function validSignature(raw: string, h: Headers): Promise<boolean> {
  const id = h.get("svix-id"), ts = h.get("svix-timestamp"), sigs = h.get("svix-signature");
  if (!KEY_TEXT || !id || !ts || !sigs) return false;
  if (Math.abs(Date.now() / 1000 - Number(ts)) > TOLERANCE_S) return false;      // no replayed old calls
  let keyBytes: Uint8Array;
  try { keyBytes = b64ToBytes(KEY_TEXT); } catch {
    // Safe clue only: the first 3 characters and the length, never the secret
    console.error(`RESEND_WEBHOOK_SECRET doesn't look like a Resend signing secret (starts "${SECRET.trim().slice(0, 3)}", ` +
      `${SECRET.trim().length} characters). Paste the webhook's Signing secret, which starts with whsec_.`);
    return false;
  }
  const key = await crypto.subtle.importKey("raw", keyBytes, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const mac = new Uint8Array(await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(`${id}.${ts}.${raw}`)));
  const want = btoa(String.fromCharCode(...mac));
  for (const part of sigs.split(" ")) {
    const got = part.split(",")[1] ?? "";
    if (got.length !== want.length) continue;
    let diff = 0;
    for (let i = 0; i < want.length; i++) diff |= want.charCodeAt(i) ^ got.charCodeAt(i);
    if (diff === 0) return true;
  }
  return false;
}

function bareEmail(s: string): string {
  const m = String(s ?? "").match(/<([^>]+)>/);
  return (m ? m[1] : String(s ?? "")).trim().toLowerCase();
}

// The gym, from the address the member replied to: <gym-name>@reply... (gyms.reply_slug) or reply-<gym id>@...
async function gymFrom(to: string[]): Promise<string | null> {
  for (const t of to) {
    const local = bareEmail(t).split("@")[0] ?? "";
    const m = local.match(/^reply-([0-9a-f]{32})$/);
    if (m) {
      const h = m[1];
      return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
    }
    if (/^[a-z0-9-]{1,60}$/.test(local)) {
      const { data } = await sb.from("gyms").select("id").eq("reply_slug", local).limit(1);
      if (data?.length) return data[0].id;
    }
  }
  return null;
}

function htmlToText(html: string): string {
  return html.replace(/<br\s*\/?>/gi, "\n").replace(/<\/p>/gi, "\n\n").replace(/<[^>]+>/g, "")
    .replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
    .replace(/&#39;/g, "'").replace(/&quot;/g, '"');
}

// Keep only what the member wrote, not the quoted email underneath
function newPart(text: string): string {
  const out: string[] = [];
  for (const line of text.replace(/\r/g, "").split("\n")) {
    const l = line.trim();
    if (/^On .{4,200}wrote:?$/i.test(l) || /^-{2,}\s*Original Message/i.test(l) || /^From: .+/i.test(l) && out.length
      || /^Sent from my /i.test(l)) break;
    if (l.startsWith(">")) continue;
    out.push(line);
  }
  const kept = out.join("\n").trim();
  return (kept || text.trim()).slice(0, 8000);
}

async function fetchEmail(id: string): Promise<any> {
  if (!RESEND_KEY) return {};
  const r = await fetch(`https://api.resend.com/emails/receiving/${encodeURIComponent(id)}`,
    { headers: { Authorization: `Bearer ${RESEND_KEY}` } });
  if (!r.ok) { console.error("couldn't fetch email", r.status, (await r.text()).slice(0, 200)); return {}; }
  return await r.json();
}

async function onReceived(d: any) {
  const emailId = String(d?.email_id ?? d?.id ?? "");
  if (!emailId) return;
  const { data: dup } = await sb.from("messages").select("id").eq("provider_id", emailId).limit(1);
  if (dup?.length) return;                                             // Resend retried this call
  const full = await fetchEmail(emailId);
  const to: string[] = [].concat(full.to ?? d.to ?? []);
  const gymId = await gymFrom(to);
  if (!gymId) { console.log("email to an address that isn't a gym inbox"); return; }
  const { data: gym } = await sb.from("gyms").select("id").eq("id", gymId).limit(1);
  if (!gym?.length) { console.log("no such gym"); return; }
  const from = bareEmail(full.from ?? d.from ?? "");
  let memberId: string | null = null;
  if (from) {
    const { data: m } = await sb.from("members").select("id").eq("gym_id", gymId).ilike("email", from).limit(2);
    if (m?.length === 1) memberId = m[0].id;
  }
  const text = full.text || (full.html ? htmlToText(full.html) : "");
  await sb.from("messages").insert({
    gym_id: gymId, member_id: memberId, channel: "email", direction: "in",
    subject: String(full.subject ?? d.subject ?? "").slice(0, 200) || null,
    body: newPart(text) || "(no text)", status: "received", provider_id: emailId, is_read: false,
    meta: { from },
  });
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return new Response("method not allowed", { status: 405 });
  const raw = await req.text();
  if (!(await validSignature(raw, req.headers))) return new Response("bad signature", { status: 401 });
  let body: any;
  try { body = JSON.parse(raw); } catch { return new Response("bad json", { status: 400 }); }
  if (body?.type === "email.received") {
    try { await onReceived(body.data ?? {}); } catch (e) { console.error("email", e); return new Response("error", { status: 500 }); }
  }
  return new Response("ok", { status: 200 });
});
