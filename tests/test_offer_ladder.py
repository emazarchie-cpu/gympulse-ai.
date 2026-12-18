"""Bring-back offers: parts first, the same offer a few times, a discount only at the end."""
import os
import unittest
from datetime import timedelta
from unittest.mock import patch

os.environ["GYMPULSE_PAYMENT_LINK_SECRET"] = "test-secret"

import pandas as pd

import gympulse_ladder as gl
import gympulse_memberpay as gmp
import gympulse_workspaces as gw
from test_offer_links import DB

TODAY = gw.today_local()
C = {**gl.DEFAULTS, "on": True, "tries": 3, "gap_days": 7, "discount": 15, "discount_type": "percent"}


def member(**kw):
    r = {"id": "m1", "full_name": "Ada Obi", "email": "ada@mail.ng", "phone": "08031234567",
         "membership_type": "Yearly", "monthly_fee": 27500, "risk_category": "High",
         "membership_end": (TODAY - timedelta(days=20)).isoformat(), "renewal_due_days": -20,
         "days_since_last_visit": 40}
    r.update(kw)
    return r


class Updates:
    """Just enough of Supabase for settle(): records updates."""
    def __init__(self):
        self.calls = []

    def table(self, _):
        return self

    def update(self, change):
        self.calls.append(change)
        return self

    def eq(self, *_):
        return self

    def execute(self):
        return self


class PlanTests(unittest.TestCase):
    def test_split(self):
        self.assertEqual(gl.split("Monthly"), ("week", 4))
        self.assertEqual(gl.split("Quarterly"), ("month", 3))
        self.assertEqual(gl.split("Yearly"), ("month", 12))
        self.assertEqual(gl.split("Yearly", "week"), ("week", 52))
        self.assertIsNone(gl.split("Weekly"))

    def test_discount(self):
        self.assertEqual(gl.discounted(C, 330000), 280500)
        self.assertEqual(gl.discounted({**C, "discount_type": "amount", "discount": 50000}, 330000), 280000)
        self.assertIsNone(gl.discounted({**C, "discount": 0}, 330000))
        self.assertIsNone(gl.discounted({**C, "discount_type": "amount", "discount": 400000}, 330000))


class LadderTests(unittest.TestCase):
    def row(self, **kw):
        r = {"id": "r1", "member_id": "m1", "status": "active", "step": "parts", "tries": 1,
             "last_sent": (TODAY - timedelta(days=8)).isoformat(), "reason": "lapsed",
             "end_at_start": (TODAY - timedelta(days=20)).isoformat()}
        r.update(kw)
        return r

    def test_first_step_is_parts_on_own_plan(self):
        self.assertEqual(gl.next_step(member(), None, C, [], TODAY), ("parts", 1))

    def test_short_plan_gets_reminder(self):
        self.assertEqual(gl.next_step(member(membership_type="Weekly"), None, C, [], TODAY), ("reminder", 1))

    def test_waits_for_the_gap(self):
        row = self.row(last_sent=(TODAY - timedelta(days=3)).isoformat())
        self.assertIsNone(gl.next_step(member(), row, C, [row], TODAY))

    def test_parts_repeats_then_discount(self):
        self.assertEqual(gl.next_step(member(), self.row(tries=2), C, [], TODAY), ("parts", 3))
        self.assertEqual(gl.next_step(member(), self.row(tries=3), C, [], TODAY), ("discount", 1))

    def test_no_discount_twice_in_a_year(self):
        old = {"member_id": "m1", "discount_at": (TODAY - timedelta(days=100)).isoformat()}
        self.assertIsNone(gl.next_step(member(), self.row(tries=3), C, [old], TODAY))

    def test_no_discount_when_gym_sets_none(self):
        self.assertIsNone(gl.next_step(member(), self.row(tries=3), {**C, "discount": 0}, [], TODAY))

    def test_who_is_due(self):
        roster = pd.DataFrame([member(),
                               member(id="m2", membership_end=(TODAY + timedelta(days=60)).isoformat(),
                                      renewal_due_days=60),
                               member(id="m3", membership_end=(TODAY + timedelta(days=5)).isoformat(),
                                      renewal_due_days=5, risk_category="High"),
                               member(id="m4")])
        got = {r["id"]: why for r, _, why, _ in gl.due(roster, [], C, TODAY, in_parts={"m4"})}
        self.assertEqual(got, {"m1": "lapsed", "m3": "at_risk"})

    def test_finished_ladder_not_restarted_soon(self):
        roster = pd.DataFrame([member()])
        done = [self.row(status="ended", updated_at=(TODAY - timedelta(days=10)).isoformat())]
        self.assertEqual(gl.due(roster, done, C, TODAY), [])

    def test_settle_won_when_paid(self):
        row = self.row()
        roster = pd.DataFrame([member(membership_end=(TODAY + timedelta(days=30)).isoformat())])
        gl.settle(Updates(), roster, [row], C, TODAY)
        self.assertEqual((row["status"], row["won_step"]), ("won", "parts 1"))

    def test_settle_back_when_visited(self):
        row = self.row()
        gl.settle(Updates(), pd.DataFrame([member(days_since_last_visit=2)]), [row], C, TODAY)
        self.assertEqual(row["status"], "back")

    def test_settle_ended_after_discount(self):
        row = self.row(step="discount", tries=1)
        gl.settle(Updates(), pd.DataFrame([member()]), [row], C, TODAY)
        self.assertEqual(row["status"], "ended")


class MessageTests(unittest.TestCase):
    def test_parts_message_and_link(self):
        subject, body, button, design, wa = gl.message(member(), ("parts", 1), C, "Lekki Strength Club", TODAY)
        self.assertIn("12 parts of ₦27,500 a month", body)
        self.assertIn("₦330,000", body)
        self.assertEqual(button[0], "Start with ₦27,500")
        tok = button[1].split("&pp=")[1]
        self.assertEqual(gmp.parse_parts("m1", tok)["parts"], 12)
        self.assertIn(button[1], wa)

    def test_discount_message(self):
        subject, body, button, design, _ = gl.message(member(), ("discount", 1), C, "Gym", TODAY)
        self.assertIn("₦49,500 off", subject)
        tok = button[1].split("&o=")[1]
        self.assertEqual(gmp.parse_offer("m1", tok)["plans"]["Yearly"], (280500, 330000))

    def test_without_online_payments(self):
        _, body, button, _, _ = gl.message(member(), ("parts", 1), C, "Gym", TODAY, links=False)
        self.assertIsNone(button)
        self.assertIn("front desk", body)

    def test_every_plan_can_carry_a_discount_link(self):
        for plan in gw.PLANS:
            r = member(membership_type=plan)
            _, _, button, _, _ = gl.message(r, ("discount", 1), C, "Gym", TODAY)
            self.assertIsNotNone(gmp.parse_offer("m1", button[1].split("&o=")[1]), plan)


class PartsLinkTests(unittest.TestCase):
    def test_edited_or_expired_link_refused(self):
        url = gmp.parts_url("m1", "Yearly", 12, "month", TODAY + timedelta(days=7))
        tok = url.split("&pp=")[1]
        self.assertIsNone(gmp.parse_parts("m1", tok.replace(".12.", ".24.")))
        self.assertIsNone(gmp.parse_parts("m2", tok))
        old = gmp.parts_url("m1", "Yearly", 12, "month", TODAY - timedelta(days=1)).split("&pp=")[1]
        self.assertIsNone(gmp.parse_parts("m1", old))
        self.assertIsNotNone(gmp.parse_parts("m1", old, grace_days=1))

    def test_first_part_paid_starts_the_plan(self):
        db = DB()
        db.data["member_activity"][0].update(membership_type="Yearly", monthly_fee=27500)
        tok = gmp.parts_url("m1", "Yearly", 12, "month", TODAY + timedelta(days=7)).split("&pp=")[1]
        verified = {"status": True, "data": {"status": "success", "amount": 2750000, "metadata": {
            "source": "gympulse_member", "member_id": "m1", "plan": "Yearly", "parts": tok}}}
        made, flagged = [], []

        def create(sc, gym_id, mid, plan, total, parts, every, note="", by=""):
            made.append((plan, total, parts, every))
            row = {"id": "p1", "member_id": mid, "status": "active", "kind": "membership", "plan": plan,
                   "total": total, "parts": parts, "every": every, "part_amount": round(total / parts),
                   "days_each": 30, "paid_parts": 0, "next_due": TODAY.isoformat()}
            db.data.setdefault("payment_plans", []).append(row)
            return row

        with patch.object(gmp, "_paystack", lambda *a, **k: verified), \
                patch("gympulse_parts.create", create), \
                patch("gympulse_billing._email_founder", lambda subj, body: flagged.append(subj)), \
                patch("gympulse_revenue.payments_ready", lambda sc, g: False):
            gmp.apply("r1", sc=db)
        self.assertEqual(made, [("Yearly", 330000, 12, "month")])
        self.assertFalse(any("Member payment to check" in f for f in flagged))


if __name__ == "__main__":
    unittest.main()


class AutoTests(unittest.TestCase):
    def test_morning_run_sends_lapsed_not_at_risk(self):
        from test_newsletter_batch import FakeSupabase
        roster = pd.DataFrame([member(), member(id="m3", membership_end=(TODAY + timedelta(days=5)).isoformat(),
                                                renewal_due_days=5)])
        db = FakeSupabase()
        prof = {"business_name": "Gym", "settings": {"offer_ladder": {**C, "auto": True}}}
        queued = []
        with patch.object(gl, "headless_roster", lambda sc, g: roster), \
                patch.object(gl, "_links_ready", lambda sc, g: True), \
                patch.object(gl, "wa_ready", lambda *a, **k: False), \
                patch.object(gl, "send_email", lambda sc, g, items: queued.extend(items) or len(items)):
            n = gl.run_auto(db, "g1", prof)
        self.assertEqual(n, 1)
        self.assertEqual([i["member"]["id"] for i in queued], ["m1"])
        self.assertEqual(db.db["offer_ladder"][0]["tries"], 1)
        with patch.object(gl, "headless_roster", lambda sc, g: roster), \
                patch.object(gl, "_links_ready", lambda sc, g: True), \
                patch.object(gl, "wa_ready", lambda *a, **k: False), \
                patch.object(gl, "send_email", lambda sc, g, items: queued.extend(items) or len(items)):
            self.assertEqual(gl.run_auto(db, "g1", prof), 0)          # nothing again until the gap passes

    def test_off_unless_switched_on(self):
        self.assertEqual(gl.run_auto(None, "g1", {"settings": {"offer_ladder": {**C, "auto": False}}}), 0)

    def test_whatsapp_line_has_no_line_breaks(self):
        for step in (("parts", 1), ("reminder", 1), ("discount", 1)):
            self.assertNotIn("\n", gl.wa_line(member(), step, C, TODAY))
