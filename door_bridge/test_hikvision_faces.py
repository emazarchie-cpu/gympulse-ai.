"""Faces scanned in the member app: upload body, and how one job is settled across terminals."""
import base64
import json
import unittest
from unittest import mock

from door_bridge import gympulse_hikvision_bridge as bridge

JPEG = b"\xff\xd8" + b"x" * 100
T1, T2 = {"ip": "10.0.0.2", "door": "Main door"}, {"ip": "10.0.0.3", "door": "Side door"}


class FaceTests(unittest.TestCase):
    def setUp(self):
        bridge.CFG = {"mode": "remote", "terminals": [T1, T2]}
        bridge.FACE_READY.clear()
        patcher = mock.patch.object(bridge, "face_ready", return_value=True)
        self.addCleanup(patcher.stop)
        patcher.start()

    def test_multipart_has_record_and_image(self):
        body, ctype = bridge.face_multipart("AB12CD34", JPEG, boundary="b1")
        self.assertEqual(ctype, "multipart/form-data; boundary=b1")
        self.assertIn(b'name="faceURL"', body)               # part names from Hikvision's ISAPI guide
        self.assertIn(b'name="img"; filename="faceImage.jpg"', body)
        self.assertIn(json.dumps({"faceLibType": "blackFD", "FDID": "1", "FPID": "AB12CD34"}).encode(), body)
        self.assertIn(JPEG, body)
        self.assertTrue(body.endswith(b"--b1--\r\n"))

    def job(self, kind="add"):
        return {"id": "j1", "kind": kind, "code": "ab12cd34", "name": "Ada", "until": "2027-01-31",
                "photo": base64.b64encode(JPEG).decode()}

    def test_face_goes_to_every_terminal(self):
        with mock.patch.object(bridge, "push_face", return_value=True) as push:
            self.assertEqual(bridge.handle_face_job(self.job(), [T1, T2]), (True, None))
        self.assertEqual(push.call_count, 2)
        self.assertEqual(push.call_args[0][1], "AB12CD34")
        self.assertEqual(push.call_args[0][4], JPEG)

    def test_offline_terminal_means_try_later(self):
        with mock.patch.object(bridge, "push_face", side_effect=[True, None]):
            self.assertIsNone(bridge.handle_face_job(self.job(), [T1, T2]))

    def test_refusal_is_reported(self):
        with mock.patch.object(bridge, "push_face", side_effect=[True, "The terminal couldn't find a clear face in the scan"]):
            ok, note = bridge.handle_face_job(self.job(), [T1, T2])
        self.assertFalse(ok)
        self.assertIn("clear face", note)

    def test_removal(self):
        with mock.patch.object(bridge, "remove_face", return_value=True):
            self.assertEqual(bridge.handle_face_job(self.job("remove"), [T1, T2]), (True, None))

    def test_push_face_adds_member_first_then_uploads(self):
        calls = []
        with mock.patch.object(bridge, "push_user", side_effect=lambda *a: calls.append(("user", a[2])) or True), \
             mock.patch.object(bridge, "isapi_raw", side_effect=lambda t, m, p, b, c: calls.append((m, p)) or (200, {"statusCode": 1})):
            self.assertTrue(bridge.push_face(T1, "AB12CD34", "Ada", "2027-01-31", JPEG))
        self.assertEqual(calls[0], ("user", "Ada"))
        self.assertIn("FDSetUp", calls[1][1])

    def test_unclear_face_reason(self):
        with mock.patch.object(bridge, "push_user", return_value=True), \
             mock.patch.object(bridge, "isapi_raw", return_value=(400, {"statusCode": 6, "subStatusCode": "faceModelingFailed"})):
            self.assertIn("clear face", bridge.push_face(T1, "AB12CD34", "Ada", None, JPEG))

    def test_unclear_face_codes_from_hikvision_list(self):
        for code in ("faceDetectFailed", "getHumanFaceFrameFailed", "picturePixelsTooSmall"):
            self.assertIn("clear face", bridge._face_reason(400, {"subStatusCode": code}))
        self.assertIn("full", bridge._face_reason(400, {"subStatusCode": "faceLibDiskFull "}))
        self.assertIn("too large", bridge._face_reason(400, {"subStatusCode": "improperPicSize"}))

    def test_other_part_name_tried_when_format_refused(self):
        seen = []

        def reply(t, m, p, b, c):
            seen.append((m, b'name="faceURL"' in b))
            return (400, {"statusCode": 5, "subStatusCode": "badJsonFormat"}) if len(seen) == 1 else (200, {"statusCode": 1})
        with mock.patch.object(bridge, "push_user", return_value=True), mock.patch.object(bridge, "isapi_raw", side_effect=reply):
            self.assertTrue(bridge.push_face(T1, "AB12CD34", "Ada", None, JPEG))
        self.assertEqual(seen, [("PUT", True), ("PUT", False)])

    def test_add_record_carries_name(self):
        bodies = []

        def reply(t, m, p, b, c):
            bodies.append((m, b))
            return (404, {}) if m == "PUT" else (200, {"statusCode": 1})
        with mock.patch.object(bridge, "push_user", return_value=True), mock.patch.object(bridge, "isapi_raw", side_effect=reply):
            self.assertTrue(bridge.push_face(T1, "AB12CD34", "Ada", None, JPEG))
        post = [b for m, b in bodies if m == "POST"][0]
        self.assertIn(b'"name": "Ada"', post)

    def test_pass_codes_from_hikvision_event_list(self):
        for minor in (0x01, 0x26, 0x4b, 0x4d, 0x2e):                     # card, finger, face, no.+face, finger+PIN
            self.assertIn(minor, bridge.PASS_MINORS)
        self.assertNotIn(0x06, bridge.PASS_MINORS)                        # "no right" is a refusal


class FaceReadyTests(unittest.TestCase):
    """The checks Hikvision's guide asks for before applying faces (10.10.2.1)."""

    def setUp(self):
        bridge.FACE_READY.clear()

    def run_checks(self, replies):
        calls = []

        def fake(term, method, path, payload=None, timeout=6):
            calls.append((method, path, payload))
            for key, reply in replies.items():
                if key in path and (method == "POST") == ("POST" in key or key.endswith("format=json!")):
                    return reply
            for key, reply in replies.items():
                if key in path:
                    return reply
            return 404, {}
        with mock.patch.object(bridge, "isapi", side_effect=fake):
            return bridge.face_ready(T1), calls

    def test_library_created_when_missing(self):
        result, calls = self.run_checks({
            "AccessControl/capabilities": (200, {"AccessControl": {"isSupportFDLib": True}}),
            "FaceRecognizeMode": (200, {"FaceRecognizeMode": {"mode": "normalMode"}}),
            "FDLib?": (400, {"statusCode": 4, "subStatusCode": "libraryNotExist"}),
        })
        self.assertTrue(result)
        post = [c for c in calls if c[0] == "POST"][0]
        self.assertEqual(post[1], "/ISAPI/Intelligent/FDLib?format=json")
        self.assertEqual(post[2]["FDID"], "1")
        self.assertEqual(post[2]["faceLibType"], "blackFD")

    def test_deep_mode_explained(self):
        result, _ = self.run_checks({
            "AccessControl/capabilities": (200, {"AccessControl": {"isSupportFDLib": True}}),
            "FaceRecognizeMode": (200, {"FaceRecognizeMode": {"mode": "deepMode"}}),
        })
        self.assertIn("deep", result)

    def test_no_face_support(self):
        result, _ = self.run_checks({"AccessControl/capabilities": (200, {"AccessControl": {"isSupportFDLib": False}})})
        self.assertIn("doesn't support", result)

    def test_offline_means_try_later(self):
        result, _ = self.run_checks({"AccessControl/capabilities": (0, {})})
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
