"""GymPulse AI · members pay their gym online, and can renew automatically by card.

How the money moves
* Each gym gets a Paystack *subaccount* under GymPulse AI's Paystack account, with the gym's own bank account
  (Grow -> Collect renewals -> Online payments). GymPulse takes 0%; Paystack pays the gym's bank directly and the
  gym bears Paystack's fee (bearer = subaccount).
* A member's personal link (usegympulseai.com/?pay=<member>.<signature>) shows their plan and price and sends them
  to Paystack. When Paystack confirms, the renewal is recorded in GymPulse automatically (payments, new end date,
  credit to the play that earned it). The Paystack sync job also records payments where the member closed the page.
* Paying by card, a member can tick "renew automatically". Paystack returns a reusable *authorization* (a token, not
  the card number). On the renewal date the daily job charges it once; if that fails, the normal reminders go out.
  Members stop it from their pay link at any time.

Stored in platform_settings (gyms can't read these keys):
  "gym_paystack": {"gyms": {gym_id: {"subaccount", "bank", "bank_code", "account_last4", "account_name", "since"}}}
  "member_cards": {"gyms": {gym_id: {member_id: {"auth", "email", "last4", "brand", "exp", "on", "since"}}}}
Each Paystack payment is applied once (billing_events ref "member:<reference>").
"""
import hashlib
import hmac
import time
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote as url_quote

import streamlit as st

import gympulse_workspaces as gw

PAY_PARAM, DONE_PARAM = "pay", "pay_done"
SUB_KEY, CARDS_KEY = "gym_paystack", "member_cards"
AUTO_CHARGE_GRACE = 3            # also try a saved card up to 3 days after the plan ended


# ------------------------------------------------------------------ plumbing
def _service():
    import gympulse_billing as gbill
    return gbill._service()


def _paystack(method, path, **kw):
    import gympulse_billing as gbill
    return gbill._paystack(method, path, **kw)


def _secret():
    import gympulse_admin as gadm
    secret = gadm._env("GYMPULSE_PAYMENT_LINK_SECRET")
    if not secret:
        raise RuntimeError("GYMPULSE_PAYMENT_LINK_SECRET is not configured.")
    return secret.encode()


def _sign(member_id):
    return hmac.new(_secret(), str(member_id).encode(), hashlib.sha256).hexdigest()[:20]


def pay_url(member_id):
    return f"{gw.APP_URL}/?{PAY_PARAM}={member_id}.{_sign(member_id)}"


# ------------------------------------------------------------------ newsletter offers
# A gym's offer email gives each member their own link with the offer signed into it:
# ?pay=<member token>&o=<plans>.<last day YYYYMMDD>.<offer id>.<signature>
# <plans> is e.g. m27000-30000~q75000-90000~y280000-330000 (offer price - usual price per plan).
# The signature covers the member, so a link can't be edited or passed to someone else.
OFFER_PARAM = "o"
OFFER_PLANS = {"d": "Daily", "w": "Weekly", "f": "2 weeks", "m": "Monthly", "t": "2 months", "q": "Quarterly",
               "h": "6 months", "y": "Yearly"}
_OFFER_CODE = {v: k for k, v in OFFER_PLANS.items()}


def _offer_sig(member_id, body, until, ref):
    msg = f"offer|{member_id}|{body}|{until}|{ref}".encode()
    return hmac.new(_secret(), msg, hashlib.sha256).hexdigest()[:20]


def offer_token(member_id, prices, until, ref):
    """prices: {plan: (offer price, usual price)}. until: the offer's last day. ref: a short id for the offer."""
    body = "~".join(f"{_OFFER_CODE[gw.plan_name(p)]}{int(round(float(now)))}-{int(round(float(was or 0)))}"
                    for p, (now, was) in prices.items()
                    if gw.plan_name(p) in _OFFER_CODE and float(now or 0) > 0)
    until, ref = until.strftime("%Y%m%d"), str(ref).replace("-", "")[:12]
    return f"{body}.{until}.{ref}.{_offer_sig(member_id, body, until, ref)}"


def offer_url(member_id, prices, until, ref):
    return f"{pay_url(member_id)}&{OFFER_PARAM}={offer_token(member_id, prices, until, ref)}"


def parse_offer(member_id, token):
    """The offer in a link, if it is genuine: {plans: {plan: (price, usual)}, until, ref, ended}. Otherwise None."""
    try:
        body, until, ref, sig = str(token or "").split(".")
        if not body or not hmac.compare_digest(sig, _offer_sig(member_id, body, until, ref)):
            return None
        plans = {}
        for part in body.split("~"):
            now, was = part[1:].split("-")
            plans[OFFER_PLANS[part[0]]] = (float(now), float(was))
        last = datetime.strptime(until, "%Y%m%d").date()
        return {"plans": plans, "until": last, "ref": ref, "ended": gw.today_local() > last, "token": token}
    except Exception:
        return None


# A bring-back offer to pay the member's own plan in parts (gympulse_ladder):
# ?pay=<member token>&pp=<plan>.<parts>.<w|m>.<last day YYYYMMDD>.<signature>
# The price isn't in the link: it is the member's usual price for the plan, read when they pay.
PARTS_PARAM = "pp"


def _parts_sig(member_id, key, parts, every, until):
    msg = f"parts|{member_id}|{key}|{parts}|{every}|{until}".encode()
    return hmac.new(_secret(), msg, hashlib.sha256).hexdigest()[:20]


def parts_url(member_id, plan, parts, every, until):
    key, every = gw.plan_name(plan).replace(" ", "_"), "w" if every == "week" else "m"
    until = until.strftime("%Y%m%d")
    tok = f"{key}.{int(parts)}.{every}.{until}.{_parts_sig(member_id, key, int(parts), every, until)}"
    return f"{pay_url(member_id)}&{PARTS_PARAM}={tok}"


def parse_parts(member_id, token, grace_days=0):
    """{plan, parts, every, until, token} if the link is genuine and not past its last day (plus grace)."""
    try:
        key, parts, every, until, sig = str(token or "").split(".")
        if not hmac.compare_digest(sig, _parts_sig(member_id, key, int(parts), every, until)):
            return None
        plan, last = key.replace("_", " "), datetime.strptime(until, "%Y%m%d").date()
        if plan not in gw.PLAN_DAYS or int(parts) < 2 or every not in ("w", "m"):
            return None
        if gw.today_local() > last + timedelta(days=grace_days):
            return None
        return {"plan": plan, "parts": int(parts), "every": "week" if every == "w" else "month",
                "until": last, "token": token}
    except Exception:
        return None


def wa_suffix(url):
    """A member link as one value for a WhatsApp link button (which can only add to the end of ?pay=):
    ?pay=T&o=X -> T..o..X and ?pay=T&pp=X -> T..pp..X. split_pay() reads it back."""
    tail = str(url).split(f"?{PAY_PARAM}=", 1)[-1]
    return tail.replace(f"&{OFFER_PARAM}=", "..o..").replace(f"&{PARTS_PARAM}=", "..pp..")


def split_pay(value, offer=None, parts=None):
    """(member token, offer token, parts token) from ?pay=, whether written long-hand or as one value."""
    bits = str(value or "").split("..")
    token, extra = bits[0], dict(zip(bits[1::2], bits[2::2]))
    return token, offer or extra.get("o"), parts or extra.get("pp")


def plan_price(m, plan):
    """The member's usual price for a plan: their monthly fee times the plan's months."""
    return round(float(m.get("monthly_fee") or 0) * gw.PLAN_MONTHS[gw.plan_name(plan)], 2)


def _offer_used(sc, gym_id, member_id, ref):
    try:
        rows = (sc.table("payments").select("note").eq("gym_id", gym_id).eq("member_id", member_id)
                .ilike("note", f"%offer {ref}%").limit(1).execute().data or [])
        return bool(rows)
    except Exception:
        return False


def parse_token(token):
    mid, _, sig = str(token or "").partition(".")
    return mid if mid and sig and hmac.compare_digest(sig, _sign(mid)) else None


_MEMO = {}            # key -> (time, gyms): one read serves a whole page, not one per member card
_MEMO_TTL = 30


def _load(sc, key):
    hit = _MEMO.get(key)
    if hit and time.time() - hit[0] < _MEMO_TTL:
        return dict(hit[1])
    try:
        rows = sc.table("platform_settings").select("value").eq("key", key).limit(1).execute().data
        gyms = dict((rows[0]["value"] or {}).get("gyms") or {}) if rows else {}
    except Exception:
        return {}
    _MEMO[key] = (time.time(), gyms)
    return dict(gyms)


def _save(sc, key, gyms):
    _MEMO.pop(key, None)
    sc.table("platform_settings").upsert({"key": key, "value": {"gyms": gyms},
                                          "updated_at": datetime.now(timezone.utc).isoformat()},
                                         on_conflict="key").execute()


def gym_account(sc, gym_id):
    return _load(sc, SUB_KEY).get(str(gym_id)) if sc and gym_id else None


def with_member_link(pay, gym_id, member_id, sc=None):
    """The gym's payment details plus this member's own pay link, when the gym takes payments online."""
    pay = dict(pay or {})
    try:
        if member_id and gym_account(sc or _service(), gym_id):
            pay["member_pay_url"] = pay_url(member_id)
    except Exception:
        pass
    return pay


# ------------------------------------------------------------------ the gym connects its bank account
@st.cache_data(ttl=86400, show_spinner=False)
def banks():
    r = _paystack("GET", "/bank", params={"country": "nigeria", "perPage": 200})
    return sorted([(b["name"], b["code"]) for b in r.get("data") or [] if b.get("active", True) and b.get("code")],
                  key=lambda x: x[0].lower())


def resolve(account, bank_code):
    r = _paystack("GET", "/bank/resolve", params={"account_number": account, "bank_code": bank_code})
    return (r.get("data") or {}).get("account_name") if r.get("status") else None


def connect(sc, gym_id, business_name, bank_name, bank_code, account, account_name):
    """Create (or update) the gym's Paystack subaccount. Returns (ok, message)."""
    current = gym_account(sc, gym_id)
    body = {"business_name": business_name[:100], "settlement_bank": bank_code, "account_number": account,
            "percentage_charge": 0, "description": f"GymPulse AI gym {gym_id}"}
    if current and current.get("subaccount"):
        r = _paystack("PUT", f"/subaccount/{current['subaccount']}", json=body)
    else:
        r = _paystack("POST", "/subaccount", json=body)
    if not r.get("status"):
        return False, r.get("message") or "Paystack didn't accept those details."
    code = (r.get("data") or {}).get("subaccount_code") or (current or {}).get("subaccount")
    gyms = _load(sc, SUB_KEY)
    gyms[str(gym_id)] = {"subaccount": code, "bank": bank_name, "bank_code": bank_code,
                         "account_last4": account[-4:], "account_name": account_name,
                         "since": (current or {}).get("since") or gw.today_local().isoformat()}
    _save(sc, SUB_KEY, gyms)
    return True, f"Online payments are on. Members' payments go to {account_name} ({bank_name}, ending {account[-4:]})."


def disconnect(sc, gym_id):
    gyms = _load(sc, SUB_KEY)
    gyms.pop(str(gym_id), None)
    _save(sc, SUB_KEY, gyms)


def render_setup(supabase, gym_id, business_name):
    """Grow -> Collect renewals: switch on online payments (card, transfer, USSD) through GymPulse."""
    sc = _service()
    import gympulse_billing as gbill
    if not (sc and gbill.paystack_key()):
        return
    acc = gym_account(sc, gym_id)
    
    with st.expander("Paystack settlement account" + (" · connected" if acc else ""),
                     icon=":material/credit_card:", expanded=False):
        st.caption("Connect the gym's settlement account. Paystack sends member payments directly to this account.")
        
        # The gym's settlement account is stored as a Paystack subaccount.
        st.markdown("### Settlement bank account")
        
        # Fetch standard options from your Paystack banks look-up function
        try:
            options = banks()
        except Exception:
            options = []
            
        if not options:
            st.info("Paystack's bank list isn't available right now. Please try again in a minute.")
            return
            
        names = [n for n, _ in options]
        codes = dict(options)
        
        # Render clean fields for the gym operator to input parameters
        c1, c2 = st.columns(2)
        bank = c1.selectbox("Settlement Bank", names, index=names.index(acc["bank"]) if acc and acc.get("bank") in names else None,
                            placeholder="Choose your bank", key="mp_bank")
        account = c2.text_input("Account Number", max_chars=10, value=acc.get("account_number", "") if acc else "", placeholder="10 digits", key="mp_acct")
        
        # --- END OF NEW SETTINGS BLOCK ---

        if acc:
            st.success(f"On. Payments go to {acc.get('account_name')} ({acc.get('bank')}, ending "
                       f"{acc.get('account_last4')}).", icon=":material/check_circle:")

        go = st.button("Check account and switch on" if not acc else "Change account", type="primary", key="mp_go")
        if go:
            digits = "".join(ch for ch in account if ch.isdigit())
            if not bank or len(digits) != 10:
                st.error("Choose your bank and enter the 10-digit account number.")
                return
            name = resolve(digits, codes[bank])
            if not name:
                st.error("Paystack couldn't find that account. Check the bank and the number.")
                return
            st.session_state["mp_pending"] = (bank, codes[bank], digits, name)
            
        pend = st.session_state.get("mp_pending")
        if pend:
            st.info(f"Paystack says this account belongs to **{pend[3]}**. Is that your business account?")
            a, b = st.columns(2)
            if a.button("Yes, use this account", type="primary", key="mp_yes", use_container_width=True):
                ok, msg = connect(sc, gym_id, business_name, *pend)
                st.session_state.pop("mp_pending", None)
                (st.success if ok else st.error)(msg)
                if ok:
                    st.rerun()
            if b.button("No, change it", key="mp_no", use_container_width=True):
                st.session_state.pop("mp_pending", None)
                st.rerun()
                
        if acc and st.button("Switch online payments off", type="tertiary", key="mp_off"):
            disconnect(sc, gym_id)
            st.rerun()



# ------------------------------------------------------------------ a member pays
def _member(sc, member_id, offer_token=None, choice=None):
    rows = sc.table("members").select("id, gym_id, full_name, email, phone, whatsapp_opt_out, membership_end, archived") \
        .eq("id", member_id).limit(1).execute().data or []
    if not rows:
        return None, None
    m = rows[0]
    act = sc.table("member_activity").select("membership_type, monthly_fee").eq("member_id", member_id) \
        .limit(1).execute().data or []
    m.update(act[0] if act else {})
    plan = gw.plan_name(m.get("membership_type"))
    amount = round(float(m.get("monthly_fee") or 0) * gw.PLAN_MONTHS[plan], 2)
    try:                                                   # a "discount to stay" the member accepted
        import gympulse_saveoffer as gso
        offer = gso.pending(sc, member_id)
    except Exception:
        offer = None
    if offer and amount > 0:
        m["_offer"] = offer
        amount = round(max(0.0, amount - float(offer.get("discount") or 0)), 2)
    try:                                                   # paying in parts: the next part, not the whole plan
        import gympulse_parts as gpp
        part = gpp.active_plan(sc, member_id)
    except Exception:
        part = None
    if part:
        m["_part"] = part
        plan, amount = gw.plan_name(part["plan"]), gpp.next_amount(part)
        m.pop("_offer", None)
    deal = parse_offer(member_id, offer_token) if offer_token else None
    if deal and not part:                                  # an offer from the gym's newsletter
        if deal["ended"] or _offer_used(sc, m["gym_id"], member_id, deal["ref"]):
            m["_deal_off"] = deal
        else:                                              # the plan they picked, else their own, else the first
            pick = next(p for p in (choice, plan, *deal["plans"]) if p in deal["plans"])
            m["_deal"] = deal
            m.pop("_offer", None)
            plan, amount = pick, deal["plans"][pick][0]
    return m, (plan, amount)


def family_due(sc, m, days=14):
    """Members this person pays for whose plan ends within `days` days (or has ended): [(member, plan, amount)]."""
    try:
        import gympulse_parts as gpp
        deps = gpp.dependants(sc, m["id"])
    except Exception:
        return []
    out, limit = [], gw.today_local() + timedelta(days=days)
    for d in deps:
        if d.get("archived"):
            continue
        end = date.fromisoformat(str(d["membership_end"])[:10]) if d.get("membership_end") else None
        if end is not None and end > limit:
            continue
        dm, (dplan, damount) = _member(sc, d["id"])
        if dm and damount > 0 and not dm.get("_part"):
            out.append((dm, dplan, damount))
    return out


def _gym_name(sc, gym_id):
    rows = sc.table("gyms").select("business_name").eq("id", gym_id).limit(1).execute().data or []
    return gw._text(rows[0].get("business_name") if rows else "", "your gym")


def _cards(sc, gym_id):
    return _load(sc, CARDS_KEY).get(str(gym_id)) or {}


def _set_card(sc, gym_id, member_id, card):
    gyms = _load(sc, CARDS_KEY)
    gym = dict(gyms.get(str(gym_id)) or {})
    if card is None:
        gym.pop(str(member_id), None)
    else:
        gym[str(member_id)] = card
    gyms[str(gym_id)] = gym
    _save(sc, CARDS_KEY, gyms)


def _email_for(m, typed=""):
    e = gw._text(typed or m.get("email")).strip()
    return e if "@" in e and "." in e.split("@")[-1] else f"m{str(m['id']).replace('-', '')[:12]}@members.usegympulseai.com"


def start(sc, m, plan, amount, email, auto_renew, also=None):
    """Open a Paystack payment for this member's renewal (plus the family members in `also`, each renewed with it).
    Returns (url or None, message)."""
    acc = gym_account(sc, m["gym_id"])
    if not acc:
        return None, "This gym doesn't take online payments yet. Please pay at the front desk."
    ref = f"gm-{str(m['id'])[:8]}-{uuid.uuid4().hex[:12]}"
    r = _paystack("POST", "/transaction/initialize", json={
        "email": email, "amount": int(round(amount * 100)), "currency": "NGN", "reference": ref,
        "subaccount": acc["subaccount"], "bearer": "subaccount",
        "callback_url": f"{gw.APP_URL}/?{DONE_PARAM}=1",
        "metadata": {"source": "gympulse_member", "gym_id": m["gym_id"], "member_id": m["id"], "plan": plan,
                     "auto_renew": bool(auto_renew), "email": email, "also": list(also or []),
                     "part_plan": (m.get("_part") or {}).get("id"),
                     "offer": (m.get("_deal") or {}).get("token"),
                     "parts": (m.get("_parts_offer") or {}).get("token")}})
    if not r.get("status"):
        return None, "We couldn't open the payment page. Please try again in a minute."
    return (r.get("data") or {}).get("authorization_url"), ""


def apply(reference, sc=None):
    """Check a member payment with Paystack and renew the member. Safe to call many times.
    Returns (ok, message, details dict)."""
    import gympulse_revenue as grev
    sc = sc or _service()
    r = _paystack("GET", f"/transaction/verify/{url_quote(str(reference), safe='')}")
    d = r.get("data") or {}
    if not r.get("status") or d.get("status") != "success":
        return False, "That payment hasn't gone through yet. If money left your account, it will show shortly.", {}
    md = d.get("metadata") or {}
    if isinstance(md, str):
        try:
            md = json.loads(md)
        except ValueError:
            md = {}
    if md.get("source") == "gympulse_balance" and md.get("member_id"):
        return _apply_balance(sc, d, md, reference)
    if md.get("source") == "gympulse_pt" and md.get("pt_plan"):
        return _apply_pt(sc, d, md, reference)
    if md.get("source") != "gympulse_member" or not md.get("member_id"):
        return False, "That payment isn't for a gym membership.", {}
    m, (plan, expected) = _member(sc, md["member_id"], md.get("offer"), md.get("plan"))
    if not m:
        return False, "We couldn't find that membership. The gym will confirm your payment.", {}
    po = parse_parts(md["member_id"], md.get("parts"), grace_days=1) if md.get("parts") else None
    if po and not m.get("_part"):                          # first part of a bring-back offer: start the plan
        total = plan_price(m, po["plan"])
        if total > 0 and (d.get("amount") or 0) / 100 + 0.5 >= round(total / po["parts"], 0):
            import gympulse_parts as gpp
            gpp.create(sc, m["gym_id"], m["id"], po["plan"], total, po["parts"], po["every"],
                       note="Bring-back offer: plan paid in parts", by="Member pay link")
            m, (plan, expected) = _member(sc, md["member_id"])
    if (m.get("_deal_off") and md.get("plan") in m["_deal_off"]["plans"]
            and (d.get("amount") or 0) / 100 + 0.5 < expected):
        # Paid at the offer price, but the offer ended (or was used) between opening the page and paying.
        deal = m["_deal_off"]
        if gw.today_local() <= deal["until"] + timedelta(days=1) and not _offer_used(sc, m["gym_id"], m["id"], deal["ref"]):
            m["_deal"], plan, expected = deal, md["plan"], deal["plans"][md["plan"]][0]
    paid = (d.get("amount") or 0) / 100
    family = []                                            # members this person paid for in the same payment
    for fid in md.get("also") or []:
        try:
            fm, (fplan, famount) = _member(sc, fid)
        except Exception:
            continue
        if fm and str(fm.get("gym_id")) == str(m["gym_id"]) and famount > 0:
            family.append((fm, fplan, famount))
    expected = expected + sum(a for _, _, a in family)
    try:
        end_now = date.fromisoformat(str(m.get("membership_end"))[:10]) if m.get("membership_end") else None
    except ValueError:
        end_now = None
    info = {"gym": _gym_name(sc, m["gym_id"]), "first": (gw._text(m.get("full_name")).split() or ["there"])[0]}
    if paid + 0.5 < expected:
        import gympulse_billing as gbill
        gbill._email_founder(f"Member payment to check: {reference}",
                             f"A member paid NGN {paid:,.0f} for a {plan} plan that costs NGN {expected:,.0f} "
                             f"(gym {m['gym_id']}, member {m['id']}). Not applied automatically.")
        return False, "We've received your payment and the gym will confirm it shortly.", info
    # Payment history is required for a safe, auditable renewal. Do not
    # extend a membership if the payments table/migration is unavailable.
    if not grev.payments_ready(sc, m["gym_id"]):
        import gympulse_billing as gbill
        gbill._email_founder(f"Member renewal needs attention: {reference}",
                             f"Verified Paystack payment for member {m['id']} at gym {m['gym_id']}, "
                             "but the payments table is unavailable. Renewal was not applied.")
        return False, "Payment received. The gym is confirming the renewal; please try again shortly.", info
    # Claim only after Paystack status, member, plan and amount have been validated.
    try:
        sc.table("billing_events").insert({"gym_id": m["gym_id"], "kind": "paystack",
                                           "ref": f"member:{reference}"}).execute()
    except Exception:
        # A previous attempt is complete only if its matching payment row exists.
        # A billing_events marker alone is not proof that all renewal writes finished.
        try:
            prior_payments = (sc.table("payments").select("note,covers_until")
                              .eq("gym_id", m["gym_id"]).eq("member_id", m["id"])
                              .eq("method", "Paystack (online)")
                              .order("created_at", desc=True).limit(25).execute().data or [])
        except Exception:
            prior_payments = []
        prior = next((p for p in prior_payments if str(reference) in str(p.get("note") or "")), None)
        if prior:
            try:
                info["until"] = date.fromisoformat(str(prior.get("covers_until"))[:10])
            except (TypeError, ValueError):
                info["until"] = end_now
            return True, "Payment received. Your membership is renewed.", info
        import gympulse_billing as gbill
        gbill._email_founder(f"Member renewal needs reconciliation: {reference}",
                             f"A Paystack renewal marker exists for member {m['id']} at gym {m['gym_id']}, "
                             "but no matching payment-history row was found. Check the member's renewal date "
                             "and payment record before applying it again.")
        return False, "Payment received. The gym is confirming your renewal. Please contact the front desk if it does not update.", info
    today = gw.today_local()
    start_day = end_now if end_now and end_now >= today else today
    own_paid = paid - sum(a for _, _, a in family)
    if m.get("_part"):                                     # paying in parts: this part only
        import gympulse_parts as gpp
        info["until"] = gpp.pay_part(sc, m["gym_id"], m["_part"], m.get("full_name") or "Member", own_paid,
                                     "Paystack (online)", current_end=end_now,
                                     note=f"Paid online, Paystack {reference}.")
    else:
        saved_message = grev.record_payment(
            sc, m["gym_id"], m["id"], m.get("full_name") or "Member", own_paid, plan, start_day,
            method="Paystack (online)", current_end=end_now, act=True,
            note=f"Paid online, Paystack {reference}"
                 + (f" ({int(m['_offer']['percent'])}% discount to stay)" if m.get("_offer") else "")
                 + (f" (offer {m['_deal']['ref']})" if m.get("_deal") else ""))
        if "Payment history could not be saved" in saved_message:
            import gympulse_billing as gbill
            gbill._email_founder(f"Member renewal needs reconciliation: {reference}", saved_message)
            return False, "Payment received, but the renewal record needs the gym's attention. Please contact the front desk.", info
    for fm, fplan, famount in family:                     # the family renewed in the same payment
        fend = date.fromisoformat(str(fm["membership_end"])[:10]) if fm.get("membership_end") else None
        fstart = fend if fend and fend >= today else today
        family_saved = grev.record_payment(
            sc, fm["gym_id"], fm["id"], fm.get("full_name") or "Member", famount, fplan, fstart,
            method="Paystack (online)", current_end=fend, act=True,
            note=f"Paid online by {gw._text(m.get('full_name'), 'their payer')}, Paystack {reference}")
        if "Payment history could not be saved" in family_saved:
            import gympulse_billing as gbill
            gbill._email_founder(f"Family renewal needs reconciliation: {reference}", family_saved)
            return False, "Payment received, but one family renewal needs the gym's attention. Please contact the front desk.", info
    if m.get("_offer"):
        try:
            import gympulse_saveoffer as gso
            gso.mark_used(sc, m["_offer"]["id"], reference)    # the discount is used once
        except Exception:
            pass
    if not m.get("_part"):
        info["until"] = start_day + timedelta(days=gw.PLAN_DAYS[plan])
    if family:
        info["family"] = [gw._text(fm.get("full_name")) for fm, _, _ in family]
    auth = d.get("authorization") or {}
    if md.get("auto_renew") and auth.get("reusable") and auth.get("authorization_code"):
        _set_card(sc, m["gym_id"], m["id"], {"auth": auth["authorization_code"], "email": md.get("email") or
                                             (d.get("customer") or {}).get("email"), "last4": auth.get("last4"),
                                             "brand": gw._text(auth.get("card_type")).strip().title(),
                                             "exp": f"{auth.get('exp_month')}/{auth.get('exp_year')}", "on": True,
                                             "since": today.isoformat()})
        info["auto"] = True
        try:
            sc.table("renewal_preferences").upsert({
                "member_id": m["id"], "gym_id": m["gym_id"], "automatic_enabled": True,
                "consent_at": datetime.now(timezone.utc).isoformat(), "consent_source": "Paystack checkout",
                "authorization_last4": auth.get("last4"),
                "authorization_brand": gw._text(auth.get("card_type")).strip().title(),
                "next_renewal_date": info.get("until").isoformat() if info.get("until") else None,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }, on_conflict="member_id").execute()
        except Exception:
            pass
    try:
        current_card = _cards(sc, m["gym_id"]).get(str(m["id"])) or {}
        sc.table("renewal_preferences").upsert({
            "member_id": m["id"], "gym_id": m["gym_id"],
            "automatic_enabled": bool(current_card.get("on") and current_card.get("auth")),
            "next_renewal_date": info.get("until").isoformat() if info.get("until") else None,
            "authorization_last4": current_card.get("last4"),
            "authorization_brand": current_card.get("brand"),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }, on_conflict="member_id").execute()
    except Exception:
        pass
    send_receipt(sc, m, paid, plan, info.get("until"), quiet=bool(md.get("renewal_date") and m.get("_part")))
    return True, f"Payment received. Your membership is active until {info['until']:%d %B %Y}.", info


def send_receipt(sc, m, paid, plan, until, quiet=False):
    """Queue a payment confirmation through Smart Communications. quiet: a part taken automatically from a
    saved card, so the receipt goes by email when there is one, not as a WhatsApp every week."""
    gym = _gym_name(sc, m["gym_id"])
    first = (gw._text(m.get("full_name")).split() or ["there"])[0]
    body = (f"Hi {first}, {gym} has received your payment of NGN {float(paid):,.0f} "
            f"for your {gw.plan_phrase(plan)} plan. Your membership now runs to {until:%-d %B %Y}.")
    import gympulse_communications as comms
    key = comms.idempotency_key("payment-receipt", m["id"], until.isoformat() if until else "", paid)
    try:
        import gympulse_whatsapp as gwa
        digits = gwa.to_digits(m.get("phone"))
        if gwa.ready() and digits and until and not m.get("whatsapp_opt_out") and not (quiet and "@" in gw._text(m.get("email"))):
            comms.queue_whatsapp_template(
                sc, m["gym_id"], m, "gp_payment_receipt",
                [first, gym, f"₦{float(paid):,.0f}", f"your {gw.plan_phrase(plan)} plan", f"{until:%-d %B %Y}"],
                category="operational", purpose="Payment receipt", key=key)
            return
    except Exception:
        pass
    if gw._text(m.get("email")):
        try:
            comms.queue_email(sc, m["gym_id"], m, "Your GymPulse membership payment receipt", body,
                              category="operational", purpose="Payment receipt", key=key)
        except Exception:
            pass


# ------------------------------------------------------------------ paying off a balance owed (counter QR)
def start_balance(sc, m, amount):
    """Open a Paystack payment towards what this member owes. Returns (url or None, message)."""
    acc = gym_account(sc, m["gym_id"])
    if not acc:
        return None, "This gym doesn't take online payments yet. Please pay at the front desk."
    ref = f"gb-{str(m['id'])[:8]}-{uuid.uuid4().hex[:12]}"
    r = _paystack("POST", "/transaction/initialize", json={
        "email": _email_for(m), "amount": int(round(float(amount) * 100)), "currency": "NGN", "reference": ref,
        "subaccount": acc["subaccount"], "bearer": "subaccount",
        "callback_url": f"{gw.APP_URL}/?{DONE_PARAM}=1",
        "metadata": {"source": "gympulse_balance", "gym_id": m["gym_id"], "member_id": m["id"]}})
    if not r.get("status"):
        return None, "We couldn't open the payment page. Please try again in a minute."
    return (r.get("data") or {}).get("authorization_url"), ""


def start_pt(sc, m, p):
    """Open a Paystack payment for the next part of a PT package. Returns (url or None, message)."""
    import gympulse_parts as gpp
    acc = gym_account(sc, m["gym_id"])
    if not acc:
        return None, "This gym doesn't take online payments yet. Please pay at the front desk."
    ref = f"gp-{str(m['id'])[:8]}-{uuid.uuid4().hex[:12]}"
    r = _paystack("POST", "/transaction/initialize", json={
        "email": _email_for(m), "amount": int(round(gpp.next_amount(p) * 100)), "currency": "NGN", "reference": ref,
        "subaccount": acc["subaccount"], "bearer": "subaccount",
        "callback_url": f"{gw.APP_URL}/?{DONE_PARAM}=1",
        "metadata": {"source": "gympulse_pt", "gym_id": m["gym_id"], "member_id": m["id"], "pt_plan": p["id"]}})
    if not r.get("status"):
        return None, "We couldn't open the payment page. Please try again in a minute."
    return (r.get("data") or {}).get("authorization_url"), ""


def _apply_pt(sc, d, md, reference):
    """A verified PT part payment: unlock the next sessions (once)."""
    import gympulse_parts as gpp
    rows = sc.table("payment_plans").select("*").eq("id", md.get("pt_plan") or "").limit(1).execute().data or []
    if not rows:
        return False, "We couldn't find that PT package. The gym will confirm your payment.", {}
    p = rows[0]
    info = {"gym": _gym_name(sc, p["gym_id"]), "first": "there"}
    paid = (d.get("amount") or 0) / 100
    expected = gpp.next_amount(p)
    # Validate the package and amount before claiming the reference. An invalid
    # or underpaid transaction must remain eligible for manual reconciliation.
    if p.get("status") != "active" or paid <= 0 or paid + 0.5 < expected:
        import gympulse_billing as gbill
        gbill._email_founder(f"PT payment to check: {reference}",
                             f"A member paid NGN {paid:,.0f} towards PT package {p['id']} "
                             f"(expected NGN {expected:,.0f}, gym {p['gym_id']}). Not applied automatically.")
        return False, "We've received your payment and the gym will confirm it shortly.", info
    try:
        sc.table("billing_events").insert({"gym_id": p["gym_id"], "kind": "paystack",
                                           "ref": f"pt:{reference}"}).execute()
    except Exception:
        return True, "Payment received. Your next sessions are unlocked.", info       # already applied
    now = gpp.pay_pt_part(sc, p["gym_id"], p, paid, "Paystack (online)", note=f"Paid online, Paystack {reference}.")
    return True, f"Payment received. {now} of {p['sessions']} sessions are now paid for.", info


def _apply_balance(sc, d, md, reference):
    """A verified balance payment: take it off what the member owes and save the payment (once)."""
    rows = sc.table("members").select("id, gym_id, full_name, balance_owed").eq("id", md["member_id"]) \
        .limit(1).execute().data or []
    if not rows:
        return False, "We couldn't find that member. The gym will confirm your payment.", {}
    m = rows[0]
    info = {"gym": _gym_name(sc, m["gym_id"]), "first": (gw._text(m.get("full_name")).split() or ["there"])[0]}
    try:
        sc.table("billing_events").insert({"gym_id": m["gym_id"], "kind": "paystack",
                                           "ref": f"balance:{reference}"}).execute()
    except Exception:
        return True, "Payment received. It has been taken off your balance.", info     # already applied
    paid = (d.get("amount") or 0) / 100
    left = round(max(0.0, float(m.get("balance_owed") or 0) - paid), 2)
    sc.table("members").update({"balance_owed": left}).eq("id", m["id"]).execute()
    try:
        sc.table("payments").insert({"gym_id": m["gym_id"], "member_id": m["id"], "amount": float(paid),
                                     "paid_on": gw.today_local().isoformat(), "kind": "other",
                                     "method": "Paystack (online)", "note": "Balance payment"}).execute()
    except Exception:
        pass
    return True, ("Payment received. Your balance is fully paid." if left == 0
                  else f"Payment received. You still owe ₦{left:,.0f}."), info


# ------------------------------------------------------------------ automatic card renewals (daily job)
def charge_due(sc, dry_run=False, log=print, today=None):
    """Charge explicitly authorised reusable cards on the membership end date.
    Up to three distinct attempts are allowed; a processing/ambiguous attempt is
    never blindly repeated. The unique reference is persisted before Paystack is called.
    Returns (charged, failed)."""
    today = today or gw.today_local()
    accounts = _load(sc, SUB_KEY)
    charged = failed = 0
    for gym_id, cards in _load(sc, CARDS_KEY).items():
        acc = accounts.get(gym_id)
        if not acc:
            continue
        for member_id, card in (cards or {}).items():
            if not card.get("on") or not card.get("auth"):
                continue
            try:
                m, price = _member(sc, member_id)
                if not m or not price:
                    continue
                plan, amount = price
            except Exception:
                continue
            if m.get("archived") or amount <= 0 or not m.get("membership_end"):
                continue
            end = date.fromisoformat(str(m["membership_end"])[:10])
            # Do not charge early. The worker may catch up after downtime, but
            # only within the defined three-day recovery window.
            if not (0 <= (today - end).days <= AUTO_CHARGE_GRACE):
                continue
            # Preserve the legacy one-charge marker during rollout. An old
            # worker may already have initiated a charge before this migration.
            legacy_key = f"auto:{member_id}:{end.isoformat()}"
            try:
                legacy = (sc.table("billing_events").select("ref").eq("ref", legacy_key)
                          .limit(1).execute().data or [])
                if legacy:
                    continue
            except Exception:
                pass
            try:
                rows = (sc.table("renewal_attempts").select("*").eq("member_id", member_id)
                        .eq("renewal_date", end.isoformat()).order("attempt_number", desc=True).execute().data or [])
            except Exception as error:
                log(f"    renewal tracking unavailable for {member_id}: {error}")
                failed += 1
                continue
            if any(x.get("status") in ("succeeded", "processing", "needs_review") for x in rows):
                continue
            # Never make more than one attempt for the same member in one
            # local calendar day, even if the workflow is manually rerun.
            if any(str(x.get("created_at") or "")[:10] == today.isoformat() for x in rows):
                continue
            attempt_no = max([int(x.get("attempt_number") or 0) for x in rows] or [0]) + 1
            if attempt_no > 3:
                continue
            ref = f"ga-{str(member_id).replace('-', '')[:8]}-{end:%y%m%d}-{attempt_no}"
            log(f"  {m.get('full_name')}: NGN {amount:,.0f} by authorised card, attempt {attempt_no}/3"
                + (" (dry run)" if dry_run else ""))
            if dry_run:
                continue
            try:
                sc.table("renewal_attempts").insert({
                    "gym_id": gym_id, "member_id": member_id, "renewal_date": end.isoformat(),
                    "attempt_number": attempt_no, "amount": float(amount), "currency": "NGN",
                    "paystack_reference": ref, "status": "processing",
                }).execute()
            except Exception:
                # A concurrent worker or previous invocation already claimed it.
                continue
            try:
                r = _paystack("POST", "/transaction/charge_authorization", json={
                    "email": card.get("email") or _email_for(m), "amount": int(round(amount * 100)),
                    "authorization_code": card["auth"], "reference": ref, "subaccount": acc["subaccount"],
                    "bearer": "subaccount",
                    "metadata": {"source": "gympulse_member", "gym_id": gym_id, "member_id": member_id,
                                 "plan": plan, "auto_renew": True, "email": card.get("email"),
                                 "renewal_date": end.isoformat(), "attempt": attempt_no}})
                data = r.get("data") or {}
                if r.get("status") and data.get("status") == "success":
                    ok, msg, _ = apply(ref, sc)
                    status = "succeeded" if ok else "needs_review"
                    sc.table("renewal_attempts").update({"status": status, "gateway_message": msg,
                        "updated_at": datetime.now(timezone.utc).isoformat()}).eq("paystack_reference", ref).execute()
                    charged += int(bool(ok))
                    failed += int(not ok)
                    log(f"    {msg}")
                elif data.get("status") in ("pending", "processing"):
                    # Keep processing: do not issue a second charge while Paystack
                    # may still complete the first one. The webhook will settle it.
                    log("    Paystack is still processing; waiting for webhook confirmation.")
                else:
                    reason = data.get("gateway_response") or r.get("message") or "Payment declined"
                    sc.table("renewal_attempts").update({"status": "failed", "gateway_message": str(reason)[:500],
                        "updated_at": datetime.now(timezone.utc).isoformat()}).eq("paystack_reference", ref).execute()
                    failed += 1
                    _notify_renewal_failure(sc, m, reason)
                    log(f"    card charge failed: {reason}")
            except Exception as error:
                # Ambiguous network errors remain processing until verified by
                # Paystack/webhook; never risk a duplicate debit.
                log(f"    charge result uncertain for {ref}; awaiting webhook/reconciliation: {error}")
    return charged, failed


def _notify_renewal_failure(sc, member, reason):
    """Queue a failed-renewal notice, preferring the approved WhatsApp utility template."""
    detail = str(reason)[:120]
    first = (gw._text(member.get("full_name")).split() or ["there"])[0]
    link = pay_url(member["id"])
    body = (f"Hi {first}, we couldn't complete your automatic membership renewal ({detail}). "
            f"No renewal has been applied. Please renew manually here: {link}")
    import gympulse_communications as comms
    day = datetime.now(timezone.utc).date().isoformat()
    key = comms.idempotency_key("renewal-payment-failed", member["id"], day)
    try:
        import gympulse_whatsapp as gwa
        number = gwa.to_digits(member.get("phone"))
        if number and gwa.ready() and not member.get("whatsapp_opt_out"):
            comms.queue_whatsapp_template(sc, member["gym_id"], member, "gp_renewal_payment_failed",
                                          [first, detail, link], category="operational",
                                          purpose="Automatic renewal payment failed", key=key)
            return
    except Exception:
        pass
    if gw._text(member.get("email")):
        try:
            comms.queue_email(sc, member["gym_id"], member,
                              "Action needed: your membership renewal failed", body,
                              category="operational", purpose="Automatic renewal payment failed", key=key)
        except Exception:
            pass


# ------------------------------------------------------------------ public pages
OFFER_CSS = """
.mp-offer { padding: 34px 0 22px; margin-bottom: 18px; border-bottom: 1px solid #1F2737; }
.mp-logo img { display: block; max-height: 64px; max-width: 240px; object-fit: contain; }
.mp-logo.tile { display: inline-block; background: #FFFFFF; border-radius: 10px; padding: 10px 14px; }
.mp-gym { font-size: 22px; font-weight: 700; color: #E6EAF0; }
.mp-head { margin-top: 26px; font-size: 32px; line-height: 1.12; font-weight: 600; letter-spacing: -0.6px;
           color: #E6EAF0; }
.mp-by { margin-top: 8px; color: #93A1B8; font-size: 15.5px; }
"""


def offer_header(sc, gym_id, gym, plan, deal):
    """The top of an offer payment page: the gym's logo (or name), the plan and the saving, and who it's from."""
    logo, tile = "", False
    try:
        import gympulse_portal as gpo
        import gympulse_campaigns as gcamp
        logo = gw._text((gpo._gym_brand(sc, gym_id) or {}).get("logo_url"))
        tile = bool(logo) and gcamp.logo_tone(logo) == "dark"
    except Exception:
        logo = ""
    mark = (f'<div class="mp-logo{" tile" if tile else ""}"><img src="{gw._esc(logo)}" alt="{gw._esc(gym)}"></div>'
            if logo else f'<div class="mp-gym">{gw._esc(gym)}</div>')
    now, was = deal["plans"][plan]
    head = f"{plan} membership" + (f", ₦{was - now:,.0f} off" if was > now else f" for ₦{now:,.0f}")
    return (f'<div class="mp-offer">{mark}<div class="mp-head">{gw._esc(head)}</div>'
            f'<div class="mp-by">By {gw._esc(gym)}. Offer ends {deal["until"]:%-d %B %Y}.</div></div>')


def render_pay(token, offer=None, parts=None):
    """usegympulseai.com/?pay=<token>[&o=<offer>]: a member's renewal, paid online."""
    import gympulse_booking as gb
    sc = _service()
    mid = parse_token(token)
    m, price = _member(sc, mid, offer) if (sc and mid) else (None, None)
    deal = (m or {}).get("_deal")
    if deal:                                               # an offer: the gym's own page, not ours
        gw._md(f"<style>{gb.PAGE_CSS}{OFFER_CSS}</style>")
    else:
        gb._header()
    col = gw.center("memberpay", 560)
    with col:
        if not m or m.get("archived"):
            st.error("This payment link isn't valid. Please ask your gym for a new one.")
            return
        plan, amount = price
        gym = _gym_name(sc, m["gym_id"])
        first = (gw._text(m.get("full_name")).split() or ["there"])[0]
        acc = gym_account(sc, m["gym_id"])
        po = parse_parts(m["id"], parts) if (parts and not m.get("_part") and not deal) else None
        if po and plan_price(m, po["plan"]) > 0:
            import gympulse_parts as gpp
            total = plan_price(m, po["plan"])
            plan, amount = po["plan"], round(total / po["parts"], 0)
            m["_parts_offer"] = po
            m.pop("_offer", None)
            covers = gpp.part_days({"plan": po["plan"], "parts": po["parts"], "days_each": 1}, 1)
            gw._md(f'<div class="bk-title">Your {gw.plan_phrase(plan)} plan, in parts</div>'
                   f'<div class="bk-sub">Hi {gw._esc(first)}. Pay ₦{amount:,.0f} '
                   f'{"a week" if po["every"] == "week" else "a month"} instead of ₦{total:,.0f} at once, '
                   f'in {po["parts"]} parts. Each part covers the days it pays for: this first part covers '
                   f'{covers} days.</div>')
        elif deal:
            shown = st.session_state.get("mp_deal_plan", plan)
            shown = shown if shown in deal["plans"] else plan
            gw._md(offer_header(sc, m["gym_id"], gym, shown, deal))
        else:
            gw._md(f'<div class="bk-title">Renew at {gw._esc(gym)}</div>'
                   f'<div class="bk-sub">Hi {gw._esc(first)}. Your {gw.plan_phrase(plan)} membership'
                   + (f" ends on {date.fromisoformat(str(m['membership_end'])[:10]):%A %d %B}"
                      if m.get("membership_end") else "") + ".</div>")
        if not acc or amount <= 0:
            st.info("Online payment isn't set up for this gym yet. Please renew at the front desk.")
            return
        card = _cards(sc, m["gym_id"]).get(str(m["id"]))
        if card and card.get("on"):
            st.success(f"Automatic renewal is on with your {card.get('brand') or 'card'}"
                       + (f" ending {card.get('last4')}" if card.get("last4") else "") + ". "
                       "We'll charge it on your renewal date.", icon=":material/autorenew:")
            if st.button("Stop automatic renewal", key="mp_stop"):
                _set_card(sc, m["gym_id"], m["id"], {**card, "on": False})
                try:
                    sc.table("renewal_preferences").upsert({
                        "member_id": m["id"], "gym_id": m["gym_id"], "automatic_enabled": False,
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                    }, on_conflict="member_id").execute()
                except Exception:
                    pass
                st.success("Automatic renewal is off. Nothing will be charged.")
                return
        if deal and len(deal["plans"]) > 1:
            names = list(deal["plans"])
            plan = st.radio("Choose your plan", names, index=names.index(plan), key="mp_deal_plan",
                            format_func=lambda p: f"{p}: ₦{deal['plans'][p][0]:,.0f}"
                            + (f", save ₦{deal['plans'][p][1] - deal['plans'][p][0]:,.0f}"
                               if deal["plans"][p][1] > deal["plans"][p][0] else ""))
            amount = deal["plans"][plan][0]
        part = m.get("_part")
        fam = family_due(sc, m)
        chosen = []
        if fam:
            st.markdown("**You also pay for**")
            for fm, fplan, famount in fam:
                if st.checkbox(f"{gw._text(fm.get('full_name'))}: ₦{famount:,.0f} ({gw.plan_phrase(fplan)})",
                               value=True, key=f"mp_fam_{fm['id']}"):
                    chosen.append((fm, famount))
        total = amount + sum(a for _, a in chosen)
        gw._md(f'<div style="font-size:30px;font-weight:700;margin:10px 0 4px">₦{total:,.0f}</div>'
               f'<div class="bk-small">'
               + (f"Part {int(part['paid_parts']) + 1} of {part['parts']} of your {gw.plan_phrase(plan)} plan"
                  if part else f"Part 1 of {m['_parts_offer']['parts']} of your {gw.plan_phrase(plan)} plan"
                  if m.get("_parts_offer") else f"{gw.plan_phrase(plan).capitalize()} plan")
               + (f", plus {len(chosen)} family member{'s' if len(chosen) != 1 else ''}" if chosen else "")
               + f", paid to {gw._esc(gym)}</div>")
        if deal:
            usual = deal["plans"][plan][1]
            st.caption(f"Offer price from {gw._esc(gym)}, until {deal['until']:%-d %B %Y}."
                       + (f" Usually ₦{usual:,.0f}, so you save ₦{usual - amount:,.0f}." if usual > amount else ""))
        elif m.get("_deal_off"):
            st.caption((f"The offer in your email ended on {m['_deal_off']['until']:%-d %B %Y}"
                        if m["_deal_off"]["ended"] else "You've already used the offer in your email")
                       + ". This is your usual price.")
        if m.get("_offer"):
            st.caption(f"Includes your {int(m['_offer']['percent'])}% discount for staying "
                       f"(₦{float(m['_offer']['discount']):,.0f} off).")
        with st.form("mp_form", border=False):
            email = st.text_input("Email for your receipt", value=gw._text(m.get("email")),
                                  placeholder="you@example.com")
            in_parts = bool(m.get("_part") or m.get("_parts_offer"))
            auto = st.checkbox("Pay each part automatically with this card on its due day (you can stop it any time)"
                               if in_parts else
                               "Renew automatically with this card each time (you can stop it any time)",
                               value=in_parts,
                               help="Only for card payments. Your card details stay with Paystack; GymPulse never "
                                    "sees them." + (" With this on, you get no reminders: each part is paid on "
                                                    "its day and you get a receipt." if in_parts else ""))
            go = st.form_submit_button(f"Pay ₦{total:,.0f}", type="primary", use_container_width=True)
        st.caption("Card, bank transfer or USSD, secured by Paystack. The money goes straight to your gym.")
        if go:
            url, msg = start(sc, m, plan, total, _email_for(m, email), auto, also=[fm["id"] for fm, _ in chosen])
            if not url:
                st.error(msg)
                return
            st.link_button("Continue to secure payment", url, type="primary", use_container_width=True)
            st.markdown(f'<meta http-equiv="refresh" content="0; url={url}">', unsafe_allow_html=True)
        if direct_debit_on() and not (card and card.get("on")):
            _render_mandate(sc, m, token)


# ------------------------------------------------------------------ bank direct debit (Paystack, Nigeria)
DD_PARAM = "dd_done"


def direct_debit_on():
    """Switched on (PAYSTACK_DIRECT_DEBIT=on on Render) once Paystack has enabled Direct Debit for the account."""
    import gympulse_followups as fu
    return fu._secret("PAYSTACK_DIRECT_DEBIT").lower() in ("on", "1", "true", "yes")


def _render_mandate(sc, m, token):
    with st.expander("No card? Pay automatically from your bank account"):
        st.caption("Set up a direct debit once with your bank (through Paystack). Your renewal, or the next part of "
                   "your plan, is then paid from your account on its due date. You can stop it any time from this "
                   "link. Your bank details stay with Paystack; GymPulse never sees them.")
        email = st.text_input("Email", value=gw._text(m.get("email")), key="mp_dd_email",
                              placeholder="you@example.com")
        if st.button("Set up bank payments", key="mp_dd_go", use_container_width=True):
            r = _paystack("POST", "/customer/authorization/initialize", json={
                "email": _email_for(m, email), "channel": "direct_debit",
                "callback_url": f"{gw.APP_URL}/?{DD_PARAM}={token}"})
            url = (r.get("data") or {}).get("redirect_url") if r.get("status") else None
            if not url:
                st.error("Bank payments couldn't be set up right now. Please pay by card or transfer above.")
                return
            st.link_button("Continue to your bank", url, type="primary", use_container_width=True)
            st.markdown(f'<meta http-equiv="refresh" content="0; url={url}">', unsafe_allow_html=True)


def render_dd_done(params):
    """Paystack sends the member back after the mandate: save it like a card, so charge_due uses it."""
    import gympulse_booking as gb
    gb._header()
    col = gw.center("memberpay_dd", 560)
    with col:
        sc = _service()
        mid = parse_token(params.get(DD_PARAM))
        ref = params.get("reference") or params.get("trxref")
        if not (sc and mid and ref):
            st.error("We couldn't confirm your bank set-up. Please try again from your renewal link.")
            return
        m, _ = _member(sc, mid)
        r = _paystack("GET", f"/customer/authorization/verify/{url_quote(str(ref), safe='')}")
        d = r.get("data") or {}
        code = d.get("authorization_code")
        if not (r.get("status") and code and m):
            st.warning("Your bank hasn't confirmed yet. It can take a few minutes; open your renewal link again later.")
            return
        bank = gw._text(d.get("bank") or (d.get("authorization") or {}).get("bank"), "your bank")
        last4 = gw._text(d.get("last4") or str(d.get("account_number") or "")[-4:])
        _set_card(sc, m["gym_id"], m["id"], {"auth": code, "kind": "bank", "brand": bank, "last4": last4,
                                             "email": gw._text((d.get("customer") or {}).get("email")) or _email_for(m),
                                             "on": True, "active": bool(d.get("active", True)),
                                             "since": gw.today_local().isoformat()})
        try:
            sc.table("renewal_preferences").upsert({
                "member_id": m["id"], "gym_id": m["gym_id"], "automatic_enabled": True,
                "consent_at": datetime.now(timezone.utc).isoformat(), "consent_source": "Paystack bank mandate",
                "authorization_last4": last4, "authorization_brand": bank,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }, on_conflict="member_id").execute()
        except Exception:
            pass
        gw._md('<div class="bk-title">Bank payments are set up.</div>'
               f'<div class="bk-sub">Your {gw._esc(bank)} account' + (f" ending {gw._esc(last4)}" if last4 else "")
               + " will pay your renewal on its due date. You can stop it any time from your renewal link.</div>")


def render_done(params):
    """Paystack sends the member back here: confirm and show the result."""
    import gympulse_booking as gb
    gb._header()
    col = gw.center("memberpay_done", 560)
    with col:
        ref = params.get("reference") or params.get("trxref")
        if not ref:
            st.error("We couldn't find your payment. If money left your account, your gym will confirm it.")
            return
        ok, msg, info = apply(ref)
        if ok:
            gw._md(f'<div class="bk-title">Thank you, {gw._esc(info.get("first", ""))}.</div>'
                   f'<div class="bk-sub">{gw._esc(msg)}'
                   + (" Automatic renewal is on; you can stop it from the same link any time." if info.get("auto") else "")
                   + (f" Also renewed: {gw._esc(', '.join(info['family']))}." if info.get("family") else "")
                   + f' See you at {gw._esc(info.get("gym", "the gym"))}.</div>')
        else:
            st.info(msg)
