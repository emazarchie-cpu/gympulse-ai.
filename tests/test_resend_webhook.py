"""Offline tests for Resend Svix webhook signature verification."""
import base64
import hashlib
import hmac
import unittest
from unittest.mock import patch

import webhook_receiver as wr


class ResendSignatureTests(unittest.TestCase):
    def setUp(self):
        self.key = b"gym pulse resend webhook test secret"
        self.secret = "whsec_" + base64.b64encode(self.key).decode()
        self.raw = b'{"type":"email.delivered","data":{"email_id":"re_test_123"}}'
        self.headers = {
            "svix-id": "msg_test_123",
            "svix-timestamp": "1700000000",
        }
        signed = (self.headers["svix-id"] + "." +
                  self.headers["svix-timestamp"] + ".").encode() + self.raw
        signature = base64.b64encode(
            hmac.new(self.key, signed, hashlib.sha256).digest()
        ).decode()
        self.headers["svix-signature"] = "v1," + signature

    def test_valid_signature(self):
        with patch.object(wr, "RESEND_WEBHOOK_SECRET", self.secret):
            self.assertTrue(wr._resend_signature_valid(
                self.raw, self.headers, now=1700000000
            ))

    def test_invalid_signature_rejected(self):
        headers = dict(self.headers)
        headers["svix-signature"] = "v1,invalid"
        with patch.object(wr, "RESEND_WEBHOOK_SECRET", self.secret):
            self.assertFalse(wr._resend_signature_valid(
                self.raw, headers, now=1700000000
            ))

    def test_stale_timestamp_rejected(self):
        with patch.object(wr, "RESEND_WEBHOOK_SECRET", self.secret):
            self.assertFalse(wr._resend_signature_valid(
                self.raw, self.headers, now=1700001000
            ))

    def test_missing_secret_rejected(self):
        with patch.object(wr, "RESEND_WEBHOOK_SECRET", ""):
            self.assertFalse(wr._resend_signature_valid(
                self.raw, self.headers, now=1700000000
            ))


if __name__ == "__main__":
    unittest.main()
