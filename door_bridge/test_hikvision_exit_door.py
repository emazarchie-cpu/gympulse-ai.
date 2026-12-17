import unittest
from unittest import mock

from door_bridge import gympulse_hikvision_bridge as bridge


class HikvisionExitDoorTests(unittest.TestCase):
    """Exit terminals let everyone out: online or offline, with no membership check."""

    def setUp(self):
        bridge.CFG = {"when_offline": "deny", "offline_cache_max_age_hours": 96}
        bridge.SEEN.clear()

    def event(self, serial):
        return {"remoteCheck": "true", "serialNo": serial, "employeeNoString": "AB12CD34"}

    def test_exit_opens_offline_without_asking_gympulse(self):
        term = {"ip": "10.0.0.9", "door": "Exit door"}
        with mock.patch.object(bridge, "ask_gympulse") as ask, mock.patch.object(bridge, "queue_local"):
            response = bridge.handle(term, self.event(1))
        ask.assert_not_called()
        self.assertEqual(response["RemoteCheck"]["checkResult"], "success")

    def test_exit_opens_for_expired_member(self):
        term = {"ip": "10.0.0.9", "door": "Back exit"}
        with mock.patch.object(bridge, "ask_gympulse", return_value={"ok": True, "allow": False}):
            response = bridge.handle(term, self.event(2))
        self.assertEqual(response["RemoteCheck"]["checkResult"], "success")

    def test_entry_still_checks_membership(self):
        term = {"ip": "10.0.0.8", "door": "Main door"}
        with mock.patch.object(bridge, "ask_gympulse", return_value={"ok": True, "allow": False,
                                                                     "reason": "Membership expired"}):
            response = bridge.handle(term, self.event(3))
        self.assertEqual(response["RemoteCheck"]["checkResult"], "failed")


if __name__ == "__main__":
    unittest.main()
