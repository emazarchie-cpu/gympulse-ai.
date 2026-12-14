import unittest
import xml.etree.ElementTree as ET

from door_bridge.hikvision_remote_setup import callback_path, build_host_xml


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
