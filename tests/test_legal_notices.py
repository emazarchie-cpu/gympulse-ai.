import unittest
from datetime import date
from unittest import mock

import gympulse_campaigns as campaigns
import gympulse_legal as gl
import gympulse_legal_notices as ln
from test_newsletter_batch import FakeSupabase


def gym(i, email, opt=False):
    return {"gym": {"id": f"g{i}"}, "name": f"Gym {i}", "owner": "Tolu Bello", "email": email,
            "profile": {"id": f"o{i}", "settings": {"news_opt_out": opt}}}


GYMS = [gym(1, "a@mail.ng"), gym(2, "b@mail.ng", opt=True), gym(3, "x@example.com")]
NOT_BANNED = lambda e: False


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

    def check(self):
        return ln.run(self.db, log=lambda *_: None)

    def press(self, gyms=GYMS, **kw):
        args = {"summary": "- Logs kept 12 months.", "effective": date(2027, 2, 1), "reviewed_by": "founder"}
        args.update(kw)
        return ln.send_notice(self.db, gyms, NOT_BANNED, log=lambda *_: None, **args)

    def change_terms(self):
        real = gl.read
        return mock.patch.object(gl, "read", side_effect=lambda k: real(k) + ("\nNew clause." if k == "terms" else ""))

    def test_first_run_records_baseline_and_sends_nothing(self):
        self.assertEqual(self.check(), "baseline")
        self.assertEqual(self.check(), "unchanged")
        self.assertEqual(self.batches, [])
        with self.assertRaises(ValueError):          # nothing to announce
            self.press()

    def test_daily_check_never_emails_owners_only_reminds_founder_once(self):
        self.check()
        with self.change_terms():
            self.assertEqual(self.check(), "waiting")
            self.assertEqual(self.check(), "waiting")
        self.assertEqual(self.batches, [["emmanuel@usegympulseai.com"]])

    def test_button_emails_every_owner_once(self):
        self.check()
        with self.change_terms():
            self.assertEqual(ln.status(self.db)["docs"], ["terms"])
            sent, failed, why = self.press()
            self.assertEqual((sent, failed), (2, 0))
            self.assertEqual(self.batches, [["a@mail.ng", "b@mail.ng"]])   # opted-out owners still told
            self.assertEqual(why, {"No usable email address": 1})
            self.assertEqual(ln.status(self.db)["docs"], [])                 # nothing left to send
            self.assertEqual(self.check(), "unchanged")
        record = ln.load(self.db)["sent"][gl.LEGAL_VERSION]
        self.assertEqual(record["reviewed_by"], "founder")

    def test_needs_summary_and_lawyer_review(self):
        self.check()
        with self.change_terms():
            with self.assertRaises(ValueError):
                self.press(summary=" ")
            with self.assertRaises(ValueError):
                self.press(reviewed_by="")
        self.assertEqual(self.batches, [])

    def test_large_send_goes_in_batches_of_100(self):
        self.check()
        many = [gym(i, f"o{i}@mail.ng") for i in range(1050)]
        with self.change_terms():
            sent, failed, _ = self.press(gyms=many)
        self.assertEqual((sent, failed), (1050, 0))
        self.assertEqual([len(b) for b in self.batches], [100] * 10 + [50])

    def test_pressing_again_after_failure_sends_only_the_rest(self):
        self.check()
        many = [gym(i, f"o{i}@mail.ng") for i in range(150)]
        calls = {"n": 0}

        def flaky(payloads, idempotency_key=None):
            calls["n"] += 1
            if calls["n"] == 2:
                raise campaigns.EmailError("busy", 503)
            self.batches.append([p["to"][0] for p in payloads])
            return ["id"] * len(payloads)

        with self.change_terms(), mock.patch.object(campaigns, "send_batch", side_effect=flaky):
            self.assertEqual(self.press(gyms=many)[:2], (100, 50))
            self.assertEqual(ln.status(self.db)["docs"], ["terms"])
            self.assertEqual(self.press(gyms=many)[:2], (50, 0))
        self.assertEqual(sum(len(b) for b in self.batches), 150)

    def test_notice_text(self):
        subject, _h, body = ln.notice("- Logs kept 12 months.", date(2027, 2, 1), ["terms"])
        self.assertEqual(subject, "We're updating our Terms of Service")
        self.assertIn("1 February 2027", body)


if __name__ == "__main__":
    unittest.main()
