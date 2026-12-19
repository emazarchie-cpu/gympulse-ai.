import unittest
from unittest.mock import Mock
import xml.etree.ElementTree as ET

from door_bridge.hikvision_remote_setup import callback_path, build_host_xml, configure_terminal


class HikvisionRemoteSetupTests(unittest.TestCase):
    def test_callback_path_is_stable_and_does_not_expose_device_key(self):
        key = "k" * 40
        cfg = {"gympulse_link": f"https://example.supabase.co/functions/v1/door-access?key={key}"}
        path = callback_path(cfg)
        self.assertEqual(path, callback_path(cfg))
        self.assertNotIn(key, path)
        self.assertTrue(path.startswith("/hikvision/events/"))

    def test_host_xml_configures_sync_access_events_without_picture_upload(self):
        current = (
            '<?xml version="1.0"?>'
            '<HttpHostNotificationList xmlns="http://www.isapi.org/ver20/XMLSchema" version="2.0" />'
        )
        updated = build_host_xml(current, "1", "192.168.1.10", 8099, "/hikvision/events/token")
        root = ET.fromstring(updated)
        ns = {"h": "http://www.isapi.org/ver20/XMLSchema"}
        host = root.find("h:HttpHostNotification", ns)
        self.assertEqual(host.findtext("h:url", namespaces=ns), "/hikvision/events/token")
        self.assertEqual(host.findtext("h:method", namespaces=ns), "POST")
        self.assertEqual(host.findtext("h:contentType", namespaces=ns), "multipart")
        self.assertEqual(host.findtext("h:pictureAttachEnabled", namespaces=ns), "false")
        self.assertEqual(host.findtext("h:checkResponseEnabled", namespaces=ns), "true")
        self.assertEqual(host.findtext("h:SubscribeEvent/h:eventMode", namespaces=ns), "list")
        self.assertEqual(
            host.findtext("h:SubscribeEvent/h:EventList/h:Event/h:type", namespaces=ns),
            "AccessControllerEvent",
        )

    def test_terminal_setup_checks_capabilities_and_enables_sync_face_remote_check(self):
        cfg = {
            "mode": "remote",
            "gympulse_link": "https://example.supabase.co/functions/v1/door-access?key=" + "k" * 40,
            "callback_host": "192.168.1.10",
            "listen_port": 8099,
        }
        term = {"ip": "192.168.1.64"}
        calls = []

        def fake_isapi(_term, method, path, payload=None, timeout=5):
            calls.append((method, path, payload))
            if path == "/ISAPI/AccessControl/capabilities?format=json":
                return 200, {"isSupportRemoteCheck": True, "isSupportAcsCfg": True}
            if path == "/ISAPI/AccessControl/AcsCfg/capabilities?format=json":
                return 200, {"AcsCfg": {
                    "remoteCheckVerifyMode": {"@opt": [2]},
                    "checkChannelType": {"@opt": ["ISAPIListen"]},
                    "remoteCheckWithISAPIListen": {"@opt": ["sync"]},
                }}
            if path == "/ISAPI/AccessControl/AcsCfg?format=json" and method == "GET":
                return 200, {"AcsCfg": {"existingSetting": "preserve"}}
            if path == "/ISAPI/AccessControl/AcsCfg?format=json" and method == "PUT":
                return 200, {"statusCode": 1}
            raise AssertionError(path)

        def fake_isapi_xml(_term, method, path, xml=None, timeout=5):
            calls.append((method, path, xml))
            if method == "GET":
                return 200, '<HttpHostNotificationList xmlns="http://www.isapi.org/ver20/XMLSchema" version="2.0" />'
            return 200, "<ResponseStatus><statusCode>1</statusCode></ResponseStatus>"

        logger = Mock()
        self.assertTrue(configure_terminal(term, cfg, fake_isapi, fake_isapi_xml, logger))
        paths = [c[1] for c in calls]
        host_put = paths.index("/ISAPI/Event/notification/httpHosts")
        acs_put = max(i for i, c in enumerate(calls) if c[0] == "PUT" and c[1] == "/ISAPI/AccessControl/AcsCfg?format=json")
        self.assertLess(host_put, acs_put)
        acs_write = calls[acs_put][2]
        acs = acs_write["AcsCfg"]
        self.assertTrue(acs["remoteCheckDoorEnabled"])
        self.assertEqual(acs["checkChannelType"], "ISAPIListen")
        self.assertEqual(acs["remoteCheckWithISAPIListen"], "sync")
        self.assertEqual(acs["remoteCheckVerifyMode"], 2)  # firmware listing only 2
        self.assertFalse(acs["offlineDevCheckOpenDoorEnabled"])
        self.assertEqual(acs["existingSetting"], "preserve")

    def test_face_or_card_mode_chosen_when_offered(self):
        cfg = {"mode": "remote", "callback_host": "192.168.1.10", "listen_port": 8099,
               "gympulse_link": "https://example.supabase.co/functions/v1/door-access?key=" + "k" * 40}
        writes = []

        def fake_isapi(_term, method, path, payload=None, timeout=5):
            if path == "/ISAPI/AccessControl/capabilities?format=json":
                return 200, {"isSupportRemoteCheck": True, "isSupportAcsCfg": True}
            if path == "/ISAPI/AccessControl/AcsCfg/capabilities?format=json":
                return 200, {"AcsCfg": {"remoteCheckVerifyMode": {"@opt": [1, 2, 3, 4, 5, 6, 7]}}}
            if method == "PUT":
                writes.append(payload)
            return 200, {"statusCode": 1} if method == "PUT" else {"AcsCfg": {}}

        def fake_isapi_xml(_term, method, path, xml=None, timeout=5):
            if method == "GET":
                return 200, '<HttpHostNotificationList xmlns="http://www.isapi.org/ver20/XMLSchema" version="2.0" />'
            return 200, "<ResponseStatus><statusCode>1</statusCode></ResponseStatus>"

        self.assertTrue(configure_terminal({"ip": "192.168.1.64"}, cfg, fake_isapi, fake_isapi_xml, Mock()))
        self.assertEqual(writes[-1]["AcsCfg"]["remoteCheckVerifyMode"], 6)   # face or card, per the ISAPI guide

    def test_existing_non_gympulse_listener_is_not_overwritten(self):
        cfg = {
            "mode": "remote",
            "gympulse_link": "https://example.supabase.co/functions/v1/door-access?key=" + "k" * 40,
            "callback_host": "192.168.1.10",
            "listen_port": 8099,
        }
        calls = []
        def fake_isapi(_term, method, path, payload=None, timeout=5):
            calls.append((method, path))
            if path == "/ISAPI/AccessControl/capabilities?format=json":
                return 200, {"isSupportRemoteCheck": True, "isSupportAcsCfg": True}
            if path == "/ISAPI/AccessControl/AcsCfg/capabilities?format=json":
                return 200, {"AcsCfg": {
                    "remoteCheckVerifyMode": {"@opt": [2]},
                    "checkChannelType": {"@opt": ["ISAPIListen"]},
                    "remoteCheckWithISAPIListen": {"@opt": ["sync"]},
                }}
            if path == "/ISAPI/AccessControl/AcsCfg?format=json":
                return 200, {"AcsCfg": {}}
            raise AssertionError(path)
        def fake_isapi_xml(_term, method, path, xml=None, timeout=5):
            calls.append((method, path))
            if method == "GET":
                return 200, ('<HttpHostNotificationList xmlns="http://www.isapi.org/ver20/XMLSchema">'
                             '<HttpHostNotification><id>1</id><url>/another/platform</url></HttpHostNotification>'
                             '</HttpHostNotificationList>')
            return 200, ""
        self.assertFalse(configure_terminal({"ip": "192.168.1.64"}, cfg, fake_isapi, fake_isapi_xml, Mock()))
        self.assertNotIn(("PUT", "/ISAPI/AccessControl/AcsCfg?format=json"), calls)
        self.assertNotIn(("PUT", "/ISAPI/Event/notification/httpHosts"), calls)

    def test_existing_hosts_are_preserved_when_appending(self):
        current = (
            '<HttpHostNotificationList xmlns="http://www.isapi.org/ver20/XMLSchema" version="2.0">'
            '<HttpHostNotification><id>7</id><url>/other</url></HttpHostNotification>'
            '</HttpHostNotificationList>'
        )
        updated = build_host_xml(current, "8", "192.168.1.10", 8099, "/hikvision/events/token")
        root = ET.fromstring(updated)
        ns = {"h": "http://www.isapi.org/ver20/XMLSchema"}
        hosts = root.findall("h:HttpHostNotification", ns)
        self.assertEqual(len(hosts), 2)
        self.assertEqual(hosts[0].findtext("h:url", namespaces=ns), "/other")
        self.assertEqual(hosts[1].findtext("h:url", namespaces=ns), "/hikvision/events/token")


if __name__ == "__main__":
    unittest.main()
