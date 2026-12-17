"""Offline tests for the Zoho Calendar / Zoho Meeting demo-booking client."""
import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import gympulse_zoho as zoho


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
        self.status_code = 200

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class ZohoBookingTests(unittest.TestCase):
    def setUp(self):
        zoho._TOKEN_CACHE.clear()
        self.env = patch.dict(os.environ, {
            "ZOHO_CLIENT_ID": "client-id",
            "ZOHO_CLIENT_SECRET": "client-secret",
            "ZOHO_REFRESH_TOKEN": "refresh-token",
            "ZOHO_CALENDAR_UID": "calendar-uid",
            "ZOHO_ACCOUNTS_URL": "https://accounts.zoho.com",
            "ZOHO_CALENDAR_API_BASE": "https://calendar.zoho.com",
        }, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        zoho._TOKEN_CACHE.clear()

    def test_missing_credentials_fail_before_network_call(self):
        with patch.dict(os.environ, {"ZOHO_CLIENT_ID": ""}):
            with patch.object(zoho.requests, "post") as post:
                with self.assertRaises(zoho.ZohoBookingError):
                    zoho._access_token()
                post.assert_not_called()

    def test_create_event_returns_zoho_meeting_and_calendar_urls(self):
        token_response = FakeResponse({"access_token": "access-token", "expires_in": 3600})
        event_response = FakeResponse({
            "events": [{
                "id": "event-123",
                "uid": "event-123@zoho.com",
                "etag": "1700000000000",
                "viewEventURL": "https://calendar.zoho.com/zc/viewevent/event-123",
                "app_data": {"meetingdata": {
                    "meetinglink": "https://meeting.zoho.com/meeting/meeting-start?key=123"
                }},
            }]
        })
        with patch.object(zoho.requests, "post", side_effect=[token_response, event_response]) as post:
            result = zoho.create_demo_event(
                name="Ada Lovelace",
                email="ada@example.com",
                company="Analytical Gym",
                starts_at=datetime(2026, 12, 18, 10, 0, tzinfo=timezone(timedelta(hours=1))),
                duration_minutes=30,
            )

        self.assertEqual(result["provider"], "zoho")
        self.assertEqual(result["event_uid"], "event-123@zoho.com")
        self.assertEqual(result["event_etag"], "1700000000000")
        self.assertEqual(result["meeting_url"], "https://meeting.zoho.com/meeting/meeting-start?key=123")
        self.assertEqual(result["calendar_url"], "https://calendar.zoho.com/zc/viewevent/event-123")
        event_call = post.call_args_list[1]
        eventdata = json.loads(event_call.kwargs["params"]["eventdata"])
        self.assertEqual(eventdata["conference"], "zmeeting")
        self.assertEqual(event_call.kwargs["params"]["notify_attendee"], 0)
        self.assertEqual(eventdata["dateandtime"]["start"], "20261218T090000Z")
        self.assertEqual(eventdata["attendees"][0]["email"], "ada@example.com")


    def test_delete_demo_event_uses_event_uid(self):
        token_response = FakeResponse({"access_token": "access-token", "expires_in": 3600})
        current_response = FakeResponse({"events": [{"uid": "event-123@zoho.com", "etag": "1700000000999"}]})
        delete_response = FakeResponse({"events": [{"uid": "event-123@zoho.com", "estatus": "deleted"}]})
        with patch.object(zoho.requests, "post", return_value=token_response):
            with patch.object(zoho.requests, "get", return_value=current_response):
                with patch.object(zoho.requests, "delete", return_value=delete_response) as delete:
                    zoho.delete_demo_event("event-123@zoho.com", "1700000000000")
        self.assertIn("/events/event-123@zoho.com", delete.call_args.args[0])
        self.assertEqual(delete.call_args.kwargs["headers"]["etag"], "1700000000999")

    def test_naive_start_time_is_rejected(self):
        with self.assertRaises(zoho.ZohoBookingError):
            zoho.create_demo_event(
                name="Ada Lovelace",
                email="ada@example.com",
                starts_at=datetime(2026, 12, 18, 10, 0),
            )


if __name__ == "__main__":
    unittest.main()
