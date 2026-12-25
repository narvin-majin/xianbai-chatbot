"""Offline Phase 5 tests: file validation, pypdf, multimodal parts, write_markdown, cascade delete."""

import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient
from pypdf import PdfWriter

from app.config import get_settings
from app.database.db import get_connection, init_database
from app.database.repository import (
    create_conversation,
    get_attachment,
    update_attachment_provider_file,
)
from app.files.markdown_tool import MarkdownToolError, write_markdown_artifact
from app.files.storage import is_provider_file_expired
from app.providers.base import AttachmentRef, ChatMessageInput
from app.providers.gemini_provider import GeminiProvider
from app.providers.registry import get_provider

# Minimal valid 1x1 PNG bytes
TINY_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _make_pdf_bytes_with_text(text: str) -> bytes:
    """Create a tiny valid PDF containing readable text for pypdf extraction tests."""
    # Hand-crafted minimal valid PDF with Helvetica text stream
    safe_text = text.replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({safe_text}) Tj ET".encode("latin-1")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
        ),
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode("ascii")
        + stream
        + b"\nendstream endobj\n",
    ]
    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj)
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return buf.getvalue()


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


async def test_upload_valid_pdf_txt_csv_png_and_previews(auth_client: AsyncClient) -> None:
    pdf_bytes = _make_pdf_bytes_with_text("DBMS Normalization 3NF BCNF")
    resp = await auth_client.post(
        "/api/files/upload",
        data={"conversation_id": "conv-uploads"},
        files=[
            ("files", ("notes.pdf", pdf_bytes, "application/pdf")),
            ("files", ("todo.txt", b"Prepare viva questions", "text/plain")),
            ("files", ("data.csv", b"name,score\nAlice,95\n", "text/csv")),
            ("files", ("diagram.png", TINY_PNG, "image/png")),
        ],
    )
    assert resp.status_code == 201, resp.text
    attachments = resp.json()["attachments"]
    assert len(attachments) == 4

    by_name = {a["filename"]: a for a in attachments}
    assert by_name["notes.pdf"]["extracted_chars"] > 0
    assert by_name["diagram.png"]["is_image"] is True

    # Document preview returns extracted text JSON
    pdf_preview = await auth_client.get(by_name["notes.pdf"]["preview_url"])
    assert pdf_preview.status_code == 200
    assert "DBMS Normalization 3NF BCNF" in pdf_preview.json()["preview_text"]

    # Image preview returns raw image bytes with nosniff
    img_preview = await auth_client.get(by_name["diagram.png"]["preview_url"])
    assert img_preview.status_code == 200
    assert img_preview.headers["content-type"] == "image/png"
    assert img_preview.headers["x-content-type-options"] == "nosniff"
    assert img_preview.content == TINY_PNG

    # Blank PDF created via PdfWriter still validates cleanly
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    blank_buf = io.BytesIO()
    writer.write(blank_buf)
    blank_resp = await auth_client.post(
        "/api/files/upload",
        data={"conversation_id": "conv-uploads"},
        files=[("files", ("blank.pdf", blank_buf.getvalue(), "application/pdf"))],
    )
    assert blank_resp.status_code == 201


async def test_upload_rejects_bad_extension_spoofed_magic_oversize_and_count(
    auth_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Disallowed extension
    bad_ext = await auth_client.post(
        "/api/files/upload",
        data={"conversation_id": "conv-bad-files"},
        files=[("files", ("evil.exe", b"MZbinary", "application/octet-stream"))],
    )
    assert bad_ext.status_code == 400
    assert "Unsupported file type" in bad_ext.json()["detail"]

    # Spoofed magic bytes (text renamed to .pdf)
    spoof_pdf = await auth_client.post(
        "/api/files/upload",
        data={"conversation_id": "conv-bad-files"},
        files=[("files", ("fake.pdf", b"not really a pdf", "application/pdf"))],
    )
    assert spoof_pdf.status_code == 400
    assert "PDF header" in spoof_pdf.json()["detail"]

    # Mismatched MIME type
    bad_mime = await auth_client.post(
        "/api/files/upload",
        data={"conversation_id": "conv-bad-files"},
        files=[("files", ("photo.png", TINY_PNG, "text/plain"))],
    )
    assert bad_mime.status_code == 400
    assert "MIME type" in bad_mime.json()["detail"]

    # Too many files (>5)
    six_files = [("files", (f"f{i}.txt", b"ok", "text/plain")) for i in range(6)]
    too_many = await auth_client.post(
        "/api/files/upload",
        data={"conversation_id": "conv-bad-files"},
        files=six_files,
    )
    assert too_many.status_code == 400
    assert "Maximum 5 files" in too_many.json()["detail"]

    # Oversize file (>10 MB default)
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "1")
    get_settings.cache_clear()
    too_big = await auth_client.post(
        "/api/files/upload",
        data={"conversation_id": "conv-bad-files"},
        files=[("files", ("big.txt", b"a" * (1024 * 1024 + 10), "text/plain"))],
    )
    assert too_big.status_code == 413


def test_write_markdown_sandbox_blocks_traversal_and_prevents_overwrite(tmp_path: Path) -> None:
    init_database()
    artifacts_dir = tmp_path / "artifacts"
    create_conversation(conversation_id="conv-md", title="Markdown test")

    # Block traversal, absolute paths, and non-.md extensions
    for bad_name in ("../escape.md", "/etc/passwd.md", "sub/notes.md", "script.py", "notes.txt"):
        with pytest.raises(MarkdownToolError):
            write_markdown_artifact(
                filename=bad_name,
                content="# Test",
                conversation_id="conv-md",
                artifacts_dir=artifacts_dir,
            )

    # First write creates DBMS_notes.md; second auto-suffixes without overwriting!
    first = write_markdown_artifact(
        filename="DBMS_notes.md",
        content="# Version 1",
        conversation_id="conv-md",
        artifacts_dir=artifacts_dir,
    )
    second = write_markdown_artifact(
        filename="DBMS_notes.md",
        content="# Version 2",
        conversation_id="conv-md",
        artifacts_dir=artifacts_dir,
    )
    assert first["filename"] == "DBMS_notes.md"
    assert second["filename"] == "DBMS_notes_2.md"
    assert (artifacts_dir / "DBMS_notes.md").read_text() == "# Version 1"
    assert (artifacts_dir / "DBMS_notes_2.md").read_text() == "# Version 2"

    # Symlink rejection
    outside = tmp_path / "outside.md"
    outside.write_text("secret")
    link = artifacts_dir / "evil.md"
    link.symlink_to(outside)
    with pytest.raises(MarkdownToolError, match="symlink"):
        write_markdown_artifact(
            filename="evil.md",
            content="# Attempt",
            conversation_id="conv-md",
            artifacts_dir=artifacts_dir,
        )


async def test_gemini_multimodal_attachments_and_write_markdown_tool(
    auth_client: AsyncClient,
) -> None:
    # Upload a PDF and a PNG into the conversation
    upload_resp = await auth_client.post(
        "/api/files/upload",
        data={"conversation_id": "conv-mm"},
        files=[
            ("files", ("unit1.pdf", _make_pdf_bytes_with_text("ACID transactions"), "application/pdf")),
            ("files", ("er.png", TINY_PNG, "image/png")),
        ],
    )
    assert upload_resp.status_code == 201
    uploaded = upload_resp.json()["attachments"]
    att_refs = [
        AttachmentRef(
            id=a["id"],
            filename=a["filename"],
            content_type=a["content_type"],
            size_bytes=a["size_bytes"],
        )
        for a in uploaded
    ]

    # Mark PNG provider URI as expired -> must fall back to local disk bytes!
    png_id = next(a["id"] for a in uploaded if a["is_image"])
    expired_ts = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    update_attachment_provider_file(
        attachment_id=png_id,
        provider_file_uri="https://generativelanguage.googleapis.com/expired",
        provider_file_name="files/expired-123",
        provider_expires_at=expired_ts,
    )
    assert is_provider_file_expired(expired_ts) is True

    captured: list[dict] = []

    class _FakeModels:
        async def generate_content_stream(self, **kwargs):
            captured.append(kwargs)

            async def _gen():
                yield SimpleNamespace(
                    text="Here is your summary.",
                    function_calls=[
                        SimpleNamespace(
                            name="write_markdown",
                            args={"filename": "ER_Summary.md", "content": "# ER Summary\n\n- ACID"},
                        )
                    ],
                    usage_metadata=SimpleNamespace(
                        prompt_token_count=40,
                        candidates_token_count=15,
                        total_token_count=55,
                    ),
                )

            return _gen()

    fake_provider = GeminiProvider(
        api_key="fake-key",
        client=SimpleNamespace(aio=SimpleNamespace(models=_FakeModels())),
    )

    events = [
        e
        async for e in fake_provider.stream_chat(
            messages=[ChatMessageInput(role="user", content="Summarize these files")],
            model="gemini-2.5-flash",
            conversation_id="conv-mm",
            attachments=att_refs,
        )
    ]

    assert len(captured) == 1
    sent_parts = captured[0]["contents"][0].parts
    # Should contain: prompt text + extracted PDF text + inline PNG bytes
    assert any("ACID transactions" in (getattr(p, "text", None) or "") for p in sent_parts)
    assert any(getattr(p, "inline_data", None) is not None for p in sent_parts)
    assert captured[0]["config"].tools is not None

    art_event = next(e.data for e in events if e.event == "artifact")
    assert art_event["filename"] == "ER_Summary.md"
    assert (get_settings().artifacts_dir / "ER_Summary.md").is_file()


async def test_delete_conversation_cascades_disk_files_and_provider_cleanup(
    auth_client: AsyncClient,
) -> None:
    upload_resp = await auth_client.post(
        "/api/files/upload",
        data={"conversation_id": "conv-del"},
        files=[("files", ("temp.txt", b"Delete me", "text/plain"))],
    )
    assert upload_resp.status_code == 201
    att_id = upload_resp.json()["attachments"][0]["id"]
    att_record = get_attachment(att_id)
    assert att_record is not None
    upload_path = get_settings().uploads_dir / att_record["storage_path"]
    assert upload_path.is_file()

    # Attach mock provider file name to verify cleanup hook runs gracefully
    update_attachment_provider_file(
        attachment_id=att_id,
        provider_file_uri="https://generativelanguage.googleapis.com/files/abc",
        provider_file_name="files/abc",
        provider_expires_at=(datetime.now(timezone.utc) + timedelta(hours=24)).isoformat(),
    )

    # Create a generated .md artifact file on disk too
    art = write_markdown_artifact(
        filename="delete_me.md",
        content="# Cleanup test",
        conversation_id="conv-del",
    )
    art_path = get_settings().artifacts_dir / art["filename"]
    assert art_path.is_file()

    # Override provider with mocked delete_provider_file
    app = auth_client._transport.app  # type: ignore[attr-defined]
    mock_provider = get_provider()
    mock_delete = AsyncMock(return_value=True)
    mock_provider.delete_provider_file = mock_delete  # type: ignore[method-assign]
    app.dependency_overrides[get_provider] = lambda: mock_provider
    try:
        del_resp = await auth_client.delete("/api/conversations/conv-del")
        assert del_resp.status_code == 204
    finally:
        app.dependency_overrides.clear()

    assert not upload_path.exists()
    assert not art_path.exists()
    mock_delete.assert_awaited_once_with("files/abc")

    with get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) AS c FROM attachments WHERE conversation_id = 'conv-del'").fetchone()["c"] == 0
        assert conn.execute("SELECT COUNT(*) AS c FROM artifacts WHERE conversation_id = 'conv-del'").fetchone()["c"] == 0


async def test_gemini_write_markdown_prompt_and_schema_guidance() -> None:
    captured: list[dict] = []

    class _FakeModels:
        async def generate_content_stream(self, **kwargs):
            captured.append(kwargs)

            async def _gen():
                yield SimpleNamespace(text="Done", function_calls=None, usage_metadata=None)

            return _gen()

    provider = GeminiProvider(
        api_key="fake-key",
        client=SimpleNamespace(aio=SimpleNamespace(models=_FakeModels())),
    )
    _events = [
        e
        async for e in provider.stream_chat(
            messages=[ChatMessageInput(role="user", content="create a md file with english quotes")],
            model="gemini-2.5-flash-lite",
            conversation_id="conv-quotes",
        )
    ]

    assert len(captured) == 2
    config = captured[0]["config"]
    sys_instruction = str(config.system_instruction)
    assert "Never ask the user for a filename" in sys_instruction
    assert "omit `filename`" in sys_instruction
    assert "Never pass an empty `content` string" in sys_instruction
    assert "full conversation history" in sys_instruction
    assert "summarize 'this chat'" in sys_instruction

    decl = config.tools[0].function_declarations[0]
    assert decl.name == "write_markdown"
    assert "without asking" in (decl.description or "")
    assert "Never pass empty content" in (decl.description or "")
    assert list(decl.parameters.required) == ["content"]
    assert "Never ask the user for a filename" in (
        decl.parameters.properties["filename"].description or ""
    )
    assert "non-empty" in (decl.parameters.properties["content"].description or "")


async def test_gemini_hallucinated_file_claim_triggers_forced_retry_and_error_on_repeat(
    tmp_path: Path,
) -> None:
    init_database()
    create_conversation(conversation_id="conv-halluc", title="Quotes")

    # Case 1: first call hallucinates stub -> retry forces write_markdown and succeeds
    calls_ok: list[dict] = []

    class _RetrySucceedsModels:
        async def generate_content_stream(self, **kwargs):
            calls_ok.append(kwargs)
            attempt = len(calls_ok)

            async def _gen():
                if attempt == 1:
                    yield SimpleNamespace(
                        text="Created Markdown document japanese_quotes.md.",
                        function_calls=None,
                        usage_metadata=None,
                    )
                else:
                    yield SimpleNamespace(
                        text="",
                        function_calls=[
                            SimpleNamespace(
                                name="write_markdown",
                                args={
                                    "filename": "japanese_quotes.md",
                                    "content": "# Japanese Quotes\n\n- Fall seven times, stand up eight.",
                                },
                            )
                        ],
                        usage_metadata=SimpleNamespace(
                            prompt_token_count=20,
                            candidates_token_count=18,
                            total_token_count=38,
                        ),
                    )

            return _gen()

    provider_ok = GeminiProvider(
        api_key="fake-key",
        client=SimpleNamespace(aio=SimpleNamespace(models=_RetrySucceedsModels())),
    )
    events_ok = [
        e
        async for e in provider_ok.stream_chat(
            messages=[
                ChatMessageInput(
                    role="assistant",
                    content="Created Markdown document `english_quotes.md`.",
                ),
                ChatMessageInput(
                    role="user",
                    content="create a md file with japanese quotes",
                ),
            ],
            model="gemini-2.5-flash-lite",
            conversation_id="conv-halluc",
        )
    ]

    assert len(calls_ok) == 2
    # Assistant history MUST remain plain text — never inject bracketed meta-instructions
    hist_text = calls_ok[0]["contents"][0].parts[0].text
    assert hist_text == "Created Markdown document `english_quotes.md`."
    assert "[Tool turn" not in hist_text

    # Second call MUST force write_markdown via FunctionCallingConfig(mode=ANY)
    fc_cfg = calls_ok[1]["config"].tool_config.function_calling_config
    assert str(fc_cfg.mode).endswith("ANY")
    assert list(fc_cfg.allowed_function_names) == ["write_markdown"]

    art_event = next(e.data for e in events_ok if e.event == "artifact")
    assert art_event["filename"] == "japanese_quotes.md"
    assert (get_settings().artifacts_dir / "japanese_quotes.md").is_file()
    token_text = "".join(e.data["delta"] for e in events_ok if e.event == "token")
    assert "Created Markdown document" not in token_text
    assert "japanese_quotes.md" in token_text

    # Case 2: both first call and forced retry skip tool -> return explicit error, never fake success
    calls_fail: list[dict] = []

    class _RetryFailsModels:
        async def generate_content_stream(self, **kwargs):
            calls_fail.append(kwargs)

            async def _gen():
                yield SimpleNamespace(
                    text="Created Markdown document fake_quotes.md.",
                    function_calls=None,
                    usage_metadata=None,
                )

            return _gen()

    provider_fail = GeminiProvider(
        api_key="fake-key",
        client=SimpleNamespace(aio=SimpleNamespace(models=_RetryFailsModels())),
    )
    events_fail = [
        e
        async for e in provider_fail.stream_chat(
            messages=[ChatMessageInput(role="user", content="create another md file")],
            model="gemini-2.5-flash-lite",
            conversation_id="conv-halluc",
        )
    ]

    assert len(calls_fail) == 2
    assert not any(e.event == "artifact" for e in events_fail)
    assert not any(e.event == "done" for e in events_fail)
    err = next(e.data for e in events_fail if e.event == "error")
    assert err["code"] == "tool_call_missing"


async def test_gemini_write_markdown_completes_function_response_roundtrip() -> None:
    init_database()
    create_conversation(conversation_id="conv-rt", title="Roundtrip")
    captured: list[dict] = []

    class _RoundtripModels:
        async def generate_content_stream(self, **kwargs):
            captured.append(kwargs)
            attempt = len(captured)

            async def _gen():
                if attempt == 1:
                    yield SimpleNamespace(
                        text="",
                        function_calls=[
                            SimpleNamespace(
                                name="write_markdown",
                                args={
                                    "filename": "stoic_quotes.md",
                                    "content": "# Stoic Quotes\n\n- Amor fati.",
                                },
                            )
                        ],
                        usage_metadata=None,
                    )
                else:
                    yield SimpleNamespace(
                        text="Saved a collection of Stoic quotes to `stoic_quotes.md`.",
                        function_calls=None,
                        usage_metadata=SimpleNamespace(
                            prompt_token_count=30,
                            candidates_token_count=12,
                            total_token_count=42,
                        ),
                    )

            return _gen()

    provider = GeminiProvider(
        api_key="fake-key",
        client=SimpleNamespace(aio=SimpleNamespace(models=_RoundtripModels())),
    )
    events = [
        e
        async for e in provider.stream_chat(
            messages=[ChatMessageInput(role="user", content="create a md file of stoic quotes")],
            model="gemini-2.5-flash-lite",
            conversation_id="conv-rt",
        )
    ]

    assert len(captured) == 2
    followup_contents = captured[1]["contents"]
    assert followup_contents[-2].role == "model"
    assert followup_contents[-2].parts[0].function_call.name == "write_markdown"
    assert followup_contents[-1].role == "user"
    assert followup_contents[-1].parts[0].function_response.name == "write_markdown"
    assert followup_contents[-1].parts[0].function_response.response["status"] == "saved"

    tokens = "".join(e.data["delta"] for e in events if e.event == "token")
    assert "Saved a collection of Stoic quotes" in tokens
    assert any(e.event == "artifact" for e in events)


async def test_gemini_user_intent_forces_write_markdown_even_without_stub_claim() -> None:
    init_database()
    create_conversation(conversation_id="conv-intent", title="Intent test")
    calls: list[dict] = []

    class _IntentModels:
        async def generate_content_stream(self, **kwargs):
            calls.append(kwargs)
            attempt = len(calls)

            async def _gen():
                if attempt == 1:
                    # First attempt parrots bracketed text / ignores tool
                    yield SimpleNamespace(
                        text="[Tool turn completed earlier via write_markdown: saved japanese_quotes.md.]",
                        function_calls=None,
                        usage_metadata=None,
                    )
                else:
                    yield SimpleNamespace(
                        text="",
                        function_calls=[
                            SimpleNamespace(
                                name="write_markdown",
                                args={
                                    "filename": "japanese_quote.md",
                                    "content": "# Japanese Quote\n\n> Fall seven times, stand up eight.",
                                },
                            )
                        ],
                        usage_metadata=None,
                    )

            return _gen()

    provider = GeminiProvider(
        api_key="fake-key",
        client=SimpleNamespace(aio=SimpleNamespace(models=_IntentModels())),
    )
    events = [
        e
        async for e in provider.stream_chat(
            messages=[
                ChatMessageInput(
                    role="user",
                    content="create a md file with a single japanese quotes in it",
                )
            ],
            model="gemini-2.5-flash-lite",
            conversation_id="conv-intent",
        )
    ]

    assert len(calls) == 2
    fc_cfg = calls[1]["config"].tool_config.function_calling_config
    assert str(fc_cfg.mode).endswith("ANY")
    assert list(fc_cfg.allowed_function_names) == ["write_markdown"]

    art = next(e.data for e in events if e.event == "artifact")
    assert art["filename"] == "japanese_quote.md"
    emitted_text = "".join(e.data["delta"] for e in events if e.event == "token")
    assert "[Tool turn" not in emitted_text


def test_write_markdown_autogenerates_filename_when_omitted(tmp_path: Path) -> None:
    init_database()
    artifacts_dir = tmp_path / "artifacts"
    create_conversation(conversation_id="conv-auto-name", title="Auto name")

    # Heading-based auto filename
    first = write_markdown_artifact(
        filename=None,
        content="# Japanese Quote\n\n> Fall seven times, stand up eight.",
        conversation_id="conv-auto-name",
        artifacts_dir=artifacts_dir,
    )
    assert first["filename"] == "japanese_quote.md"
    assert (artifacts_dir / "japanese_quote.md").is_file()

    # Whitespace filename triggers auto-suffix without overwriting
    second = write_markdown_artifact(
        filename="   ",
        content="# Japanese Quote\n\n> Perseverance wins.",
        conversation_id="conv-auto-name",
        artifacts_dir=artifacts_dir,
    )
    assert second["filename"] == "japanese_quote_2.md"

    # Opening words fallback when no heading exists
    third = write_markdown_artifact(
        filename=None,
        content="Quick study notes for operating systems exam",
        conversation_id="conv-auto-name",
        artifacts_dir=artifacts_dir,
    )
    assert third["filename"] == "quick_study_notes_for_operating_systems.md"

    # Ultimate fallback to document.md when no ASCII alphanumerics exist
    fourth = write_markdown_artifact(
        filename=None,
        content="日本語の名言",
        conversation_id="conv-auto-name",
        artifacts_dir=artifacts_dir,
    )
    assert fourth["filename"] == "document.md"


def test_write_markdown_rolls_back_disk_file_on_db_error(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import app.files.markdown_tool as markdown_tool_mod

    init_database()
    artifacts_dir = tmp_path / "rollback_artifacts"

    def _boom(**_kwargs):
        raise RuntimeError("Simulated SQLite failure")

    monkeypatch.setattr(markdown_tool_mod, "save_artifact", _boom)

    with pytest.raises(RuntimeError, match="Simulated SQLite failure"):
        write_markdown_artifact(
            filename="should_rollback.md",
            content="# Rollback test\nMust be deleted on DB error.",
            conversation_id="conv-missing",
            artifacts_dir=artifacts_dir,
        )

    assert list(artifacts_dir.glob("*")) == []


async def test_incognito_blocks_uploads_attachments_and_write_markdown_tools(
    auth_client: AsyncClient,
) -> None:
    from app.database.repository import get_conversation

    # (a) Upload endpoint rejects Incognito uploads with zero DB/disk writes
    resp = await auth_client.post(
        "/api/files/upload",
        data={"conversation_id": "incognito-session", "incognito": "true"},
        files={"files": ("secret.txt", b"do not save", "text/plain")},
    )
    assert resp.status_code == 400
    assert get_conversation("incognito-session") is None
    assert list(get_settings().uploads_dir.glob("*")) == []

    # (b) Chat stream rejects attachments in Incognito mode
    att_resp = await auth_client.post(
        "/api/chat/stream",
        json={
            "conversation_id": "incognito-session",
            "model": "gemini-2.5-flash-lite",
            "incognito": True,
            "messages": [{"role": "user", "content": "Read attached file"}],
            "attachments": [{"id": "att-1", "filename": "secret.txt", "content_type": "text/plain", "size_bytes": 11}],
        },
    )
    assert att_resp.status_code == 400

    # (c) MockProvider emits ZERO artifact events & writes zero DB/disk records in Incognito
    stream_resp = await auth_client.post(
        "/api/chat/stream",
        json={
            "conversation_id": "incognito-md-test",
            "model": "gemini-2.5-flash-lite",
            "incognito": True,
            "messages": [{"role": "user", "content": "Summarise my DBMS notes and create a Markdown file."}],
        },
    )
    assert stream_resp.status_code == 200
    assert "event: artifact" not in stream_resp.text
    assert get_conversation("incognito-md-test") is None
    assert list(get_settings().artifacts_dir.glob("*")) == []

    # (d) GeminiProvider omits write_markdown tool declarations entirely in Incognito mode
    captured: list[dict] = []

    class _FakeModels:
        async def generate_content_stream(self, **kwargs):
            captured.append(kwargs)

            async def _gen():
                yield SimpleNamespace(text="Inline markdown reply", function_calls=None, usage_metadata=None)

            return _gen()

    provider = GeminiProvider(
        api_key="fake-key",
        client=SimpleNamespace(aio=SimpleNamespace(models=_FakeModels())),
    )
    events = [
        e
        async for e in provider.stream_chat(
            messages=[ChatMessageInput(role="user", content="create a md file with english quotes")],
            model="gemini-2.5-flash-lite",
            conversation_id="incognito-gemini",
            incognito=True,
        )
    ]
    assert len(captured) == 1  # No forced write_markdown retry
    cfg = captured[0]["config"]
    assert not getattr(cfg, "tools", None)
    assert not any(e.event == "artifact" for e in events)
