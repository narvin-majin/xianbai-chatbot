"""Per-model Pacific-Time daily RPD quota tracking backed by SQLite."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.config import Settings, get_settings
from app.database.db import get_connection
from app.database.repository import get_setting, set_setting

PT_TZ = ZoneInfo("America/Los_Angeles")
SETTING_SELECTED_LIVE_MODEL = "selected_live_model"
SETTING_DEFAULT_CHAT_MODEL = "default_chat_model"
SETTING_MODEL_DAILY_LIMITS = "model_daily_limits_override"

DEFAULT_CHAT_MODEL_ID = "gemini-3.1-flash-lite"
DEFAULT_VOICE_MODEL_ID = "gemini-4-live"

# Default free-tier per-model daily RPD limits (None = Unlimited)
DEFAULT_MODEL_DAILY_LIMITS: dict[str, int | None] = {
    "gemini-3.1-flash-lite": 500,
    "gemini-3.5-flash-lite": 500,
    "gemma-4-31b-it": 14400,
    "gemma-4-26b-a4b-it": 14400,
    "gemini-4-hydrogen": 20,
    "gemini-helium": 20,
    "gemini-3.8-flash": 20,
    "gemini-3.6-flash": 20,
    "gemini-3-flash-preview": 20,
    "gemini-4-live": None,
    "gemini-3.8-live": None,
    "gemini-3.8-live-extended-thinking": None,
    "gemini-3.1-flash-live-preview": None,
}

LIVE_MODEL_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "gemini-4-live",
        "label": "Gemini 4 Live",
        "category": "live",
        "daily_limit": None,
        "supports_vision": False,
        "supports_live_voice": True,
        "notes": "Real-time bidirectional Live Voice model.",
    },
    {
        "id": "gemini-3.8-live",
        "label": "Gemini 3.8 Live",
        "category": "live",
        "daily_limit": None,
        "supports_vision": False,
        "supports_live_voice": True,
        "notes": "Real-time bidirectional Live Voice model.",
    },
    {
        "id": "gemini-3.8-live-extended-thinking",
        "label": "Gemini 3.8 Live Thinking",
        "category": "live",
        "daily_limit": None,
        "supports_vision": False,
        "supports_live_voice": True,
        "notes": "Extended-thinking Live Voice model.",
    },
    {
        "id": "gemini-3.1-flash-live-preview",
        "label": "Gemini 3 Flash Live",
        "category": "live",
        "daily_limit": None,
        "supports_vision": False,
        "supports_live_voice": True,
        "notes": "Low-latency Live Voice preview model.",
    },
)

LEGACY_REMOVED_CHAT_MODELS = frozenset(
    {"gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro"}
)
LEGACY_REMOVED_LIVE_MODELS = frozenset({"gemini-live-1", "gemini-live-duplex-1"})


def get_current_pt_date(now_utc: datetime | None = None) -> str:
    """Return current Pacific Time calendar date (`YYYY-MM-DD`)."""
    ref = (now_utc or datetime.now(timezone.utc)).astimezone(PT_TZ)
    return ref.strftime("%Y-%m-%d")


def get_next_pt_reset_iso(now_utc: datetime | None = None) -> str:
    """Return ISO-8601 UTC timestamp for next midnight Pacific Time (DST-aware)."""
    ref = (now_utc or datetime.now(timezone.utc)).astimezone(PT_TZ)
    next_day = ref.date() + timedelta(days=1)
    next_midnight = datetime(next_day.year, next_day.month, next_day.day, 0, 0, 0, tzinfo=PT_TZ)
    return next_midnight.astimezone(timezone.utc).isoformat()


def get_model_daily_limit_overrides(db_path: Path | None = None) -> dict[str, int | None]:
    """Load persisted per-model daily limit overrides (None/0 => Unlimited)."""
    raw = get_setting(SETTING_MODEL_DAILY_LIMITS, db_path=db_path)
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(parsed, dict):
        return {}

    overrides: dict[str, int | None] = {}
    for model_id, val in parsed.items():
        key = str(model_id).strip()
        if not key:
            continue
        if val is None or val == "" or val == 0:
            overrides[key] = None
        else:
            try:
                num = int(val)
                overrides[key] = num if num > 0 else None
            except (TypeError, ValueError):
                continue
    return overrides


def save_model_daily_limit_overrides(
    updates: dict[str, int | None],
    *,
    db_path: Path | None = None,
) -> dict[str, int | None]:
    """Merge and persist per-model daily limit overrides (`None` or `0` => Unlimited)."""
    current = get_model_daily_limit_overrides(db_path=db_path)
    for model_id, val in updates.items():
        key = str(model_id).strip()
        if not key:
            continue
        if val is None or val <= 0:
            current[key] = None
        else:
            current[key] = int(val)
    set_setting(SETTING_MODEL_DAILY_LIMITS, json.dumps(current), db_path=db_path)
    return current


def resolve_effective_daily_limit(
    model_id: str,
    *,
    default_limit: int | None = None,
    overrides: dict[str, int | None] | None = None,
    db_path: Path | None = None,
) -> int | None:
    """Resolve effective daily limit: SQLite override > explicit default > catalog default."""
    ov = overrides if overrides is not None else get_model_daily_limit_overrides(db_path=db_path)
    if model_id in ov:
        return ov[model_id]
    if default_limit is not None:
        return default_limit
    if model_id in DEFAULT_MODEL_DAILY_LIMITS:
        return DEFAULT_MODEL_DAILY_LIMITS[model_id]
    return None


def record_model_request(
    model_id: str,
    *,
    db_path: Path | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Increment today's Pacific-Time request counter for `model_id` by 1."""
    pt_date = get_current_pt_date(now_utc)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO model_daily_usage (pt_date, model_id, requests_used, exhausted_by_api)
            VALUES (?, ?, 1, 0)
            ON CONFLICT(pt_date, model_id) DO UPDATE SET
                requests_used = requests_used + 1
            """,
            (pt_date, model_id),
        )
    return get_model_quota_status(model_id, db_path=db_path, now_utc=now_utc)


def mark_model_exhausted(
    model_id: str,
    *,
    db_path: Path | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Mark `(pt_date, model_id)` as exhausted after an upstream daily HTTP 429."""
    pt_date = get_current_pt_date(now_utc)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO model_daily_usage (pt_date, model_id, requests_used, exhausted_by_api)
            VALUES (?, ?, 0, 1)
            ON CONFLICT(pt_date, model_id) DO UPDATE SET
                exhausted_by_api = 1
            """,
            (pt_date, model_id),
        )
    return get_model_quota_status(model_id, db_path=db_path, now_utc=now_utc)


def set_model_daily_used(
    model_id: str,
    used_count: int,
    *,
    clear_exhausted: bool = True,
    db_path: Path | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Manually sync today's `requests_used` count to match Google AI Studio."""
    pt_date = get_current_pt_date(now_utc)
    clamped = max(0, int(used_count))
    with get_connection(db_path) as conn:
        if clear_exhausted:
            conn.execute(
                """
                INSERT INTO model_daily_usage (pt_date, model_id, requests_used, exhausted_by_api)
                VALUES (?, ?, ?, 0)
                ON CONFLICT(pt_date, model_id) DO UPDATE SET
                    requests_used = excluded.requests_used,
                    exhausted_by_api = 0
                """,
                (pt_date, model_id, clamped),
            )
        else:
            conn.execute(
                """
                INSERT INTO model_daily_usage (pt_date, model_id, requests_used, exhausted_by_api)
                VALUES (?, ?, ?, 0)
                ON CONFLICT(pt_date, model_id) DO UPDATE SET
                    requests_used = excluded.requests_used
                """,
                (pt_date, model_id, clamped),
            )
    return get_model_quota_status(model_id, db_path=db_path, now_utc=now_utc)


def get_model_quota_status(
    model_id: str,
    *,
    default_limit: int | None = None,
    overrides: dict[str, int | None] | None = None,
    db_path: Path | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Compute live `(used_today, daily_limit, remaining_today, exhausted, resets_at_pt)`."""
    pt_date = get_current_pt_date(now_utc)
    resets_at_pt = get_next_pt_reset_iso(now_utc)
    daily_limit = resolve_effective_daily_limit(
        model_id,
        default_limit=default_limit,
        overrides=overrides,
        db_path=db_path,
    )

    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT requests_used, exhausted_by_api
            FROM model_daily_usage
            WHERE pt_date = ? AND model_id = ?
            """,
            (pt_date, model_id),
        ).fetchone()

    used_today = int(row["requests_used"]) if row else 0
    exhausted_by_api = bool(row["exhausted_by_api"]) if row else False
    remaining_today = None if daily_limit is None else max(0, daily_limit - used_today)
    exhausted = exhausted_by_api or (daily_limit is not None and used_today >= daily_limit)

    return {
        "model_id": model_id,
        "pt_date": pt_date,
        "used_today": used_today,
        "daily_limit": daily_limit,
        "remaining_today": remaining_today,
        "exhausted": exhausted,
        "exhausted_by_api": exhausted_by_api,
        "resets_at_pt": resets_at_pt,
    }


def get_default_chat_model(
    settings: Settings | None = None,
    db_path: Path | None = None,
) -> str:
    """Return persisted Default Chat Model, auto-migrating removed legacy 2.5 IDs."""
    cfg = settings or get_settings()
    fallback = (
        cfg.default_model
        if cfg.default_model and cfg.default_model not in LEGACY_REMOVED_CHAT_MODELS
        else DEFAULT_CHAT_MODEL_ID
    )
    stored = get_setting(SETTING_DEFAULT_CHAT_MODEL, db_path=db_path)
    if stored and stored.strip():
        clean = stored.strip()
        if clean in LEGACY_REMOVED_CHAT_MODELS:
            set_setting(SETTING_DEFAULT_CHAT_MODEL, DEFAULT_CHAT_MODEL_ID, db_path=db_path)
            set_setting("selected_model", DEFAULT_CHAT_MODEL_ID, db_path=db_path)
            return DEFAULT_CHAT_MODEL_ID
        return clean
    legacy = get_setting("selected_model", db_path=db_path)
    if legacy and legacy.strip():
        clean = legacy.strip()
        if clean in LEGACY_REMOVED_CHAT_MODELS:
            set_setting(SETTING_DEFAULT_CHAT_MODEL, DEFAULT_CHAT_MODEL_ID, db_path=db_path)
            set_setting("selected_model", DEFAULT_CHAT_MODEL_ID, db_path=db_path)
            return DEFAULT_CHAT_MODEL_ID
        return clean
    return fallback


def get_selected_live_model(
    settings: Settings | None = None,
    db_path: Path | None = None,
) -> str:
    """Return persisted Default Voice Model, auto-migrating removed legacy Live IDs."""
    cfg = settings or get_settings()
    valid_live = list_live_model_ids()
    stored_v2 = get_setting("default_voice_model", db_path=db_path)
    if stored_v2 and stored_v2.strip():
        clean = stored_v2.strip()
        if clean in valid_live:
            return clean
        if clean in LEGACY_REMOVED_LIVE_MODELS:
            set_setting("default_voice_model", DEFAULT_VOICE_MODEL_ID, db_path=db_path)
            set_setting(SETTING_SELECTED_LIVE_MODEL, DEFAULT_VOICE_MODEL_ID, db_path=db_path)
            return DEFAULT_VOICE_MODEL_ID
    stored = get_setting(SETTING_SELECTED_LIVE_MODEL, db_path=db_path)
    if stored and stored.strip():
        clean = stored.strip()
        if clean in valid_live:
            return clean
        if clean in LEGACY_REMOVED_LIVE_MODELS:
            set_setting("default_voice_model", DEFAULT_VOICE_MODEL_ID, db_path=db_path)
            set_setting(SETTING_SELECTED_LIVE_MODEL, DEFAULT_VOICE_MODEL_ID, db_path=db_path)
            return DEFAULT_VOICE_MODEL_ID
    return cfg.gemini_live_model if cfg.gemini_live_model in valid_live else DEFAULT_VOICE_MODEL_ID


def list_live_model_ids() -> set[str]:
    return {item["id"] for item in LIVE_MODEL_CATALOG}


def enrich_model_dict(
    base: dict[str, Any],
    *,
    overrides: dict[str, int | None] | None = None,
    db_path: Path | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Attach live Pacific-Time quota fields onto a serialized model dictionary."""
    model_id = str(base["id"])
    quota = get_model_quota_status(
        model_id,
        default_limit=base.get("daily_limit"),
        overrides=overrides,
        db_path=db_path,
        now_utc=now_utc,
    )
    enriched = dict(base)
    enriched["category"] = base.get("category") or "chat"
    enriched["used_today"] = quota["used_today"]
    enriched["daily_limit"] = quota["daily_limit"]
    enriched["remaining_today"] = quota["remaining_today"]
    enriched["exhausted"] = quota["exhausted"]
    enriched["resets_at_pt"] = quota["resets_at_pt"]
    return enriched


def build_live_model_dicts(
    *,
    provider_mode: str,
    selected_live_model: str,
    context_limit: int = 100_000,
    overrides: dict[str, int | None] | None = None,
    db_path: Path | None = None,
    now_utc: datetime | None = None,
) -> list[dict[str, Any]]:
    """Return quota-enriched Live Voice models for Settings and Live Voice UI."""
    tier = "mock" if provider_mode == "mock" else "free-tier"
    items: list[dict[str, Any]] = []
    for entry in LIVE_MODEL_CATALOG:
        base = {
            "id": entry["id"],
            "label": entry["label"],
            "provider": provider_mode,
            "tier": tier,
            "context_window": context_limit,
            "supports_streaming": True,
            "supports_vision": False,
            "supports_live_voice": True,
            "is_default": entry["id"] == selected_live_model,
            "notes": entry["notes"],
            "category": "live",
            "daily_limit": entry["daily_limit"],
        }
        items.append(
            enrich_model_dict(base, overrides=overrides, db_path=db_path, now_utc=now_utc)
        )
    return items
