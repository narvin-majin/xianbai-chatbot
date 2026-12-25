"""Real SQLite usage aggregation, Pacific midnight reset math, and pre-flight checks."""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.config import Settings, get_settings
from app.database.db import get_connection
from app.database.repository import list_settings

# SQLite settings keys for editable local quota ceilings
SETTING_CONTEXT_LIMIT = "quota_context_limit"
SETTING_RPD_LIMIT = "quota_rpd_limit"
SETTING_RPM_LIMIT = "quota_rpm_limit"
SETTING_TPM_LIMIT = "quota_tpm_limit"
SETTING_MODEL_LIMITS = "quota_model_limits"


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _normalize_limit(raw: Any) -> int | None:
    """Convert raw limit setting into a positive int or None (unconfigured)."""
    if raw is None or raw == "":
        return None
    try:
        num = int(raw)
    except (TypeError, ValueError):
        return None
    return num if num > 0 else None


def format_countdown(seconds: int) -> str:
    """Format seconds until reset into compact `XXh YYm` display."""
    clamped = max(0, int(seconds))
    hours = clamped // 3600
    minutes = (clamped % 3600) // 60
    if hours == 0 and minutes == 0 and clamped > 0:
        return f"{clamped}s"
    return f"{hours:02d}h {minutes:02d}m"


def get_daily_reset_window(
    now_utc: datetime | None = None,
    tz_name: str = "America/Los_Angeles",
) -> dict[str, Any]:
    """Compute DST-aware midnight reset window for the provider timezone."""
    ref_utc = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    tz = ZoneInfo(tz_name)
    local_now = ref_utc.astimezone(tz)

    start_local = datetime(local_now.year, local_now.month, local_now.day, 0, 0, 0, tzinfo=tz)
    next_date = local_now.date() + timedelta(days=1)
    next_local = datetime(next_date.year, next_date.month, next_date.day, 0, 0, 0, tzinfo=tz)

    start_utc = start_local.astimezone(timezone.utc)
    next_utc = next_local.astimezone(timezone.utc)
    seconds_until_reset = max(0, int((next_utc - ref_utc).total_seconds()))

    return {
        "timezone": tz_name,
        "reset_start_utc": start_utc,
        "next_reset_utc": next_utc,
        "seconds_until_reset": seconds_until_reset,
        "quota_reset_label": format_countdown(seconds_until_reset),
    }


def _parse_model_limits(raw_json: str | None) -> dict[str, dict[str, int | None]]:
    if not raw_json:
        return {}
    try:
        parsed = json.loads(raw_json)
    except (TypeError, ValueError):
        return {}
    if not isinstance(parsed, dict):
        return {}

    result: dict[str, dict[str, int | None]] = {}
    for model_id, cfg in parsed.items():
        if not isinstance(cfg, dict):
            continue
        result[str(model_id)] = {
            "rpm_limit": _normalize_limit(cfg.get("rpm_limit")),
            "tpm_limit": _normalize_limit(cfg.get("tpm_limit")),
            "daily_request_limit": _normalize_limit(cfg.get("daily_request_limit")),
            "context_limit": _normalize_limit(cfg.get("context_limit")),
        }
    return result


def get_effective_limits(
    *,
    model: str | None = None,
    settings: Settings | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Resolve effective quota limits from `.env` defaults + SQLite `settings` overrides.

    A setting explicitly stored as `0` or empty string resolves to `None` (unconfigured).
    """
    cfg = settings or get_settings()
    stored = list_settings(db_path)

    def _pick(setting_key: str, env_value: int | None) -> int | None:
        if setting_key in stored:
            return _normalize_limit(stored[setting_key])
        return _normalize_limit(env_value)

    global_limits = {
        "context_limit": _pick(SETTING_CONTEXT_LIMIT, cfg.context_token_limit),
        "daily_request_limit": _pick(SETTING_RPD_LIMIT, cfg.daily_request_limit),
        "rpm_limit": _pick(SETTING_RPM_LIMIT, cfg.rpm_limit),
        "tpm_limit": _pick(SETTING_TPM_LIMIT, cfg.tpm_limit),
    }

    model_limits_map = _parse_model_limits(stored.get(SETTING_MODEL_LIMITS))
    if model and model in model_limits_map:
        override = model_limits_map[model]
        effective = {
            key: override[key] if override.get(key) is not None else global_limits[key]
            for key in global_limits
        }
    else:
        effective = dict(global_limits)

    return {
        **effective,
        "global": global_limits,
        "model_limits": model_limits_map,
    }


def _aggregate_usage_rows(
    rows: list[dict[str, Any]],
    *,
    reset_start_utc: datetime,
    rolling_start_utc: datetime,
    model_limits_map: dict[str, dict[str, int | None]],
    global_limits: dict[str, int | None],
) -> dict[str, Any]:
    total_input = 0
    total_output = 0
    daily_input = 0
    daily_output = 0
    daily_requests = 0
    rpm_used = 0
    tpm_used = 0
    measured_requests = 0
    estimated_requests = 0

    per_model: dict[str, dict[str, Any]] = {}

    for row in rows:
        ts = _parse_utc(str(row["timestamp"]))
        model_id = str(row["model"])
        in_tok = int(row["input_tokens"] or 0)
        out_tok = int(row["output_tokens"] or 0)
        is_estimated = bool(row["estimated"])

        total_input += in_tok
        total_output += out_tok
        if is_estimated:
            estimated_requests += 1
        else:
            measured_requests += 1

        entry = per_model.setdefault(
            model_id,
            {
                "model": model_id,
                "daily_requests": 0,
                "rpm_used": 0,
                "tpm_used": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "measured_requests": 0,
                "estimated_requests": 0,
                "rpm_limit": model_limits_map.get(model_id, {}).get("rpm_limit")
                if model_limits_map.get(model_id, {}).get("rpm_limit") is not None
                else global_limits["rpm_limit"],
                "tpm_limit": model_limits_map.get(model_id, {}).get("tpm_limit")
                if model_limits_map.get(model_id, {}).get("tpm_limit") is not None
                else global_limits["tpm_limit"],
                "daily_request_limit": model_limits_map.get(model_id, {}).get("daily_request_limit")
                if model_limits_map.get(model_id, {}).get("daily_request_limit") is not None
                else global_limits["daily_request_limit"],
            },
        )
        entry["input_tokens"] += in_tok
        entry["output_tokens"] += out_tok
        if is_estimated:
            entry["estimated_requests"] += 1
        else:
            entry["measured_requests"] += 1

        if ts >= reset_start_utc:
            daily_requests += 1
            daily_input += in_tok
            daily_output += out_tok
            entry["daily_requests"] += 1

        if ts >= rolling_start_utc:
            rpm_used += 1
            tpm_used += in_tok + out_tok
            entry["rpm_used"] += 1
            entry["tpm_used"] += in_tok + out_tok

    return {
        "total_input_tokens": total_input,
        "total_output_tokens": total_output,
        "daily_input_tokens": daily_input,
        "daily_output_tokens": daily_output,
        "daily_requests": daily_requests,
        "rpm_used": rpm_used,
        "tpm_used": tpm_used,
        "measured_requests": measured_requests,
        "estimated_requests": estimated_requests,
        "per_model": list(per_model.values()),
    }


def get_usage_summary(
    *,
    conversation_id: str | None = None,
    model: str | None = None,
    now_utc: datetime | None = None,
    settings: Settings | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Compute real quota and usage metrics from SQLite `api_usage` and `messages`."""
    cfg = settings or get_settings()
    ref_utc = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    reset_window = get_daily_reset_window(ref_utc, tz_name=cfg.quota_reset_timezone)
    rolling_start_utc = ref_utc - timedelta(seconds=60)

    limits = get_effective_limits(model=model, settings=cfg, db_path=db_path)

    with get_connection(db_path) as conn:
        usage_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id, conversation_id, model, input_tokens, output_tokens,
                       request_type, estimated, duration_seconds, timestamp
                FROM api_usage
                ORDER BY id DESC
                """
            ).fetchall()
        ]

        context_used = 0
        context_estimated = True
        context_summary_active = False
        context_summary_tokens = 0
        if conversation_id:
            summary_row = conn.execute(
                """
                SELECT summary, token_count
                FROM context_summaries
                WHERE conversation_id = ?
                """,
                (conversation_id,),
            ).fetchone()
            if summary_row is not None:
                context_summary_active = True
                context_summary_tokens = int(summary_row["token_count"] or 0)

            # Prefer latest measured provider input+output token count for this conversation if present
            latest_conv_usage = conn.execute(
                """
                SELECT input_tokens, output_tokens, estimated
                FROM api_usage
                WHERE conversation_id = ? AND request_type != 'context_summary'
                ORDER BY id DESC
                LIMIT 1
                """,
                (conversation_id,),
            ).fetchone()

            if context_summary_active:
                keep_recent = max(2, int(cfg.context_recent_verbatim_messages))
                recent_rows = conn.execute(
                    """
                    SELECT token_count, LENGTH(content) AS chars
                    FROM messages
                    WHERE conversation_id = ?
                    ORDER BY rowid DESC
                    LIMIT ?
                    """,
                    (conversation_id, keep_recent),
                ).fetchall()
                recent_tokens = sum(
                    int(r["token_count"] or 0) or max(1, (int(r["chars"] or 0) + 3) // 4)
                    for r in recent_rows
                )
                context_used = (
                    context_summary_tokens
                    + recent_tokens
                    + int(cfg.context_tool_overhead_tokens)
                    + int(cfg.context_reserved_output_tokens)
                )
                context_estimated = True
            else:
                msg_sum_row = conn.execute(
                    """
                    SELECT COALESCE(SUM(token_count), 0) AS total_tokens,
                           COUNT(*) AS msg_count
                    FROM messages
                    WHERE conversation_id = ?
                    """,
                    (conversation_id,),
                ).fetchone()
                msg_total = int(msg_sum_row["total_tokens"] or 0) if msg_sum_row else 0

                if latest_conv_usage is not None and int(latest_conv_usage["estimated"]) == 0:
                    context_used = max(
                        msg_total,
                        int(latest_conv_usage["input_tokens"] or 0)
                        + int(latest_conv_usage["output_tokens"] or 0),
                    )
                    context_estimated = False
                else:
                    context_used = msg_total
                    context_estimated = True
                    # Fallback estimate when seeded messages have token_count=0
                    if context_used == 0 and msg_sum_row and int(msg_sum_row["msg_count"]) > 0:
                        char_row = conn.execute(
                            "SELECT COALESCE(SUM(LENGTH(content)), 0) AS chars FROM messages WHERE conversation_id = ?",
                            (conversation_id,),
                        ).fetchone()
                        chars = int(char_row["chars"] or 0) if char_row else 0
                        if chars > 0:
                            context_used = max(1, (chars + 3) // 4)

    totals = _aggregate_usage_rows(
        usage_rows,
        reset_start_utc=reset_window["reset_start_utc"],
        rolling_start_utc=rolling_start_utc,
        model_limits_map=limits["model_limits"],
        global_limits=limits["global"],
    )

    recent_requests = [
        {
            "id": int(r["id"]),
            "conversation_id": r["conversation_id"],
            "model": str(r["model"]),
            "input_tokens": int(r["input_tokens"] or 0),
            "output_tokens": int(r["output_tokens"] or 0),
            "total_tokens": int(r["input_tokens"] or 0) + int(r["output_tokens"] or 0),
            "request_type": str(r["request_type"]),
            "estimated": bool(r["estimated"]),
            "timestamp": str(r["timestamp"]),
        }
        for r in usage_rows[:8]
    ]

    # When zero measured rows exist (or active context is estimated), clearly mark estimated
    overall_estimated = (
        totals["measured_requests"] == 0
        or totals["estimated_requests"] > 0
        or context_estimated
    )

    active_model_metrics = next(
        (m for m in totals["per_model"] if m["model"] == model),
        None,
    ) if model else None

    active_context_limit = limits["context_limit"]
    context_usage_percent = (
        round((context_used / active_context_limit) * 100.0, 1)
        if active_context_limit and active_context_limit > 0
        else 0.0
    )
    if active_context_limit and context_used > active_context_limit:
        context_level = "blocked"
    elif active_context_limit and context_usage_percent >= cfg.context_hard_limit_threshold:
        context_level = "critical"
    elif active_context_limit and context_usage_percent >= cfg.context_summarize_threshold:
        context_level = "summarized"
    elif active_context_limit and context_usage_percent >= cfg.context_warn_threshold:
        context_level = "warn"
    else:
        context_level = "normal"

    voice_duration_seconds = sum(int(r.get("duration_seconds") or 0) for r in usage_rows)
    if voice_duration_seconds <= 0:
        voice_duration_label = "0m · Not started"
    elif voice_duration_seconds < 60:
        voice_duration_label = f"{voice_duration_seconds}s"
    else:
        mins, secs = divmod(voice_duration_seconds, 60)
        voice_duration_label = f"{mins}m {secs:02d}s" if secs else f"{mins}m"

    return {
        "conversation_id": conversation_id,
        "model": model,
        "context_used": context_used,
        "context_limit": active_context_limit,
        "context_estimated": context_estimated,
        "context_summary_active": context_summary_active,
        "context_summary_tokens": context_summary_tokens,
        "context_usage_percent": context_usage_percent,
        "context_level": context_level,
        "input_tokens": totals["total_input_tokens"],
        "output_tokens": totals["total_output_tokens"],
        "daily_input_tokens": totals["daily_input_tokens"],
        "daily_output_tokens": totals["daily_output_tokens"],
        "daily_requests": totals["daily_requests"],
        "daily_request_limit": limits["daily_request_limit"],
        "rpm_used": totals["rpm_used"],
        "rpm_limit": limits["rpm_limit"],
        "tpm_used": totals["tpm_used"],
        "tpm_limit": limits["tpm_limit"],
        "active_model_usage": active_model_metrics,
        "per_model": totals["per_model"],
        "recent_requests": recent_requests,
        "quota_reset_label": reset_window["quota_reset_label"],
        "quota_reset_timezone": reset_window["timezone"],
        "seconds_until_reset": reset_window["seconds_until_reset"],
        "next_reset_utc": reset_window["next_reset_utc"].isoformat(),
        "voice_duration_seconds": voice_duration_seconds,
        "voice_duration_label": voice_duration_label,
        "api_charges_label": f"{cfg.currency_symbol}0.00 · {cfg.billing_status}",
        "billing_status": cfg.billing_status,
        "measured_requests": totals["measured_requests"],
        "estimated_requests": totals["estimated_requests"],
        "estimated": overall_estimated,
        "source": "sqlite",
        "thresholds": {
            "warn_percent": cfg.context_warn_threshold,
            "summarize_percent": cfg.context_summarize_threshold,
            "hard_limit_percent": cfg.context_hard_limit_threshold,
        },
        "note": (
            "Local tracking only reflects requests made through this app (not other apps "
            "sharing the same Google Cloud project). Unconfigured limits are never invented; "
            "verify current project quotas in Google AI Studio. Billing shows configuration "
            "status, not live billing telemetry."
        ),
    }


@dataclass(frozen=True)
class QuotaCheckResult:
    """Result of the local pre-flight RPM/RPD quota check."""

    allowed: bool
    code: str | None = None
    message: str | None = None
    retry_after_seconds: int = 0


def check_preflight_quota(
    *,
    model: str,
    now_utc: datetime | None = None,
    settings: Settings | None = None,
    db_path: Path | None = None,
) -> QuotaCheckResult:
    """Enforce locally configured RPM and RPD ceilings before calling the provider.

    Never auto-switches models; clearly advises waiting or manual selection.
    """
    summary = get_usage_summary(
        model=model,
        now_utc=now_utc,
        settings=settings,
        db_path=db_path,
    )

    # Check per-model usage if a specific limit is configured, else global local ceiling
    rpm_limit = summary["rpm_limit"]
    rpd_limit = summary["daily_request_limit"]
    model_usage = summary["active_model_usage"]

    rpm_used = int(model_usage["rpm_used"]) if model_usage else int(summary["rpm_used"])
    rpd_used = int(model_usage["daily_requests"]) if model_usage else int(summary["daily_requests"])

    if rpm_limit is not None and rpm_used >= rpm_limit:
        return QuotaCheckResult(
            allowed=False,
            code="local_rpm_limit",
            retry_after_seconds=60,
            message=(
                f"Local RPM ceiling reached ({rpm_used} / {rpm_limit} requests in the last 60s "
                f"for {model}). Wait a moment before retrying, adjust limits in Settings, or "
                "manually choose another model. Your selected model was not changed automatically."
            ),
        )

    if rpd_limit is not None and rpd_used >= rpd_limit:
        reset_label = summary["quota_reset_label"]
        return QuotaCheckResult(
            allowed=False,
            code="local_rpd_limit",
            retry_after_seconds=int(summary["seconds_until_reset"]),
            message=(
                f"Local daily request ceiling reached ({rpd_used} / {rpd_limit} since midnight "
                f"Pacific Time). Resets in {reset_label}. Adjust limits in Settings or manually "
                "choose another model. Your selected model was not changed automatically."
            ),
        )

    return QuotaCheckResult(allowed=True)
