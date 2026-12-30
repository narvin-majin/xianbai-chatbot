"""Tests for Phase 4 quota aggregation, Pacific midnight DST math, and pre-flight guards."""

import json
from datetime import datetime, timedelta, timezone

from httpx import AsyncClient

from app.database.db import get_connection
from app.quota.service import (
    check_preflight_quota,
    get_daily_reset_window,
    get_usage_summary,
)


def _insert_usage(
    *,
    conversation_id: str | None,
    model: str,
    input_tokens: int,
    output_tokens: int,
    estimated: bool,
    timestamp: datetime,
) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO api_usage (conversation_id, model, input_tokens, output_tokens, request_type, estimated, timestamp)
            VALUES (?, ?, ?, ?, 'chat', ?, ?)
            """,
            (
                conversation_id,
                model,
                input_tokens,
                output_tokens,
                1 if estimated else 0,
                timestamp.astimezone(timezone.utc).isoformat(),
            ),
        )


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw.strip().split("\n\n"):
        event_name = "message"
        data_line = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data_line = line.removeprefix("data:").strip()
        if data_line:
            events.append((event_name, json.loads(data_line)))
    return events


def test_pacific_midnight_reset_window_dst_aware() -> None:
    # Winter PST (UTC-8): 2026-01-15 10:00 UTC == 2026-01-15 02:00 PST
    winter = get_daily_reset_window(datetime(2026, 1, 15, 10, 0, tzinfo=timezone.utc))
    assert winter["reset_start_utc"] == datetime(2026, 1, 15, 8, 0, tzinfo=timezone.utc)
    assert winter["next_reset_utc"] == datetime(2026, 1, 16, 8, 0, tzinfo=timezone.utc)
    assert winter["seconds_until_reset"] == 22 * 3600
    assert winter["quota_reset_label"] == "22h 00m"

    # Summer PDT (UTC-7): 2026-07-15 10:00 UTC == 2026-07-15 03:00 PDT
    summer = get_daily_reset_window(datetime(2026, 7, 15, 10, 0, tzinfo=timezone.utc))
    assert summer["reset_start_utc"] == datetime(2026, 7, 15, 7, 0, tzinfo=timezone.utc)
    assert summer["next_reset_utc"] == datetime(2026, 7, 16, 7, 0, tzinfo=timezone.utc)
    assert summer["seconds_until_reset"] == 21 * 3600

    # US spring-forward day (2026-03-08 in America/Los_Angeles is 23 hours long)
    spring = get_daily_reset_window(datetime(2026, 3, 8, 9, 0, tzinfo=timezone.utc))
    assert (spring["next_reset_utc"] - spring["reset_start_utc"]).total_seconds() == 23 * 3600

    # US fall-back day (2026-11-01 in America/Los_Angeles is 25 hours long)
    fall = get_daily_reset_window(datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc))
    assert (fall["next_reset_utc"] - fall["reset_start_utc"]).total_seconds() == 25 * 3600


async def test_rolling_rpm_tpm_and_pacific_daily_boundary(auth_client: AsyncClient) -> None:
    # 2026-01-15 09:00 UTC == 2026-01-15 01:00 PST
    now = datetime(2026, 1, 15, 9, 0, 0, tzinfo=timezone.utc)
    # Before midnight PT (07:59:59 UTC == Jan 14 23:59:59 PST) -> excluded from daily
    _insert_usage(
        conversation_id="conv-dbms-revision",
        model="gemini-3.8-flash",
        input_tokens=500,
        output_tokens=200,
        estimated=False,
        timestamp=datetime(2026, 1, 15, 7, 59, 59, tzinfo=timezone.utc),
    )
    # After midnight PT, older than 60s -> included in daily, excluded from RPM/TPM
    _insert_usage(
        conversation_id="conv-dbms-revision",
        model="gemini-3.8-flash",
        input_tokens=100,
        output_tokens=50,
        estimated=True,
        timestamp=now - timedelta(seconds=90),
    )
    # Inside rolling 60s window (measured) -> included in daily AND RPM/TPM
    _insert_usage(
        conversation_id="conv-dbms-revision",
        model="gemini-3.5-flash-lite",
        input_tokens=300,
        output_tokens=120,
        estimated=False,
        timestamp=now - timedelta(seconds=20),
    )

    summary = get_usage_summary(
        conversation_id="conv-dbms-revision",
        model="gemini-3.5-flash-lite",
        now_utc=now,
    )
    assert summary["daily_requests"] == 2
    assert summary["daily_input_tokens"] == 400
    assert summary["daily_output_tokens"] == 170
    assert summary["input_tokens"] == 900
    assert summary["output_tokens"] == 370
    assert summary["rpm_used"] == 1
    assert summary["tpm_used"] == 420
    assert summary["measured_requests"] == 2
    assert summary["estimated_requests"] == 1
    assert summary["context_estimated"] is False
    assert summary["context_used"] >= 420
    assert len(summary["per_model"]) == 2


async def test_unconfigured_limits_return_none_never_invented(auth_client: AsyncClient) -> None:
    patch = await auth_client.patch(
        "/api/settings",
        json={
            "rpm_limit": 0,
            "tpm_limit": 0,
            "daily_request_limit": 0,
            "context_token_limit": 0,
        },
    )
    assert patch.status_code == 200
    assert patch.json()["rpm_limit"] is None
    assert patch.json()["tpm_limit"] is None
    assert patch.json()["daily_request_limit"] is None
    assert patch.json()["context_token_limit"] is None

    usage = await auth_client.get("/api/usage", params={"model": "gemini-3.5-flash-lite"})
    assert usage.status_code == 200
    payload = usage.json()
    assert payload["rpm_limit"] is None
    assert payload["tpm_limit"] is None
    assert payload["daily_request_limit"] is None
    assert payload["context_limit"] is None

    # Pre-flight must allow requests when limits are unconfigured
    assert check_preflight_quota(model="gemini-3.5-flash-lite").allowed is True


async def test_preflight_quota_guard_blocks_at_rpm_and_rpd_ceilings(
    auth_client: AsyncClient,
) -> None:
    # Configure strict local ceiling of 1 RPM / 10 RPD
    await auth_client.patch(
        "/api/settings",
        json={"rpm_limit": 1, "daily_request_limit": 10},
    )

    first = await auth_client.post(
        "/api/chat/stream",
        json={
            "conversation_id": "conv-quota-1",
            "model": "gemini-4-hydrogen",
            "messages": [{"role": "user", "content": "First message"}],
        },
    )
    assert first.status_code == 200
    assert any(name == "done" for name, _ in _parse_sse(first.text))

    second = await auth_client.post(
        "/api/chat/stream",
        json={
            "conversation_id": "conv-quota-1",
            "model": "gemini-4-hydrogen",
            "messages": [{"role": "user", "content": "Second message"}],
        },
    )
    assert second.status_code == 200
    events = _parse_sse(second.text)
    assert len(events) == 1
    assert events[0][0] == "error"
    assert events[0][1]["code"] == "local_rpm_limit"
    assert events[0][1]["status_code"] == 429
    assert "not changed automatically" in events[0][1]["message"].lower()

    # Now test RPD ceiling
    await auth_client.patch(
        "/api/settings",
        json={"rpm_limit": 50, "daily_request_limit": 1},
    )
    third = await auth_client.post(
        "/api/chat/stream",
        json={
            "conversation_id": "conv-quota-1",
            "model": "gemini-4-hydrogen",
            "messages": [{"role": "user", "content": "Third message"}],
        },
    )
    rpd_events = _parse_sse(third.text)
    assert rpd_events[0][0] == "error"
    assert rpd_events[0][1]["code"] == "local_rpd_limit"
    assert rpd_events[0][1]["status_code"] == 429
