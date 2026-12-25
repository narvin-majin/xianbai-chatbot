"""Single-owner authentication endpoints (setup, login, logout, status)."""

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_owner, resolve_session_owner_from_token
from app.auth.rate_limiter import login_rate_limiter
from app.auth.security import (
    constant_time_equals,
    generate_session_token,
    hash_password,
    hash_session_token,
    password_needs_rehash,
    verify_password,
)
from app.config import Settings, get_settings
from app.database.repository import (
    create_owner,
    create_session,
    delete_session_by_token_hash,
    get_active_session_owner,
    get_owner,
    update_owner_password_hash,
)
from app.voice.session_manager import voice_session_manager

router = APIRouter(prefix="/api/auth", tags=["auth"])


class OwnerSetupRequest(BaseModel):
    """One-time single-owner account creation request."""

    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=8, max_length=256)


class LoginRequest(BaseModel):
    """Owner login credentials."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-real-ip") or request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _set_session_cookie(response: Response, raw_token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )


def _clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
        path="/",
    )


@router.get("/status")
async def auth_status(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return whether initial owner setup is required and session state."""
    owner_record = get_owner()
    if owner_record is None:
        return {
            "setup_required": True,
            "authenticated": False,
            "owner": None,
        }

    raw_token = request.cookies.get(settings.session_cookie_name)
    session_owner = resolve_session_owner_from_token(raw_token)
    return {
        "setup_required": False,
        "authenticated": session_owner is not None,
        "owner": (
            {"username": session_owner["username"]}
            if session_owner is not None
            else None
        ),
    }


@router.post("/setup", status_code=status.HTTP_201_CREATED)
async def setup_owner(
    body: OwnerSetupRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Create the sole owner account once; permanently locked afterward."""
    if get_owner() is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner account already exists. Public registration is disabled.",
        )

    username = body.username.strip()
    if len(username) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username must be at least 2 characters.",
        )

    password_hash = hash_password(body.password)
    try:
        owner = create_owner(username=username, password_hash=password_hash)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner account already exists. Public registration is disabled.",
        ) from exc

    raw_token = generate_session_token()
    create_session(
        token_hash=hash_session_token(raw_token),
        owner_id=int(owner["id"]),
        ttl_hours=settings.session_ttl_hours,
        user_agent=request.headers.get("user-agent"),
    )
    _set_session_cookie(response, raw_token, settings)

    return {
        "authenticated": True,
        "owner": {"username": owner["username"]},
    }


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Authenticate the single owner account with Argon2id and rate limiting."""
    client_key = _client_key(request)
    allowed, retry_after = login_rate_limiter.check_allowed(
        client_key,
        max_attempts=settings.login_rate_limit_max_attempts,
        window_seconds=settings.login_rate_limit_window_seconds,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed login attempts. Try again in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )

    owner_record = get_owner()
    if owner_record is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Owner account has not been created yet.",
        )

    username_ok = constant_time_equals(body.username.strip(), str(owner_record["username"]))
    password_ok = verify_password(body.password, str(owner_record["password_hash"]))
    if not (username_ok and password_ok):
        login_rate_limiter.record_failure(
            client_key,
            window_seconds=settings.login_rate_limit_window_seconds,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    login_rate_limiter.reset(client_key)

    if password_needs_rehash(str(owner_record["password_hash"])):
        update_owner_password_hash(hash_password(body.password))

    raw_token = generate_session_token()
    create_session(
        token_hash=hash_session_token(raw_token),
        owner_id=int(owner_record["id"]),
        ttl_hours=settings.session_ttl_hours,
        user_agent=request.headers.get("user-agent"),
    )
    _set_session_cookie(response, raw_token, settings)

    return {
        "authenticated": True,
        "owner": {"username": owner_record["username"]},
    }


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, bool]:
    """Delete active session from SQLite, close any active voice socket, and clear cookie."""
    raw_token = request.cookies.get(settings.session_cookie_name)
    if raw_token:
        token_hash = hash_session_token(raw_token)
        session_info = get_active_session_owner(token_hash)
        delete_session_by_token_hash(token_hash)
        if session_info is not None:
            await voice_session_manager.revoke_session(str(session_info["session_id"]))
    _clear_session_cookie(response, settings)
    return {"authenticated": False}


@router.get("/me")
async def get_me(owner: dict[str, Any] = Depends(get_current_owner)) -> dict[str, Any]:
    """Return the authenticated owner profile."""
    return {
        "username": owner["username"],
        "expires_at": owner["expires_at"],
    }
