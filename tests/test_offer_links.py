"""Newsletter offers: each member's own payment link carries the offer price, signed."""
import os
import unittest
from datetime import timedelta
from unittest.mock import patch

os.environ["GYMPULSE_PAYMENT_LINK_SECRET"] = "test-secret"

import gympulse_memberpay as gmp
import gympulse_workspaces as gw


class Q:
    def __init__(self, rows):
        self.rows = rows

    def select(self, *_):
        return self

    def eq(self, k, v):
        self.rows = [r for r in self.rows if str(r.get(k)) == str(v)]
        return self

    def ilike(self, k, pattern):
        needle = pattern.strip("%").lower()
        self.rows = [r for r in self.rows if needle in str(r.get(k, "")).lower()]
        return self

    def limit(self, _):
        return self

    def execute(self):
        return type("R", (), {"data": list(self.rows)})()


class DB:
    def __init__(self, payments=None):
        self.data = {
            "members": [{"id": "m1", "gym_id": "g1", "full_name": "Ada Obi", "email": "ada@mail.ng",
                         "membership_end": "2026-12-30", "archived": False}],
            "member_activity": [{"member_id": "m1", "membership_type": "Monthly", "monthly_fee": 30000}],
            "payments": payments or []}

    def table(self, name):
        return Q(self.data.get(name, []))


class OfferLinkTests(unittest.TestCase):
    def setUp(self):
        self.last = gw.today_local() + timedelta(days=10)
        self.tok = gmp.offer_token("m1", "Quarterly", 75000, self.last, "abc123")

    def test_round_trip(self):
        o = gmp.parse_offer("m1", self.tok)
        self.assertEqual((o["plan"], o["amount"], o["until"], o["ended"]), ("Quarterly", 75000, self.last, False))
        self.assertIn("&o=", gmp.offer_url("m1", "Quarterly", 75000, self.last, "abc123"))

    def test_edited_price_or_other_member_is_refused(self):
        self.assertIsNone(gmp.parse_offer("m1", self.tok.replace(".75000.", ".1000.")))
        self.assertIsNone(gmp.parse_offer("m2", self.tok))
        self.assertIsNone(gmp.parse_offer("m1", "rubbish"))

    def test_two_word_plan(self):
        tok = gmp.offer_token("m1", "6 months", 150000, self.last, "x")
        self.assertEqual(gmp.parse_offer("m1", tok)["plan"], "6 months")

    def test_member_price_uses_offer(self):
        m, (plan, amount) = gmp._member(DB(), "m1", self.tok)
        self.assertEqual((plan, amount), ("Quarterly", 75000))
        self.assertIn("_deal", m)

    def test_without_offer_normal_price(self):
        m, (plan, amount) = gmp._member(DB(), "m1")
        self.assertEqual((plan, amount), ("Monthly", 30000))

    def test_ended_offer_is_normal_price(self):
        tok = gmp.offer_token("m1", "Quarterly", 75000, gw.today_local() - timedelta(days=1), "abc123")
        m, (plan, amount) = gmp._member(DB(), "m1", tok)
        self.assertEqual((plan, amount), ("Monthly", 30000))
        self.assertTrue(m["_deal_off"]["ended"])

    def test_used_offer_is_normal_price(self):
        db = DB(payments=[{"gym_id": "g1", "member_id": "m1", "note": "Paid online, Paystack r1 (offer abc123)"}])
        m, (plan, amount) = gmp._member(db, "m1", self.tok)
        self.assertEqual(amount, 30000)
        self.assertIn("_deal_off", m)

    def test_payment_check_accepts_offer_price(self):
        db = DB()
        verified = {"status": True, "data": {"status": "success", "amount": 7500000, "metadata": {
            "source": "gympulse_member", "member_id": "m1", "plan": "Quarterly", "offer": self.tok}}}
        flagged = []
        with patch.object(gmp, "_paystack", lambda *a, **k: verified), \
                patch("gympulse_billing._email_founder", lambda subj, body: flagged.append(subj)), \
                patch("gympulse_revenue.payments_ready", lambda sc, g: False):
            gmp.apply("r1", sc=db)
        self.assertFalse(any("Member payment to check" in f for f in flagged))

    def test_edited_link_paying_less_is_flagged(self):
        verified = {"status": True, "data": {"status": "success", "amount": 100000, "metadata": {
            "source": "gympulse_member", "member_id": "m1", "plan": "Quarterly",
            "offer": self.tok.replace(".75000.", ".1000.")}}}
        flagged = []
        with patch.object(gmp, "_paystack", lambda *a, **k: verified), \
                patch("gympulse_billing._email_founder", lambda subj, body: flagged.append(subj)), \
                patch("gympulse_revenue.payments_ready", lambda sc, g: False):
            ok, _, _ = gmp.apply("r1", sc=DB())
        self.assertFalse(ok)
        self.assertTrue(any("Member payment to check" in f for f in flagged))


class NewsletterButtonTests(unittest.TestCase):
    def test_each_member_gets_own_link(self):
        import gympulse_newsletter as nl
        last = gw.today_local() + timedelta(days=5)
        offer = {"now": 75000, "plan": "Quarterly", "last_day": last}
        a = nl.member_button(("Renew now", "x"), offer, "m1", "camp-1")
        b = nl.member_button(("Renew now", "x"), offer, "m2", "camp-1")
        self.assertEqual(a[0], "Renew now")
        self.assertNotEqual(a[1], b[1])
        tok = a[1].split("&o=")[1]
        self.assertEqual(gmp.parse_offer("m1", tok)["amount"], 75000)


if __name__ == "__main__":
    unittest.main()
