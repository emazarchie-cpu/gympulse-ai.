import time
import unittest
from datetime import datetime, timezone

from door_bridge import gympulse_hikvision_bridge as bridge


class HikvisionOfflineCacheTests(unittest.TestCase):
    def setUp(self):
        bridge.CFG = {"offline_cache_max_age_hours": 96}

    def cache(self, member, saved_at=None):
        return {
            "saved_at": time.time() if saved_at is None else saved_at,
            "members": [member],
        }

    def test_active_member_is_allowed_from_fresh_cache(self):
        member = {
            "code": "AB12CD34",
            "rule": "allow",
            "until": "2099-12-31",
            "scan_until": "2099-12-31",
            "scan_reason": "Membership active",
            "access": "any",
        }
        allowed, reason = bridge.cached_roster_decision("ab12cd34", "Main door", self.cache(member))
        self.assertTrue(allowed)
        self.assertIn("Membership active", reason)

    def test_suspended_or_stopped_member_is_denied(self):
        member = {
            "code": "AB12CD34",
            "rule": "stop",
            "until": None,
            "scan_until": None,
            "scan_reason": "Membership suspended",
            "access": "any",
        }
        allowed, reason = bridge.cached_roster_decision("AB12CD34", "Main door", self.cache(member))
        self.assertFalse(allowed)
        self.assertEqual(reason, "Membership suspended")

    def test_expired_membership_is_denied_using_current_lagos_date(self):
        yesterday = (datetime.now(timezone.utc).timestamp() + 3600 - 86400)
        expired = time.strftime("%Y-%m-%d", time.gmtime(yesterday))
        member = {
            "code": "AB12CD34",
            "rule": "allow",
            "until": expired,
            "scan_until": expired,
            "scan_reason": "Plan ended",
            "access": "any",
        }
        allowed, _ = bridge.cached_roster_decision("AB12CD34", "Main door", self.cache(member))
        self.assertFalse(allowed)

    def test_stale_or_missing_cache_is_denied(self):
        member = {"code": "AB12CD34", "scan_until": "2099-12-31", "access": "any"}
        stale = self.cache(member, saved_at=time.time() - 97 * 3600)
        allowed, reason = bridge.cached_roster_decision("AB12CD34", "Main door", stale)
        self.assertFalse(allowed)
        self.assertIn("stale", reason.lower())
        allowed, _ = bridge.cached_roster_decision("AB12CD34", "Main door", {"members": [member]})
        self.assertFalse(allowed)

    def test_cache_remains_usable_through_a_three_day_outage(self):
        member = {
            "code": "AB12CD34",
            "rule": "allow",
            "until": "2099-12-31",
            "scan_until": "2099-12-31",
            "scan_reason": "Membership active",
            "access": "any",
        }
        three_days_old = time.time() - 72 * 3600
        allowed, _ = bridge.cached_roster_decision(
            "AB12CD34", "Main door", self.cache(member, saved_at=three_days_old)
        )
        self.assertTrue(allowed)

    def test_acknowledged_events_are_retained_for_24_hours(self):
        now = time.time()
        events = [
            {"_bridge_id": "uploaded", "_synced_at": now - 23 * 3600},
            {"_bridge_id": "expired", "_synced_at": now - 25 * 3600},
            {"_bridge_id": "waiting"},
        ]
        retained = bridge.retain_pending_events(events, now=now)
        self.assertEqual([e["_bridge_id"] for e in retained], ["uploaded", "waiting"])

    def test_upload_acknowledgement_marks_events_without_deleting_them(self):
        events = [{"_bridge_id": "one"}, {"_bridge_id": "two"}]
        bridge.acknowledge_pending_events(events, {"one"}, synced_at=1234)
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["_synced_at"], 1234)
        self.assertNotIn("_synced_at", events[1])

    def test_unknown_member_is_denied(self):
        cache = self.cache({"code": "OTHER123", "scan_until": "2099-12-31", "access": "any"})
        allowed, _ = bridge.cached_roster_decision("AB12CD34", "Main door", cache)
        self.assertFalse(allowed)

    def test_plan_day_restriction_is_checked_locally(self):
        # 2026-12-19 is a Saturday in Lagos (UTC+1).
        saturday = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc).timestamp()
        member = {
            "code": "AB12CD34",
            "rule": "stop",  # plan restriction is excluded from scan_until and checked at entry time
            "until": None,
            "scan_until": "2099-12-31",
            "scan_reason": "Membership active",
            "access": "weekdays",
        }
        allowed, reason = bridge.cached_roster_decision(
            "AB12CD34", "Main door", self.cache(member, saved_at=saturday), now=saturday
        )
        self.assertFalse(allowed)
        self.assertIn("weekdays", reason.lower())


if __name__ == "__main__":
    unittest.main()
