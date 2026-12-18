import unittest
from datetime import date
from unittest import mock

import gympulse_campaigns as campaigns
import gympulse_owner_mail as om


def gym(i, email, owner="Tolu Bello", opt=False):
    return {"gym": {"id": f"g{i}"}, "name": f"Gym {i}", "owner": owner, "email": email,
            "profile": {"id": f"o{i}", "settings": {"news_opt_out": opt}}}


class OwnerMailTests(unittest.TestCase):
    def test_greeting_changes_after_christmas(self):
        self.assertIn("Christmas", om.draft("Season's greeting", today=date(2026, 12, 18))[0])
        self.assertIn("New Year", om.draft("Season's greeting", today=date(2026, 12, 29))[0])

    def test_legal_draft_names_documents_and_date(self):
        subject, _h, body = om.draft("Legal update", today=date(2026, 12, 18), docs=["terms", "privacy"],
                                     effective=date(2027, 1, 20), summary="- Logs kept 12 months.")
        self.assertEqual(subject, "We're updating our Terms of Service and Privacy Policy")
        self.assertIn("20 January 2027", body)
        self.assertIn("Logs kept 12 months", body)

    def test_recipients_respect_opt_out_except_legal(self):
        gyms = [gym(1, "a@mail.ng"), gym(2, "b@mail.ng", opt=True), gym(3, "x@example.com"),
                gym(4, "A@mail.ng"), gym(5, "c@mail.ng")]
        banned = lambda e: e["gym"]["id"] == "g5"
        to, why = om.recipients(gyms, "Product news", banned)
        self.assertEqual([e["gym"]["id"] for e in to], ["g1"])
        self.assertEqual(why["Asked not to get news"], 1)
        to, _ = om.recipients(gyms, "Legal update", banned)
        self.assertEqual([e["gym"]["id"] for e in to], ["g1", "g2"])

    def test_payload_is_personal_and_legal_has_no_unsubscribe(self):
        p = om.payload("Season's greeting", gym(1, "a@mail.ng"), "Merry Christmas, {first}", "Hi", "Hi {first} at {gym}")
        self.assertEqual(p["subject"], "Merry Christmas, Tolu")
        self.assertIn("Tolu at Gym 1", p["text"])
        self.assertIn("List-Unsubscribe", p["headers"])
        legal = om.payload("Legal update", gym(1, "a@mail.ng"), "S", "H", "B")
        self.assertNotIn("headers", legal)
        self.assertTrue(legal["from"].endswith("<legal@usegympulseai.com>"))
        self.assertEqual(legal["reply_to"], "hello@usegympulseai.com")      # legal@ is send-only
        self.assertIn("automated legal notice", legal["text"])
        self.assertNotIn("Legal update", om.KINDS)                          # never sent by hand

    def test_send_batches_of_100(self):
        gyms = [gym(i, f"o{i}@mail.ng") for i in range(230)]
        sizes = []
        with mock.patch.object(campaigns, "send_batch", side_effect=lambda ps, idempotency_key=None: sizes.append(len(ps))):
            sent, failed, _ = om.send(gyms, "Product news", "S", "H", "B", "b1")
        self.assertEqual(sizes, [100, 100, 30])
        self.assertEqual((len(sent), failed), (230, 0))


if __name__ == "__main__":
    unittest.main()
