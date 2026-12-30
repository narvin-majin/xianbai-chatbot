"""Tests for Phase 2 single-owner Argon2id auth, rate limits, and SQLite persistence."""

from httpx import ASGITransport, AsyncClient

from app.auth.dependencies import resolve_session_owner_from_token
from app.config import get_settings
from app.database.db import get_connection
from app.main import create_app


async def test_all_required_sqlite_tables_exist(client: AsyncClient) -> None:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    table_names = {row["name"] for row in rows}
    expected = {
        "conversations",
        "messages",
        "attachments",
        "context_summaries",
        "owner",
        "sessions",
        "api_usage",
        "settings",
        "artifacts",
    }
    assert expected.issubset(table_names)


async def test_protected_endpoints_require_authentication(client: AsyncClient) -> None:
    for method, path in [
        ("GET", "/api/models"),
        ("GET", "/api/usage"),
        ("GET", "/api/conversations"),
        ("GET", "/api/settings"),
        ("GET", "/api/auth/me"),
        ("GET", "/api/artifacts/mock-dbms-notes/download"),
    ]:
        resp = await client.request(method, path)
        assert resp.status_code == 401, f"Expected 401 for {method} {path}, got {resp.status_code}"

    stream_resp = await client.post(
        "/api/chat/stream",
        json={
            "conversation_id": "conv-unauth",
            "messages": [{"role": "user", "content": "hi"}],
        },
    )
    assert stream_resp.status_code == 401


async def test_single_owner_setup_argon2id_and_no_public_registration(client: AsyncClient) -> None:
    status_before = await client.get("/api/auth/status")
    assert status_before.status_code == 200
    assert status_before.json() == {
        "setup_required": True,
        "authenticated": False,
        "owner": None,
    }

    setup_resp = await client.post(
        "/api/auth/setup",
        json={"username": "narvin", "password": "SuperSecretPassword!9"},
    )
    assert setup_resp.status_code == 201
    set_cookie = setup_resp.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie

    # Password in SQLite must be an Argon2id hash, never plaintext
    with get_connection() as conn:
        owner_row = conn.execute("SELECT username, password_hash FROM owner WHERE id = 1").fetchone()
    assert owner_row["username"] == "narvin"
    assert owner_row["password_hash"].startswith("$argon2id$")
    assert "SuperSecretPassword" not in owner_row["password_hash"]

    # Raw cookie token must NOT be stored verbatim in sessions table
    raw_token = client.cookies.get(get_settings().session_cookie_name)
    assert raw_token is not None
    with get_connection() as conn:
        sess_row = conn.execute("SELECT token_hash FROM sessions").fetchone()
    assert sess_row["token_hash"] != raw_token
    assert resolve_session_owner_from_token(raw_token) is not None

    # Second setup attempt is permanently forbidden (single-owner policy)
    second_setup = await client.post(
        "/api/auth/setup",
        json={"username": "intruder", "password": "AnotherPassword!1"},
    )
    assert second_setup.status_code == 403

    # Authenticated /me works, logout invalidates session in SQLite
    me_resp = await client.get("/api/auth/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["username"] == "narvin"

    logout_resp = await client.post("/api/auth/logout")
    assert logout_resp.status_code == 200
    assert logout_resp.json()["authenticated"] is False
    assert resolve_session_owner_from_token(raw_token) is None

    after_logout = await client.get("/api/auth/me")
    assert after_logout.status_code == 401


async def test_login_rate_limiting_blocks_after_repeated_failures(client: AsyncClient) -> None:
    await client.post(
        "/api/auth/setup",
        json={"username": "narvin", "password": "CorrectPassword123!"},
    )
    await client.post("/api/auth/logout")

    for _ in range(5):
        bad = await client.post(
            "/api/auth/login",
            json={"username": "narvin", "password": "wrong"},
        )
        assert bad.status_code == 401

    limited = await client.post(
        "/api/auth/login",
        json={"username": "narvin", "password": "wrong"},
    )
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) >= 1


async def test_conversation_crud_search_and_cascade_delete(auth_client: AsyncClient) -> None:
    created = await auth_client.post(
        "/api/conversations",
        json={"title": "OS scheduling", "model": "gemini-3.8-flash"},
    )
    assert created.status_code == 201
    conv_id = created.json()["id"]

    # Stream a message that emits a Markdown artifact into this conversation
    stream_resp = await auth_client.post(
        "/api/chat/stream",
        json={
            "conversation_id": conv_id,
            "model": "gemini-3.8-flash",
            "messages": [{"role": "user", "content": "Create notes about round robin in markdown"}],
        },
    )
    assert stream_resp.status_code == 200

    # Rename conversation
    renamed = await auth_client.patch(
        f"/api/conversations/{conv_id}",
        json={"title": "OS CPU Scheduling"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "OS CPU Scheduling"

    # Search by title
    search_resp = await auth_client.get("/api/conversations", params={"q": "CPU Scheduling"})
    assert search_resp.status_code == 200
    assert [c["id"] for c in search_resp.json()["conversations"]] == [conv_id]

    # Simulate container restart by instantiating a brand new FastAPI app on same SQLite DB
    restarted_app = create_app(bootstrap=True)
    async with AsyncClient(
        transport=ASGITransport(app=restarted_app),
        base_url="http://testserver",
        cookies=auth_client.cookies,
    ) as restarted_client:
        fetched = await restarted_client.get(f"/api/conversations/{conv_id}")
        assert fetched.status_code == 200
        msgs = fetched.json()["messages"]
        assert len(msgs) == 2
        assert msgs[0]["role"] == "user"
        assert msgs[1]["role"] == "assistant"
        assert len(msgs[1].get("artifacts", [])) == 1

    # Regenerate replaces trailing assistant message without duplicating user turn
    regen_resp = await auth_client.post(
        "/api/chat/stream",
        json={
            "conversation_id": conv_id,
            "model": "gemini-4-hydrogen",
            "regenerate": True,
            "messages": [{"role": "user", "content": "Create notes about round robin in markdown"}],
        },
    )
    assert regen_resp.status_code == 200
    after_regen = await auth_client.get(f"/api/conversations/{conv_id}")
    assert len(after_regen.json()["messages"]) == 2
    assert after_regen.json()["messages"][1]["model"] == "gemini-4-hydrogen"

    # Delete cascades to messages and artifacts
    del_resp = await auth_client.delete(f"/api/conversations/{conv_id}")
    assert del_resp.status_code == 204
    with get_connection() as conn:
        msg_cnt = conn.execute(
            "SELECT COUNT(*) AS c FROM messages WHERE conversation_id = ?", (conv_id,)
        ).fetchone()["c"]
        art_cnt = conn.execute(
            "SELECT COUNT(*) AS c FROM artifacts WHERE conversation_id = ?", (conv_id,)
        ).fetchone()["c"]
    assert msg_cnt == 0
    assert art_cnt == 0


async def test_settings_persistence_and_model_validation(auth_client: AsyncClient) -> None:
    initial = await auth_client.get("/api/settings")
    assert initial.status_code == 200
    assert initial.json()["selected_model"] == "gemini-3.1-flash-lite"

    updated = await auth_client.patch(
        "/api/settings",
        json={"selected_model": "gemini-4-hydrogen"},
    )
    assert updated.status_code == 200
    assert updated.json()["selected_model"] == "gemini-4-hydrogen"

    invalid = await auth_client.patch(
        "/api/settings",
        json={"selected_model": "nonexistent-model"},
    )
    assert invalid.status_code == 400


async def test_demo_chats_never_reseed_after_deletion_and_default_off(
    monkeypatch,
    tmp_path,
) -> None:
    from app.database.repository import (
        delete_conversation,
        get_setting,
        list_conversations,
        seed_demo_conversations_if_empty,
    )

    # Default with env unset (and no local .env) must NOT seed demo data
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SEED_DEMO_CONVERSATIONS", raising=False)
    monkeypatch.delenv("SEED_DEMO_DATA", raising=False)
    db_file = tmp_path / "noseed.sqlite3"
    monkeypatch.setenv("SQLITE_PATH", str(db_file))
    get_settings.cache_clear()
    create_app(bootstrap=True)
    assert list_conversations(db_path=db_file) == []

    # Explicit one-time seed sets demo_seeded="true"; deleting all + re-calling NEVER re-seeds
    assert seed_demo_conversations_if_empty(db_path=db_file) is True
    assert get_setting("demo_seeded", db_path=db_file) == "true"
    seeded = list_conversations(db_path=db_file)
    assert len(seeded) == 4
    for conv in seeded:
        delete_conversation(conv["id"], db_path=db_file)
    assert list_conversations(db_path=db_file) == []

    assert seed_demo_conversations_if_empty(db_path=db_file) is False
    assert list_conversations(db_path=db_file) == []
