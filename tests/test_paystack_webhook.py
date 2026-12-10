"""Offline tests for Paystack webhook signature and idempotency."""
import hashlib
import hmac
import json
import os
import sys
import types
import unittest
from unittest.mock import patch

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

import webhook_receiver as wr


class FakeRequest:
    def __init__(self, raw, signature):
        self._raw = raw
        self.headers = {"x-paystack-signature": signature}

    async def body(self):
        return self._raw


class FakeResponse:
    def __init__(self, data=None):
        self.data = data or []


class FakeTable:
    def __init__(self, db, name):
        self.db, self.name = db, name
        self.operation = None
        self.payload = None
        self.filters = {}

    def insert(self, payload):
        self.operation, self.payload = "insert", payload
        return self

    def select(self, _columns):
        # PostgREST permits select() after update() to return changed rows.
        if self.operation is None:
            self.operation = "select"
        return self

    def update(self, payload):
        self.operation, self.payload = "update", payload
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def limit(self, _count):
        return self

    def execute(self):
        rows = self.db.setdefault(self.name, [])
        if self.operation == "insert":
            if self.name == "paystack_webhook_events" and any(
                r.get("event_key") == self.payload.get("event_key") for r in rows
            ):
                raise RuntimeError("duplicate event key")
            rows.append(dict(self.payload))
            return FakeResponse([self.payload])
        selected = [r for r in rows if all(r.get(k) == v for k, v in self.filters.items())]
        if self.operation == "select":
            return FakeResponse(selected)
        if self.operation == "update":
            for row in selected:
                row.update(self.payload)
            return FakeResponse(selected)
        return FakeResponse([])


class FakeSupabase:
    def __init__(self):
        self.tables = {}

    def table(self, name):
        return FakeTable(self.tables, name)


def signed_request(payload):
    raw = json.dumps(payload, separators=(",", ":")).encode()
    signature = hmac.new(wr.PAYSTACK_SECRET.encode(), raw, hashlib.sha512).hexdigest()
    return FakeRequest(raw, signature)


class PaystackWebhookTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = FakeSupabase()
        self.old_sb, self.old_secret = wr.sb, wr.PAYSTACK_SECRET
        wr.sb = self.db
        wr.PAYSTACK_SECRET = "unit-test-paystack-secret"

    def tearDown(self):
        wr.sb, wr.PAYSTACK_SECRET = self.old_sb, self.old_secret

    async def test_rejects_invalid_signature(self):
        request = FakeRequest(b'{"event":"charge.success","data":{"reference":"r1"}}', "bad")
        response = await wr.paystack_webhook(request)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.db.tables, {})

    async def test_successful_charge_is_processed_once(self):
        payload = {"event": "charge.success", "data": {
            "reference": "renewal-ref-1", "metadata": {"source": "gympulse_member"},
        }}
        request = signed_request(payload)
        calls = []
        fake_gmp = types.SimpleNamespace(apply=lambda *_: (calls.append(True) or True, "renewed", {}))
        with patch.dict(sys.modules, {"gympulse_memberpay": fake_gmp}) as _:
            first = await wr.paystack_webhook(request)
            second = await wr.paystack_webhook(request)
        self.assertTrue(first["received"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(calls, [True])
        self.assertEqual(len(self.db.tables["paystack_webhook_events"]), 1)
        self.assertEqual(self.db.tables["paystack_webhook_events"][0]["status"], "processed")

    async def test_concurrent_processing_duplicate_is_not_replayed(self):
        payload = {"event": "charge.success", "data": {
            "reference": "renewal-ref-in-flight", "metadata": {"source": "gympulse_member"},
        }}
        key = "charge.success:renewal-ref-in-flight"
        self.db.tables["paystack_webhook_events"] = [{
            "event_key": key, "event": "charge.success", "reference": "renewal-ref-in-flight",
            "status": "processing", "received_at": __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            ).isoformat(),
        }]
        called = []
        fake_gmp = types.SimpleNamespace(apply=lambda *_: called.append(True))
        with patch.dict(sys.modules, {"gympulse_memberpay": fake_gmp}):
            result = await wr.paystack_webhook(signed_request(payload))
        self.assertTrue(result["duplicate"])
        self.assertTrue(result["processing"])
        self.assertEqual(called, [])

    async def test_stale_failed_event_is_claimed_once_for_retry(self):
        payload = {"event": "charge.success", "data": {
            "reference": "renewal-ref-retry", "metadata": {"source": "gympulse_member"},
        }}
        key = "charge.success:renewal-ref-retry"
        old = (__import__("datetime").datetime.now(__import__("datetime").timezone.utc)
               - __import__("datetime").timedelta(minutes=11)).isoformat()
        self.db.tables["paystack_webhook_events"] = [{
            "event_key": key, "event": "charge.success", "reference": "renewal-ref-retry",
            "status": "failed", "received_at": old,
        }]
        calls = []
        fake_gmp = types.SimpleNamespace(apply=lambda *_: (calls.append(True) or True, "renewed", {}))
        with patch.dict(sys.modules, {"gympulse_memberpay": fake_gmp}):
            result = await wr.paystack_webhook(signed_request(payload))
        self.assertTrue(result["received"])
        self.assertEqual(calls, [True])
        self.assertEqual(self.db.tables["paystack_webhook_events"][0]["status"], "processed")

    async def test_failed_charge_is_recorded_and_not_applied(self):
        payload = {"event": "charge.failed", "data": {
            "reference": "renewal-ref-failed", "gateway_response": "Declined",
            "metadata": {"member_id": "member-1", "gym_id": "gym-1"},
        }}
        called = []
        with patch.object(wr, "_notify_failed", side_effect=lambda *_: called.append(True)):
            result = await wr.paystack_webhook(signed_request(payload))
        self.assertTrue(result["received"])
        self.assertEqual(called, [True])
        self.assertEqual(self.db.tables["paystack_webhook_events"][0]["status"], "processed")


if __name__ == "__main__":
    unittest.main()
