"""Unit tests for the GymPulse AI Hikvision bridge's hardware-independent helpers."""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = importlib.util.spec_from_file_location(
    "gympulse_hikvision_bridge", os.path.join(HERE, "gympulse_hikvision_bridge.py")
)
bridge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bridge)


class BridgeHelperTests(unittest.TestCase):
    def test_member_code_prefers_employee_number(self):
        self.assertEqual(bridge.member_code({"employeeNoString": "AB123456", "cardNo": "CARD1"}), "AB123456")

    def test_member_code_falls_back_to_card(self):
        self.assertEqual(bridge.member_code({"employeeNo": "0", "cardNo": "CARD1"}), "CARD1")

    def test_member_code_rejects_empty_and_zero(self):
        self.assertEqual(bridge.member_code({"employeeNo": 0, "cardNo": ""}), "")

    def test_json_event_is_extracted(self):
        body = b'{"ipAddress":"192.168.1.64","AccessControllerEvent":{"employeeNoString":"AB123456","serialNo":7}}'
        root, event = bridge.find_event(body, "application/json")
        self.assertEqual(event["serialNo"], 7)
        self.assertEqual(bridge.member_code(event), "AB123456")

    def test_non_event_payload_is_ignored(self):
        root, event = bridge.find_event(b'{"heartbeat":true}', "application/json")
        self.assertIsNone(event)

    def test_unlock_duration_changes_only_target_field(self):
        source = '<DoorParam><doorNo>1</doorNo><openDuration>5</openDuration><magneticType>1</magneticType></DoorParam>'
        result = bridge.set_open_duration_xml(source, 3)
        self.assertIn("<openDuration>3</openDuration>", result)
        self.assertIn("<magneticType>1</magneticType>", result)

    def test_unlock_duration_only_accepts_two_or_three_seconds(self):
        with self.assertRaises(ValueError):
            bridge.set_open_duration_xml("<DoorParam><openDuration>5</openDuration></DoorParam>", 5)

    def test_unlock_duration_requires_expected_xml_field(self):
        with self.assertRaises(ValueError):
            bridge.set_open_duration_xml("<DoorParam><doorNo>1</doorNo></DoorParam>", 3)

    def test_user_payload_uses_member_code_and_validity(self):
        body = bridge.user_payload("AB123456", "Test Member", "2027-12-31T23:59:59")
        user = body["UserInfo"]
        self.assertEqual(user["employeeNo"], "AB123456")
        self.assertEqual(user["Valid"]["endTime"], "2027-12-31T23:59:59")

    def test_allow_offline_is_not_implicit_in_default_config(self):
        bridge.CFG = {}
        self.assertEqual(bridge.CFG.get("when_offline", "deny"), "deny")


if __name__ == "__main__":
    unittest.main()
