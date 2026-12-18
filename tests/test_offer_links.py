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
        self.prices = {"Monthly": (27000, 30000), "Quarterly": (75000, 90000), "Yearly": (280000, 330000)}
        self.tok = gmp.offer_token("m1", self.prices, self.last, "abc123")

    def test_round_trip(self):
        o = gmp.parse_offer("m1", self.tok)
        self.assertEqual(o["plans"]["Quarterly"], (75000, 90000))
        self.assertEqual((len(o["plans"]), o["until"], o["ended"]), (3, self.last, False))
        self.assertIn("&o=", gmp.offer_url("m1", self.prices, self.last, "abc123"))

    def test_edited_price_or_other_member_is_refused(self):
        self.assertIsNone(gmp.parse_offer("m1", self.tok.replace("q75000", "q1000")))
        self.assertIsNone(gmp.parse_offer("m2", self.tok))
        self.assertIsNone(gmp.parse_offer("m1", "rubbish"))

    def test_annual_counts_as_yearly(self):
        tok = gmp.offer_token("m1", {"Annual": (280000, 330000)}, self.last, "x")
        self.assertEqual(list(gmp.parse_offer("m1", tok)["plans"]), ["Yearly"])

    def test_member_gets_offer_on_own_plan(self):
        m, (plan, amount) = gmp._member(DB(), "m1", self.tok)
        self.assertEqual((plan, amount), ("Monthly", 27000))
        self.assertIn("_deal", m)

    def test_member_can_choose_another_plan(self):
        m, (plan, amount) = gmp._member(DB(), "m1", self.tok, "Quarterly")
        self.assertEqual((plan, amount), ("Quarterly", 75000))

    def test_own_plan_not_on_offer_uses_first_offer(self):
        tok = gmp.offer_token("m1", {"Quarterly": (75000, 90000)}, self.last, "abc123")
        m, (plan, amount) = gmp._member(DB(), "m1", tok)
        self.assertEqual((plan, amount), ("Quarterly", 75000))

    def test_without_offer_normal_price(self):
        m, (plan, amount) = gmp._member(DB(), "m1")
        self.assertEqual((plan, amount), ("Monthly", 30000))

    def test_ended_offer_is_normal_price(self):
        tok = gmp.offer_token("m1", self.prices, gw.today_local() - timedelta(days=1), "abc123")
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
            "offer": self.tok.replace("q75000", "q1000")}}}
        flagged = []
        with patch.object(gmp, "_paystack", lambda *a, **k: verified), \
                patch("gympulse_billing._email_founder", lambda subj, body: flagged.append(subj)), \
                patch("gympulse_revenue.payments_ready", lambda sc, g: False):
            ok, _, _ = gmp.apply("r1", sc=DB())
        self.assertFalse(ok)
        self.assertTrue(any("Member payment to check" in f for f in flagged))


class NewsletterButtonTests(unittest.TestCase):
    def setUp(self):
        import gympulse_newsletter as nl
        self.nl = nl
        self.offer = {"rows": [{"plan": "Monthly", "now": 27000, "was": 30000},
                               {"plan": "Quarterly", "now": 75000, "was": 90000}],
                      "last_day": gw.today_local() + timedelta(days=5), "until": "5 January 2027"}

    def test_label_shows_members_own_saving(self):
        monthly = {"id": "m1", "full_name": "Ada Obi", "membership_type": "Monthly"}
        quarterly = {"id": "m2", "full_name": "Chidi Eze", "membership_type": "Quarterly"}
        yearly = {"id": "m3", "full_name": "Funke Ade", "membership_type": "Annual"}
        b = ("Renew now and save {saving}", "x")
        self.assertEqual(self.nl.member_button(b, self.offer, monthly, "Gym")[0], "Renew now and save ₦3,000")
        self.assertEqual(self.nl.member_button(b, self.offer, quarterly, "Gym")[0], "Renew now and save ₦15,000")
        self.assertEqual(self.nl.member_button(b, self.offer, yearly, "Gym")[0], "Renew now and save ₦15,000")

    def test_no_saving_reads_cleanly(self):
        self.assertEqual(self.nl._fill("Renew now and save {saving}", "Ada", "Gym"), "Renew now")
        self.assertEqual(self.nl._fill("{first}, come back and save {saving}", "Ada", "Gym"), "Ada, come back")

    def test_each_member_gets_own_link(self):
        a = self.nl.member_button(("Renew now", "x"), self.offer, {"id": "m1", "full_name": "Ada"}, "Gym", "camp-1")
        b = self.nl.member_button(("Renew now", "x"), self.offer, {"id": "m2", "full_name": "Chidi"}, "Gym", "camp-1")
        self.assertNotEqual(a[1], b[1])
        tok = a[1].split("&o=")[1]
        self.assertEqual(gmp.parse_offer("m1", tok)["plans"]["Quarterly"], (75000, 90000))


if __name__ == "__main__":
    unittest.main()
