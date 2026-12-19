"""Face scans from the member app: photo checks, saving, removal and what the member sees."""
import base64
import unittest

import gympulse_face as gf
from tests.test_newsletter_batch import FakeSupabase

JPEG = b"\xff\xd8" + b"\x00" * 20_000


class FaceEnrolTests(unittest.TestCase):
    def test_photo_bytes(self):
        url = "data:image/jpeg;base64," + base64.b64encode(JPEG).decode()
        self.assertEqual(gf.photo_bytes(url), JPEG)
        self.assertIsNone(gf.photo_bytes("data:image/png;base64," + base64.b64encode(JPEG).decode()))
        self.assertIsNone(gf.photo_bytes("data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8tiny").decode()))
        self.assertIsNone(gf.photo_bytes("rubbish"))

    def db(self, approval=False):
        db = FakeSupabase()
        db.db["door_config"] = [{"gym_id": "g1", "face_approval": approval}]
        db.db["face_enrolments"] = []
        return db

    def test_scan_replaces_unsent_scan_and_queues(self):
        db = self.db()
        db.db["face_enrolments"] = [{"id": "old", "member_id": "m1", "kind": "add", "status": "failed", "photo": "x"}]
        self.assertEqual(gf.save_scan(db, "g1", "m1", JPEG), "queued")
        old = next(r for r in db.db["face_enrolments"] if r.get("id") == "old")
        self.assertEqual(old["status"], "cancelled")
        self.assertIsNone(old["photo"])
        new = [r for r in db.db["face_enrolments"] if r.get("id") != "old"][0]
        self.assertEqual(new["status"], "queued")
        self.assertEqual(base64.b64decode(new["photo"]), JPEG)

    def test_gym_approval_holds_the_scan(self):
        self.assertEqual(gf.save_scan(self.db(approval=True), "g1", "m1", JPEG), "waiting")

    def test_withdrawal_queues_removal_and_drops_photo(self):
        db = self.db()
        db.db["face_enrolments"] = [{"id": "a", "member_id": "m1", "kind": "add", "status": "waiting", "photo": "x"}]
        gf.queue_removal(db, "g1", "m1")
        self.assertEqual(db.db["face_enrolments"][0]["status"], "cancelled")
        self.assertIsNone(db.db["face_enrolments"][0]["photo"])
        self.assertEqual(db.db["face_enrolments"][1]["kind"], "remove")

    def test_door_ready_and_purge(self):
        from datetime import datetime, timedelta, timezone
        now = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
        db = self.db()
        self.assertFalse(gf.door_ready(db, "g1", now))
        db.db["door_config"][0]["bridge_seen_at"] = (now - timedelta(hours=2)).isoformat()
        self.assertTrue(gf.door_ready(db, "g1", now))
        db.db["face_enrolments"] = [
            {"id": "old", "gym_id": "g1", "kind": "add", "status": "queued", "photo": "x",
             "created_at": (now - timedelta(days=2)).isoformat()},
            {"id": "new", "gym_id": "g1", "kind": "add", "status": "queued", "photo": "x",
             "created_at": (now - timedelta(hours=1)).isoformat()},
            {"id": "wait", "gym_id": "g1", "kind": "add", "status": "waiting", "photo": "x",
             "created_at": (now - timedelta(days=3)).isoformat()}]
        gf.purge_stale(db, "g1", now)
        by = {r["id"]: r for r in db.db["face_enrolments"]}
        self.assertEqual((by["old"]["status"], by["old"]["photo"]), ("cancelled", None))
        self.assertEqual(by["new"]["status"], "queued")
        self.assertEqual(by["wait"]["status"], "waiting")

    def test_member_line(self):
        self.assertEqual(gf.member_line(None)[2], True)
        self.assertIn("opens the door", gf.member_line({"kind": "add", "status": "on_door", "done_at": "2026-12-19T09:00:00+00:00"})[0])
        self.assertFalse(gf.member_line({"kind": "add", "status": "sending"})[2])
        self.assertIn("gym will check", gf.member_line({"kind": "add", "status": "waiting"})[0])
        self.assertTrue(gf.member_line({"kind": "add", "status": "failed", "note": "x"})[2])


if __name__ == "__main__":
    unittest.main()
