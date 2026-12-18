import unittest

import gympulse_campaigns as gcamp
import gympulse_newsletter as nl

P = {"muted": "#999", "text": "#fff", "line": "#222", "box": "#111"}


class OfferTests(unittest.TestCase):
    def test_one_plan_lines(self):
        lines = gcamp.offer_lines({"rows": [{"plan": "Quarterly", "now": 75000, "was": 90000}],
                                   "until": "31 December 2026"})
        self.assertEqual(lines, ["Quarterly: now ₦75,000, usually ₦90,000. You save ₦15,000",
                                 "Until 31 December 2026"])

    def test_three_plans_in_box(self):
        d = nl.design("", "Hi", "", [], "Lekki branch", "Ada", {
            "title": "Offer for {first}", "until": "5 January 2027",
            "rows": [{"plan": "Monthly", "now": 27000, "was": 30000},
                     {"plan": "Quarterly", "now": 75000, "was": 90000},
                     {"plan": "Yearly", "now": 280000, "was": 330000}]})
        self.assertEqual(d["offer"]["title"], "Offer for Ada")
        html = gcamp.newsletter_offer(d, P, "#B7F34A")
        for bit in ("Monthly", "₦27,000", "Save ₦15,000", "₦330,000", "Save ₦50,000", "Until 5 January 2027"):
            self.assertIn(bit, html)

    def test_no_saving_when_price_not_lower(self):
        lines = gcamp.offer_lines({"rows": [{"plan": "Monthly", "now": 50000, "was": 50000}]})
        self.assertNotIn("save", " ".join(lines))

    def test_no_offer_without_rows(self):
        self.assertEqual(gcamp.offer_lines({"rows": []}), [])
        self.assertNotIn("offer", nl.design("", "Hi", "", [], "Gym", "Ada", {"rows": []}))

    def test_old_single_price_form_still_renders(self):
        html = gcamp.newsletter_offer({"offer": {"title": "Plan", "now": 45000, "was": 60000}}, P, "#B7F34A")
        self.assertIn("You save ₦15,000", html)

    def test_drafts_have_no_prices_or_real_names(self):
        options = nl.drafts("December", 2026, "Tolu")
        self.assertEqual(set(options), {"Monthly news", "Renewal offer", "Come back offer", "Season's greeting"})
        self.assertTrue(options["Come back offer"]["nl_offer"])
        self.assertEqual(options["Come back offer"]["nl_aud"], "away")
        self.assertNotIn("₦", str(options))


if __name__ == "__main__":
    unittest.main()
