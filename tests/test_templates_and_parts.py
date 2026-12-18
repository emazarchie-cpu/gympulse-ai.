"""WhatsApp templates Meta will accept, one-value WhatsApp links, and quiet reminders for parts."""
import os
import re
import unittest
from datetime import timedelta

os.environ["GYMPULSE_PAYMENT_LINK_SECRET"] = "test-secret"

import gympulse_memberpay as gmp
import gympulse_whatsapp as gwa
import gympulse_workspaces as gw

TODAY = gw.today_local()


class TemplateRules(unittest.TestCase):
    def test_body_never_starts_or_ends_with_a_variable(self):
        for name, t in gwa.TEMPLATES.items():
            body = t["body"].strip()
            self.assertFalse(body.startswith("{{"), name)
            self.assertFalse(re.search(r"\{\{\d+\}\}[.!?]?$", body), name)

    def test_variables_numbered_in_order_and_examples_match(self):
        for name, t in gwa.TEMPLATES.items():
            nums = [int(n) for n in re.findall(r"\{\{(\d+)\}\}", t["body"])]
            self.assertEqual(nums, list(range(1, len(nums) + 1)), name)
            self.assertEqual(len(t["example"]), len(nums), name)

    def test_link_button_examples_are_full_urls(self):
        for name, t in gwa.TEMPLATES.items():
            u = t.get("url_button")
            if u:
                self.assertTrue(u["example"].startswith(u["base"]), name)

    def test_new_templates_exist(self):
        self.assertEqual(gwa.TEMPLATES["gp_part_due"]["category"], "UTILITY")
        self.assertEqual(gwa.TEMPLATES["gp_bring_back_offer"]["category"], "MARKETING")
        d = gwa.template_definition("gp_bring_back_offer")
        self.assertEqual(d["components"][1]["buttons"][0]["url"], "https://usegympulseai.com/?pay={{1}}")


class OneValueLinks(unittest.TestCase):
    def test_offer_and_parts_survive_as_one_value(self):
        offer = gmp.offer_url("m1", {"Yearly": (280000, 330000), "6 months": (150000, 165000)},
                              TODAY + timedelta(days=7), "x")
        token, o, pp = gmp.split_pay(gmp.wa_suffix(offer))
        self.assertEqual(gmp.parse_token(token), "m1")
        self.assertEqual(gmp.parse_offer("m1", o)["plans"]["6 months"], (150000, 165000))
        self.assertIsNone(pp)
        parts = gmp.parts_url("m1", "6 months", 6, "month", TODAY + timedelta(days=7))
        token, o, pp = gmp.split_pay(gmp.wa_suffix(parts))
        self.assertEqual(gmp.parse_parts("m1", pp)["plan"], "6 months")

    def test_long_hand_still_works(self):
        self.assertEqual(gmp.split_pay("T.sig", "O", None), ("T.sig", "O", None))
        self.assertEqual(gmp.split_pay(gmp.wa_suffix(gmp.pay_url("m1"))), (gmp.pay_url("m1").split("=")[1], None, None))


class QuietParts(unittest.TestCase):
    def _due(self, end_in, parts=None, cards=()):
        import pandas as pd
        from unittest.mock import patch
        import gympulse_grow as gg
        import gympulse_loyalty as gl
        members = pd.DataFrame([{"id": "m1", "full_name": "Ada Obi", "email": "ada@mail.ng", "phone": "",
                                 "end": TODAY + timedelta(days=end_in), "membership_type": "Yearly",
                                 "monthly_fee": 27500}])
        prof = {"settings": {"automation": {"renewal": {"on": True, "days": 3}}}}
        with patch.object(gl, "_sent_refs", lambda sb, g: (set(), [])), \
                patch.object(gg, "_members", lambda sb, g: members), \
                patch.object(gg, "_checkins", lambda sb, g, d: pd.DataFrame(columns=["member_id", "day"])), \
                patch.object(gl, "parts_and_cards", lambda sb, g: (parts or {}, set(cards))), \
                patch.object(gl, "auto_cfg", lambda p: {k: {"on": k == "renewal", "days": 3, "lapsed": True,
                                                            "lapsed_days": 3} for k in gl.AUTO_KINDS}), \
                patch.object(gg, "renewal_email", lambda *a: ("Renew", "Body")):
            return [d for d in gl.due_messages(None, "g1", prof, TODAY) if d[0] == "renewal"]

    def test_normal_member_gets_advance_reminder(self):
        self.assertEqual(len(self._due(2)), 1)

    def test_parts_no_advance_reminder(self):
        part = {"m1": {"plan": "Yearly", "parts": 12, "paid_parts": 2, "part_amount": 27500, "total": 330000}}
        self.assertEqual(self._due(2, part), [])

    def test_parts_with_card_no_reminders_at_all(self):
        part = {"m1": {"plan": "Yearly", "parts": 12, "paid_parts": 2, "part_amount": 27500, "total": 330000}}
        self.assertEqual(self._due(-4, part, cards=("m1",)), [])

    def test_parts_follow_up_is_about_the_part(self):
        part = {"m1": {"plan": "Yearly", "parts": 12, "paid_parts": 2, "part_amount": 27500, "total": 330000}}
        got = self._due(-4, part)
        self.assertEqual(len(got), 1)
        self.assertIn("part 3", got[0][3])
        self.assertIn("₦27,500", got[0][4])


if __name__ == "__main__":
    unittest.main()
