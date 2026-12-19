"""The gym newsletter goes only to members who joined it."""
import unittest
from unittest import mock

import gympulse_campaigns as campaigns
import gympulse_communications as comms
import gympulse_newsletter as nl
from tests.test_newsletter_batch import FakeSupabase, _gym, _members


class OptInTests(unittest.TestCase):
    def _queue(self, db, purpose):
        items = [{"member": m, "subject": "News", "body": "Hi,", "key": f"k{m['id']}",
                  "design": nl.design("", "Hi", "", [], "Gym")} for m in db.db["members"]]
        db.db["communication_campaigns"] = [{"id": "c1", "status": "scheduled"}]
        comms.queue_emails(db, "g1", items, category="marketing", purpose=purpose, campaign_id="c1",
                           scheduled_for=comms.now_utc() - comms.timedelta(minutes=1))

    def _run(self, db):
        with mock.patch.object(campaigns, "ready", return_value=True), \
             mock.patch.object(campaigns, "logo_tone", return_value="light"), \
             mock.patch.object(campaigns, "_post", side_effect=lambda p, body, key=None: {"data": [{"id": "x"}] * len(body)}):
            return comms.process_email_batch(db, logger=lambda *_: None)

    def test_newsletter_skips_members_who_have_not_joined(self):
        db = FakeSupabase()
        _gym(db)
        _members(db, 3)
        db.db["members"][0]["newsletter_at"] = "2026-12-01T09:00:00+00:00"
        self._queue(db, "Newsletter")
        totals = self._run(db)
        self.assertEqual(totals["sent"], 1)
        self.assertEqual(totals["skipped"], 2)
        reasons = {r.get("last_error") for r in db.db["communication_queue"] if r["status"] == "skipped"}
        self.assertTrue(all("hasn't joined the newsletter" in str(x) for x in reasons))
        self.assertTrue(comms.is_permanent("Member hasn't joined the newsletter."))

    def test_offer_ladder_style_emails_are_not_gated(self):
        db = FakeSupabase()
        _gym(db)
        _members(db, 2)
        self._queue(db, "Offer ladder")
        self.assertEqual(self._run(db)["sent"], 2)

    def test_footer_links(self):
        news = nl.design("", "Hi", "", [], "Gym")
        self.assertEqual(campaigns.news_footer({}, news, "t1")[0], "Leave the newsletter")
        self.assertEqual(campaigns.news_footer({}, {"style": "newsletter"}, "t1")[0], "Get our newsletter")
        self.assertIsNone(campaigns.news_footer({"newsletter_at": "x"}, {}, "t1"))
        self.assertIsNone(campaigns.news_footer({}, {}, None))
        msg = campaigns.build_member_email(campaigns.brand({}), {"email": "a@b.com", "full_name": "Ada"},
                                           "Hi", "Hello", unsub_token="tok")
        self.assertIn("/?news=tok", msg["html"])
        self.assertIn("Get our newsletter", msg["text"])


if __name__ == "__main__":
    unittest.main()
