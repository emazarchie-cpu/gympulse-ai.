import unittest
from unittest import mock

import gympulse_campaigns as campaigns
import gympulse_legal as gl
import gympulse_legal_notices as ln
from test_newsletter_batch import FakeSupabase


def gym(i, email, opt=False):
    return {"gym": {"id": f"g{i}"}, "name": f"Gym {i}", "owner": "Tolu Bello", "email": email,
            "profile": {"id": f"o{i}", "settings": {"news_opt_out": opt}}}


GYMS = [gym(1, "a@mail.ng"), gym(2, "b@mail.ng", opt=True), gym(3, "x@example.com")]


class LegalNoticeTests(unittest.TestCase):
    def setUp(self):
        self.db = FakeSupabase()
        self.batches = []
        self.fail = False

        def sender(payloads, idempotency_key=None):
            if self.fail:
                raise campaigns.EmailError("busy", 503)
            self.batches.append([p["to"][0] for p in payloads])
            return ["id"] * len(payloads)

        self.p = [mock.patch.object(campaigns, "send_batch", side_effect=sender),
                  mock.patch("gympulse_admin.audit")]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def run_(self, prints=None):
        return ln.run(self.db, log=lambda *_: None, gyms=GYMS)

    def change_terms(self):
        real = gl.read
        return mock.patch.object(gl, "read", side_effect=lambda k: real(k) + ("\nNew clause." if k == "terms" else ""))

    def test_first_run_records_baseline_and_sends_nothing(self):
        self.assertEqual(self.run_(), "baseline")
        self.assertEqual(self.batches, [])
        self.assertEqual(self.run_(), "unchanged")

    def test_change_without_summary_alerts_founder_only(self):
        self.run_()
        with self.change_terms(), mock.patch.object(gl, "LEGAL_CHANGES", {}):
            self.assertEqual(self.run_(), "needs_summary")
            self.assertEqual(self.batches, [["emmanuel@usegympulseai.com"]])
            self.run_()                       # the alert is sent once, not daily
        self.assertEqual(len(self.batches), 1)

    def test_change_with_summary_emails_every_owner_once(self):
        self.run_()
        entry = {gl.LEGAL_VERSION: {"effective": "2027-02-01", "summary": "- Logs kept 12 months."}}
        with self.change_terms(), mock.patch.object(gl, "LEGAL_CHANGES", entry):
            self.assertEqual(self.run_(), "sent")
            self.assertEqual(self.batches, [["a@mail.ng", "b@mail.ng"]])   # opted-out owners still told
            self.assertEqual(self.run_(), "unchanged")
        self.assertEqual(len(self.batches), 1)

    def test_failed_send_is_retried_next_run(self):
        self.run_()
        entry = {gl.LEGAL_VERSION: {"effective": "2027-02-01", "summary": "- Change."}}
        with self.change_terms(), mock.patch.object(gl, "LEGAL_CHANGES", entry):
            self.fail = True
            self.assertEqual(self.run_(), "partial")
            self.fail = False
            self.assertEqual(self.run_(), "sent")
        self.assertEqual(self.batches, [["a@mail.ng", "b@mail.ng"]])

    def test_notice_text(self):
        subject, _h, body = ln.notice({"effective": "2027-02-01", "summary": "- Logs kept 12 months."}, ["terms"])
        self.assertEqual(subject, "We're updating our Terms of Service")
        self.assertIn("1 February 2027", body)


if __name__ == "__main__":
    unittest.main()
