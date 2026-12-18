import unittest

import gympulse_campaigns as gcamp
import gympulse_newsletter as nl


class OfferTests(unittest.TestCase):
    def test_saving_and_lines(self):
        lines = gcamp.offer_lines({"title": "3-month membership", "was": 90000, "now": 75000,
                                   "until": "31 December 2026"})
        self.assertEqual(lines, ["3-month membership", "Now ₦75,000", "Usually ₦90,000",
                                 "You save ₦15,000", "Until 31 December 2026"])

    def test_no_saving_when_price_not_lower(self):
        lines = gcamp.offer_lines({"title": "Plan", "was": 50000, "now": 50000})
        self.assertNotIn("You save", " ".join(lines))

    def test_no_offer_without_price(self):
        self.assertEqual(gcamp.offer_lines({"title": "Plan", "was": 50000, "now": 0}), [])
        self.assertNotIn("offer", nl.design("", "Hi", "", [], "Gym", "Ada", {"now": 0}))

    def test_design_carries_offer_and_fills_names(self):
        d = nl.design("", "Hi", "", [], "Lekki branch", "Ada",
                      {"title": "Offer for {first}", "was": 60000, "now": 45000, "until": "5 January 2027"})
        self.assertEqual(d["offer"]["title"], "Offer for Ada")
        P = {"muted": "#999", "text": "#fff", "line": "#222", "box": "#111"}
        html = gcamp.newsletter_offer(d, P, "#B7F34A")
        for bit in ("₦45,000", "₦60,000", "You save ₦15,000", "Until 5 January 2027"):
            self.assertIn(bit, html)

    def test_drafts_have_no_prices_or_real_names(self):
        options = nl.drafts("December", 2026, "Tolu")
        self.assertEqual(set(options), {"Monthly news", "Renewal offer", "Season's greeting"})
        self.assertTrue(options["Renewal offer"]["nl_offer"])
        self.assertNotIn("₦", str(options))


if __name__ == "__main__":
    unittest.main()
