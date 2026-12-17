"""Zoho Calendar + Zoho Meeting integration for GYMPULSE AI demo bookings.

Credentials are read only from server-side environment variables. Never expose
OAuth credentials or access tokens to Streamlit/browser state.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta
from typing import Any

import requests


class ZohoBookingError(RuntimeError):
    """Raised when Zoho cannot create a calendar event and meeting."""


_TOKEN_CACHE: dict[str, Any] = {}


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _api_base() -> str:
    return _env("ZOHO_CALENDAR_API_BASE", "https://calendar.zoho.com").rstrip("/")


def _accounts_base() -> str:
    return _env("ZOHO_ACCOUNTS_URL", "https://accounts.zoho.com").rstrip("/")


def _access_token() -> str:
    required = ("ZOHO_CLIENT_ID", "ZOHO_CLIENT_SECRET", "ZOHO_REFRESH_TOKEN")
    missing = [name for name in required if not _env(name)]
    if missing:
        raise ZohoBookingError(
            "Zoho booking is not configured. Missing server settings: "
            + ", ".join(missing)
        )

    now = time.time()
    if _TOKEN_CACHE.get("access_token") and now < _TOKEN_CACHE.get("expires_at", 0) - 60:
        return str(_TOKEN_CACHE["access_token"])

    try:
        response = requests.post(
            f"{_accounts_base()}/oauth/v2/token",
            data={
                "grant_type": "refresh_token",
                "client_id": _env("ZOHO_CLIENT_ID"),
                "client_secret": _env("ZOHO_CLIENT_SECRET"),
                "refresh_token": _env("ZOHO_REFRESH_TOKEN"),
            },
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise ZohoBookingError(f"Could not authenticate with Zoho: {exc}") from exc

    token = payload.get("access_token")
    if not token:
        raise ZohoBookingError(
            "Zoho did not return an access token: "
            + str(payload.get("error") or payload.get("message") or "unknown error")
        )
    _TOKEN_CACHE.update(
        access_token=token,
        expires_at=now + int(payload.get("expires_in", 3600)),
    )
    return str(token)


def _find_value(data: Any, keys: tuple[str, ...]) -> str | None:
    if isinstance(data, dict):
        for key in keys:
            value = data.get(key)
            if isinstance(value, str) and value.startswith(("https://", "http://")):
                return value
        for value in data.values():
            found = _find_value(value, keys)
            if found:
                return found
    elif isinstance(data, list):
        for value in data:
            found = _find_value(value, keys)
            if found:
                return found
    return None


def create_demo_event(
    *,
    name: str,
    email: str,
    company: str = "",
    starts_at: datetime,
    duration_minutes: int = 30,
) -> dict[str, str]:
    """Create a Zoho Calendar event with a Zoho Meeting conference.

    starts_at must be timezone-aware. The Zoho Calendar event response supplies
    the generated Zoho Meeting URL; no Google Meet link is used as a fallback.
    """
    calendar_uid = _env("ZOHO_CALENDAR_UID")
    if not calendar_uid:
        raise ZohoBookingError("ZOHO_CALENDAR_UID is not configured.")

    if starts_at.tzinfo is None or starts_at.utcoffset() is None:
        raise ZohoBookingError("The demo start time must include a timezone.")

    end_at = starts_at + timedelta(minutes=duration_minutes)
    timezone_name = _env("GYMPULSE_BOOKING_TIMEZONE", "Africa/Lagos")
    title = f"GYMPULSE AI Demo — {name}" + (f" ({company})" if company else "")
    eventdata = {
        "title": title,
        "description": (
            f"GYMPULSE AI product demonstration for {name}"
            + (f" at {company}" if company else "")
            + f". Contact: {email}"
        ),
        "dateandtime": {
            "timezone": timezone_name,
            "start": starts_at.astimezone(__import__("datetime").timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
            "end": end_at.astimezone(__import__("datetime").timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        },
        "attendees": [{"email": email, "permission": "0", "attendance": 1}],
        "conference": "zmeeting",
        "notifyType": 1,
    }

    try:
        response = requests.post(
            f"{_api_base()}/api/v1/calendars/{calendar_uid}/events",
            params={"eventdata": json.dumps(eventdata)},
            headers={"Authorization": f"Zoho-oauthtoken {_access_token()}"},
            timeout=25,
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise ZohoBookingError(f"Zoho could not create the demo event: {exc}") from exc

    meeting_url = _find_value(
        payload,
        ("meetinglink", "meeting_link", "meetingUrl", "join_url", "joinUrl"),
    )
    calendar_url = _find_value(
        payload,
        ("viewEventURL", "view_event_url", "event_url", "htmlLink"),
    )
    if not meeting_url:
        raise ZohoBookingError(
            "Zoho created no usable Zoho Meeting link. Response: "
            + str(payload.get("message") or payload.get("code") or "missing meeting link")
        )

    return {
        "meeting_url": meeting_url,
        "calendar_url": calendar_url or "",
        "provider": "zoho",
        "title": title,
    }
