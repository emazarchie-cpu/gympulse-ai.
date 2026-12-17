import unittest
from datetime import datetime, timedelta, timezone

import gympulse_payment_health as gph

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


def row(status, minutes_ago, event="charge.success"):
    return {"event": event, "status": status,
            "received_at": (NOW - timedelta(minutes=minutes_ago)).isoformat()}


class PaymentHealthAttentionTests(unittest.TestCase):
    def test_fresh_processing_payment_is_not_flagged(self):
        self.assertFalse(gph._needs_attention(row("processing", 1), now=NOW))

    def test_stuck_processing_payment_is_flagged(self):
        self.assertTrue(gph._needs_attention(row("processing", 11), now=NOW))

    def test_failed_payment_is_flagged_at_once(self):
        self.assertTrue(gph._needs_attention(row("failed", 0), now=NOW))

    def test_processed_and_other_events_are_ignored(self):
        self.assertFalse(gph._needs_attention(row("processed", 60), now=NOW))
        self.assertFalse(gph._needs_attention(row("failed", 60, event="transfer.failed"), now=NOW))


if __name__ == "__main__":
    unittest.main()
