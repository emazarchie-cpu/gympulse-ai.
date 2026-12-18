"""Newsletter and batch email delivery, against an in-memory stand-in for Supabase."""
import copy
import unittest
from unittest import mock

import gympulse_campaigns as campaigns
import gympulse_communications as comms


class _Result:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, db, table):
        self.db, self.table, self.filters = db, table, []
        self.op, self.values, self.n, self.on_conflict = "select", None, None, None

    # building
    def select(self, *_a, **_k):
        self.op = "select"
        return self

    def update(self, values):
        self.op, self.values = "update", values
        return self

    def insert(self, values):
        self.op, self.values = "insert", values
        return self

    def upsert(self, values, on_conflict=None, ignore_duplicates=False):
        self.op, self.on_conflict, self.ignore = "upsert", on_conflict, ignore_duplicates
        self.values = values if isinstance(values, list) else [values]
        return self

    def eq(self, k, v):
        self.filters.append(lambda r: str(r.get(k)) == str(v))
        return self

    def neq(self, k, v):
        self.filters.append(lambda r: str(r.get(k)) != str(v))
        return self

    def in_(self, k, vals):
        vals = {str(v) for v in vals}
        if "->>" in k:
            col, key = k.split("->>")
            self.filters.append(lambda r: str((r.get(col) or {}).get(key)) in vals)
        else:
            self.filters.append(lambda r: str(r.get(k)) in vals)
        return self

    def lte(self, k, v):
        self.filters.append(lambda r: str(r.get(k)) <= str(v))
        return self

    def lt(self, k, v):
        self.filters.append(lambda r: r.get(k) is not None and str(r.get(k)) < str(v))
        return self

    def gte(self, k, v):
        self.filters.append(lambda r: str(r.get(k) or "") >= str(v))
        return self

    def contains(self, k, sub):
        self.filters.append(lambda r: all((r.get(k) or {}).get(a) == b for a, b in sub.items()))
        return self

    def order(self, *_a, **_k):
        return self

    def limit(self, n):
        self.n = n
        return self

    def range(self, a, b):
        self.filters.append(lambda r, _a=a: True)
        return self

    # running
    def execute(self):
        rows = self.db.setdefault(self.table, [])
        if self.op == "insert":
            new = self.values if isinstance(self.values, list) else [self.values]
            for row in new:
                row = dict(row)
                row.setdefault("id", f"{self.table}-{len(rows) + 1}")
                rows.append(row)
            return _Result(new)
        if self.op == "upsert":
            added = []
            keys = {r.get(self.on_conflict) for r in rows}
            for row in self.values:
                if row.get(self.on_conflict) in keys:
                    if not self.ignore:
                        for r in rows:
                            if r.get(self.on_conflict) == row.get(self.on_conflict):
                                r.update(copy.deepcopy(row))
                                added.append(r)
                    continue
                row = copy.deepcopy(row)
                row.setdefault("id", f"{self.table}-{len(rows) + 1}")
                rows.append(row)
                keys.add(row.get(self.on_conflict))
                added.append(row)
            return _Result(added)
        hits = [r for r in rows if all(f(r) for f in self.filters)]
        if self.op == "update":
            for r in hits:
                r.update(self.values)
            return _Result([copy.deepcopy(r) for r in hits])
        if self.n is not None:
            hits = hits[: self.n]
        return _Result([copy.deepcopy(r) for r in hits])


class FakeSupabase:
    def __init__(self):
        self.db = {}

    def table(self, name):
        return _Query(self.db, name)


def _gym(db):
    db.db["gyms"] = [{"id": "g1", "business_name": "Iron Yard", "owner_id": "o1"}]
    db.db["profiles"] = [{"id": "o1", "business_name": "Iron Yard", "full_name": "Ada Obi", "settings": {}}]


def _members(db, n, **extra):
    db.db["members"] = [{"id": f"m{i}", "gym_id": "g1", "full_name": f"Member {i}",
                         "email": f"m{i}@mail.ng", "email_opt_out": False, "unsub_token": f"t{i}", **extra}
                        for i in range(n)]


NEWSLETTER = {"style": "newsletter", "headline": "New 6am class", "label": "December news",
              "sections": [{"title": "Christmas hours", "text": "We close at 2pm on the 24th."}]}


class NewsletterRenderTests(unittest.TestCase):
    def setUp(self):
        self.b = campaigns.brand({"business_name": "Iron Yard", "full_name": "Ada Obi", "settings": {}})

    def test_newsletter_html_has_headline_and_stories(self):
        with mock.patch.object(campaigns, "logo_tone", return_value="light"):
            msg = campaigns.build_member_email(self.b, {"email": "a@example.com"}, "December at Iron Yard",
                                               "Hi Ada,", None, NEWSLETTER, "tok")
        self.assertIn("New 6am class", msg["html"])
        self.assertIn("Christmas hours", msg["html"])
        self.assertIn("We close at 2pm", msg["text"])
        self.assertIn("unsub=tok", msg["text"])
        self.assertNotIn("unsub", msg["log_body"])

    def test_letter_unchanged_without_design(self):
        with mock.patch.object(campaigns, "logo_tone", return_value="light"):
            msg = campaigns.build_member_email(self.b, {"email": "a@example.com"}, "Hello", "Body text")
        self.assertIn("Body text", msg["html"])
        self.assertEqual(msg["text"], "Body text")


class DeliverableTests(unittest.TestCase):
    def test_placeholders_are_not_deliverable(self):
        self.assertTrue(campaigns.deliverable("ada@gmail.com"))
        for bad in ("", "ada", "ada@example.com", "x@shop.test", "a@b.invalid", float("nan")):
            self.assertFalse(campaigns.deliverable(bad))


class QueueEmailsTests(unittest.TestCase):
    def test_bulk_queue_is_idempotent_and_json_safe(self):
        db = FakeSupabase()
        items = [{"member": {"id": "m1", "email": "a@example.com", "full_name": float("nan")},
                  "subject": "Hi", "body": "Body", "design": NEWSLETTER, "key": "k1"}]
        self.assertEqual(comms.queue_emails(db, "g1", items, campaign_id="c1"), 1)
        self.assertEqual(comms.queue_emails(db, "g1", items, campaign_id="c1"), 0)
        row = db.db["communication_queue"][0]
        self.assertIsNone(row["payload"]["member"]["full_name"])
        self.assertEqual(row["campaign_id"], "c1")


class BatchDeliveryTests(unittest.TestCase):
    def _queue(self, db, n, design=NEWSLETTER, category="marketing"):
        items = [{"member": m, "subject": "December at Iron Yard", "body": "Hi,", "design": design,
                  "key": f"k{m['id']}"} for m in db.db["members"][:n]]
        db.db["communication_campaigns"] = [{"id": "c1", "status": "scheduled"}]
        comms.queue_emails(db, "g1", items, category=category, campaign_id="c1",
                           scheduled_for=comms.now_utc() - comms.timedelta(minutes=1))

    def _run(self, db, sender):
        with mock.patch.object(campaigns, "ready", return_value=True), \
             mock.patch.object(campaigns, "logo_tone", return_value="light"), \
             mock.patch.object(campaigns, "_post", side_effect=sender):
            return comms.process_email_batch(db, logger=lambda *_: None)

    def test_one_request_sends_the_whole_batch(self):
        db = FakeSupabase()
        _gym(db)
        _members(db, 40)
        self._queue(db, 40)
        calls = []

        def sender(path, body, key=None):
            calls.append((path, len(body), key))
            return {"data": [{"id": f"re_{i}"} for i in range(len(body))]}

        totals = self._run(db, sender)
        self.assertEqual(totals["sent"], 40)
        self.assertEqual(calls[0][0], "/emails/batch")
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0][2])
        self.assertTrue(all(r["status"] == "sent" for r in db.db["communication_queue"]))
        logged = db.db["messages"]
        self.assertEqual(len(logged), 40)
        self.assertEqual(logged[0]["meta"]["campaign_id"], "c1")
        self.assertTrue(logged[0]["provider_id"].startswith("re_"))
        self.assertEqual(db.db["communication_campaigns"][0]["status"], "sent")

    def test_unsubscribed_and_missing_email_are_skipped(self):
        db = FakeSupabase()
        _gym(db)
        _members(db, 3)
        db.db["members"][0]["email_opt_out"] = True
        db.db["members"][1]["email"] = "m1@example.com"
        self._queue(db, 3)
        sent = []
        totals = self._run(db, lambda p, body, key=None: sent.extend(body) or {"data": [{"id": "x"}] * len(body)})
        self.assertEqual(totals["sent"], 1)
        self.assertEqual(totals["skipped"], 2)
        self.assertEqual(len(sent), 1)

    def test_newsletter_ignores_promotion_limit_but_promotions_respect_it(self):
        db = FakeSupabase()
        _gym(db)
        _members(db, 2)
        db.db["communication_events"] = [{"member_id": "m0", "category": "marketing", "status": "sent",
                                          "created_at": comms.now_utc().isoformat()}]
        self._queue(db, 2)
        totals = self._run(db, lambda p, body, key=None: {"data": [{"id": "x"}] * len(body)})
        self.assertEqual(totals["sent"], 2)

        db2 = FakeSupabase()
        _gym(db2)
        _members(db2, 2)
        db2.db["communication_events"] = [{"member_id": "m0", "category": "marketing", "status": "sent",
                                           "created_at": comms.now_utc().isoformat()}]
        self._queue(db2, 2, design=None)
        totals = self._run(db2, lambda p, body, key=None: {"data": [{"id": "x"}] * len(body)})
        self.assertEqual(totals["sent"], 1)
        self.assertEqual(totals["skipped"], 1)

    def test_rate_limit_retries_later_without_logging(self):
        db = FakeSupabase()
        _gym(db)
        _members(db, 5)
        self._queue(db, 5)

        def busy(path, body, key=None):
            raise campaigns.EmailError("Too many requests", 429)

        totals = self._run(db, busy)
        self.assertEqual(totals["retried"], 5)
        self.assertTrue(all(r["status"] == "queued" for r in db.db["communication_queue"]))
        self.assertFalse(db.db.get("messages"))

    def test_refused_batch_falls_back_to_single_sends(self):
        db = FakeSupabase()
        _gym(db)
        _members(db, 3)
        self._queue(db, 3)
        paths = []

        def picky(path, body, key=None):
            paths.append(path)
            if path == "/emails/batch":
                raise campaigns.EmailError("Invalid to address", 422)
            return {"id": "single"}

        with mock.patch("time.sleep"):
            totals = self._run(db, picky)
        self.assertEqual(totals["sent"], 3)
        self.assertEqual(paths.count("/emails"), 3)

    def test_email_off_leaves_jobs_queued(self):
        db = FakeSupabase()
        _gym(db)
        _members(db, 2)
        self._queue(db, 2)
        with mock.patch.object(campaigns, "ready", return_value=False):
            totals = comms.process_email_batch(db, logger=lambda *_: None)
        self.assertFalse(any(totals.values()))
        self.assertTrue(all(r["status"] == "queued" for r in db.db["communication_queue"]))


if __name__ == "__main__":
    unittest.main()
