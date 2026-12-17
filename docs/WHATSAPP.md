# WhatsApp channel

GymPulse AI's automatic messages (renewal reminders, we missed you, new-member check-ins, celebrations,
happiness check) can go out on WhatsApp as well as email. Each gym chooses in **Grow → Automatic messages →
How messages go out**: *Email only*, *WhatsApp first* (email if the member isn't on WhatsApp, or WhatsApp fails),
or *WhatsApp and email*. Until the settings below are added, everything keeps going by email.

Members tap reply buttons on the message:

| Message | Buttons | What happens |
|---|---|---|
| Renewal reminder | Renew now · Talk to us | Renew now sends the gym's payment options (Paystack link, bank details); both land in Follow-ups |
| We missed you | Yes, I'll come in · Pause my membership | Friendly reply; both land in Follow-ups |
| New member check-in | Going great · I'd like some help | "Help" lands in Follow-ups |
| Celebration | Thank you! | — |
| Happiness check | Love it · Happy · It's okay · Not happy | Saved as their answer (Grow → Happiness); unhappy answers land in Follow-ups |

Replying **STOP** switches WhatsApp off for that member (START switches it back on). Every other reply lands in
the Follow-ups inbox. Delivered and read ticks are tracked.

## Setup

1. **Meta Business portfolio** and **business verification** (business.facebook.com → Business settings →
   Security centre). Use the CAC certificate, address and usegympulseai.com.
2. **Meta app** at developers.facebook.com → Create app → Business → add **WhatsApp**. The test number works
   straight away for up to 5 recipient numbers.
3. **Phone number**: add GymPulse AI's number in WhatsApp Manager (a WhatsApp Business App number can be
   connected and kept), set the display name, add a payment method.
4. **Permanent token**: Business settings → System users → add an admin system user → assign the app and the
   WhatsApp account → Generate token with `whatsapp_business_messaging` and `whatsapp_business_management`.
5. **Secrets** (never in chat or code):

   | Name | Where it comes from | Render | GitHub | Supabase function |
   |---|---|---|---|---|
   | `WHATSAPP_TOKEN` | step 4 | ✓ | ✓ | ✓ |
   | `WHATSAPP_PHONE_ID` | WhatsApp → API setup → Phone number ID | ✓ | ✓ | |
   | `WHATSAPP_WABA_ID` | WhatsApp Business Account ID | ✓ | | |
   | `WHATSAPP_APP_SECRET` | App settings → Basic → App secret | | | ✓ |
   | `WHATSAPP_VERIFY_TOKEN` | any passphrase you make up | | | ✓ |

6. **Database**: run `sql/phase17_whatsapp.sql` in the Supabase SQL Editor.
7. **Webhook** (easiest, works from a phone): add the GitHub secrets `SUPABASE_ACCESS_TOKEN` (Supabase → avatar →
   Account preferences → Access tokens), `WHATSAPP_APP_SECRET` and `WHATSAPP_VERIFY_TOKEN`, then GitHub → Actions →
   **Deploy WhatsApp webhook** → Run workflow. It deploys the function with JWT verification off, saves its secrets
   and prints the callback URL. Then do the Meta part below.
   Or by hand: Supabase → Edge Functions → Deploy a new function named `whatsapp-webhook`, paste
   `supabase/functions/whatsapp-webhook/index.ts`, and turn **Enforce JWT verification off** (Meta can't send a
   Supabase login; the function checks Meta's signature instead). Add the three function secrets above.
   Then in the Meta app: WhatsApp → Configuration → Webhook: callback URL
   `https://<project>.supabase.co/functions/v1/whatsapp-webhook`, verify token = `WHATSAPP_VERIFY_TOKEN`,
   and subscribe to **messages**.
7b. **Real number** (after business verification): add it in WhatsApp Manager, verify it by SMS, add a payment
   method, and give the system user Full control of that WhatsApp account. Add a GitHub secret `WHATSAPP_PIN`
   (any 6 digits you choose: the number's two-step verification PIN), then run **Deploy WhatsApp webhook** with the
   App ID, that account's WhatsApp Business Account ID and the number's Phone number ID. It connects the webhook to
   the account and registers the number for sending. Update `WHATSAPP_PHONE_ID` and `WHATSAPP_WABA_ID` in Render and
   GitHub, then submit the templates again (templates belong to each WhatsApp account).
8. **Templates**: in GymPulse **Admin → WhatsApp**, press *Submit templates to Meta*. Approval usually takes
   minutes to a day; the table shows each status. Send yourself a test from the same page.
9. Each gym picks its channel in Grow → Automatic messages.

## Controlling the cost

In **Grow → Automatic messages → How messages go out** each gym chooses:
- **Which messages can use WhatsApp**: *Renewal reminders only* (default, cheapest: utility messages) or *All automatic
  messages* (adds marketing messages: we missed you, new members, celebrations, happiness check).
  Messages that may not use WhatsApp go by email.
- **Most WhatsApp messages a month** (default 400, 0 = no limit). When the limit is reached, automatic messages go by
  email until the next month. Renewal reminders are sent first each day, so they get the WhatsApp slots first.
- The card shows this month's WhatsApp messages and the estimated Meta cost.

**Admin → WhatsApp** shows every gym's messages and estimated cost this month. Estimates use Nigeria rates
($0.0067 utility, $0.0516 marketing per message, replies counted as utility) and `WHATSAPP_NAIRA_PER_USD`
(default 1550, set it in Render to update). Meta's actual bill is in WhatsApp Manager.

## Costs and rules

Meta charges per template message (utility for renewal reminders, marketing for the rest; prices depend on the
member's country). Since 1 October 2026 replies within 24 hours of a member's message are also charged (at the utility rate).
Only message members who gave their number to the gym; STOP is always honoured.

All gyms currently send from GymPulse AI's number with the gym's name in the message. Connecting each gym's own
number (Meta Embedded Signup, Tech Provider) is a later step.

The older webhook receiver draft was replaced by the Supabase function and has been removed.
