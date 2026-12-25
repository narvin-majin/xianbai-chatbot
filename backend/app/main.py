"""FastAPI application entrypoint for Personal AI Chatbot V1.0."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, chat, conversations, files, health, models, settings as settings_api, usage, voice
from app.auth.security import hash_password
from app.config import get_settings
from app.database.db import init_database
from app.database.repository import (
    create_owner,
    get_owner,
    seed_demo_conversations_if_empty,
)


def _bootstrap_database() -> None:
    """Initialize SQLite schema, optional env owner account, and optional demo seed."""
    cfg = get_settings()
    init_database(cfg.sqlite_path)

    if cfg.owner_password.strip() and get_owner(cfg.sqlite_path) is None:
        create_owner(
            username=cfg.owner_username.strip() or "owner",
            password_hash=hash_password(cfg.owner_password),
            db_path=cfg.sqlite_path,
        )

    if cfg.seed_demo_conversations:
        seed_demo_conversations_if_empty(cfg.sqlite_path)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Run startup database initialization before serving requests."""
    _bootstrap_database()
    yield


def create_app(*, bootstrap: bool = False) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = get_settings()
    if bootstrap:
        _bootstrap_database()

    app = FastAPI(
        title=f"{cfg.app_name} API",
        version=cfg.app_version,
        description=(
            "Lightweight, secure, quota-aware personal AI chatbot backend. "
            "Phase 2 adds single-owner Argon2id auth and SQLite persistence."
        ),
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    if cfg.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origin_list,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["*"],
        )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(settings_api.router)
    app.include_router(models.router)
    app.include_router(usage.router)
    app.include_router(conversations.router)
    app.include_router(files.router)
    app.include_router(voice.router)
    app.include_router(chat.router)

    return app


app = create_app()
