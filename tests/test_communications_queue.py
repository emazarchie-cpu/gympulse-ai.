import unittest

import gympulse_communications as comms


class CommunicationsQueueTests(unittest.TestCase):
    def test_idempotency_key_is_stable_and_scoped(self):
        first = comms.idempotency_key("gym-a", "member-1", "renewal", "2026-12-10")
        again = comms.idempotency_key("gym-a", "member-1", "renewal", "2026-12-10")
        other = comms.idempotency_key("gym-b", "member-1", "renewal", "2026-12-10")
        self.assertEqual(first, again)
        self.assertNotEqual(first, other)
        self.assertEqual(len(first), 64)

    def test_retry_backoff_is_fast_and_bounded(self):
        self.assertEqual(comms.retry_delay_seconds(1), 30)
        self.assertEqual(comms.retry_delay_seconds(2), 60)
        self.assertEqual(comms.retry_delay_seconds(3), 120)
        self.assertEqual(comms.retry_delay_seconds(20), 1800)

    def test_queue_email_requires_member_id(self):
        with self.assertRaises(ValueError):
            comms.queue_email(None, "gym-1", {}, "Subject", "Body")

    def test_queue_sms_requires_member_id(self):
        with self.assertRaises(ValueError):
            comms.queue_sms(None, "gym-1", {}, "Body")


if __name__ == "__main__":
    unittest.main()
