"""Google Gemini text-chat provider adapter using the official google-genai SDK."""

import asyncio
import math
import re
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.config import get_settings
from app.database.repository import get_attachments_by_ids
from app.files.markdown_tool import MarkdownToolError, write_markdown_artifact
from app.files.storage import is_provider_file_expired, read_stored_file_bytes
from app.providers.base import (
    AttachmentRef,
    ChatMessageInput,
    ModelInfo,
    ProviderAdapter,
    StreamEvent,
    UsageMetadata,
)
from app.providers.identity import build_system_instruction, resolve_owner_display_name

# Full Gemini free-tier text chat model catalog (strictly separate from Live Voice models)
GEMINI_MODEL_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "gemini-3.1-flash-lite",
        "label": "Gemini 3.1 Flash-Lite",
        "supports_vision": True,
        "supports_live_voice": False,
        "daily_limit": 500,
        "notes": "Default low-latency Flash-Lite chat model.",
    },
    {
        "id": "gemini-3.5-flash-lite",
        "label": "Gemini 3.5 Flash-Lite",
        "supports_vision": True,
        "supports_live_voice": False,
        "daily_limit": 500,
        "notes": "Fast high-quota Flash-Lite chat model.",
    },
    {
        "id": "gemma-4-31b-it",
        "label": "Gemma 4 31B",
        "supports_vision": False,
        "supports_live_voice": False,
        "daily_limit": 14400,
        "notes": "High-volume Gemma 4 31B chat model.",
    },
    {
        "id": "gemma-4-26b-a4b-it",
        "label": "Gemma 4 26B",
        "supports_vision": False,
        "supports_live_voice": False,
        "daily_limit": 14400,
        "notes": "High-volume Gemma 4 26B MoE chat model.",
    },
    {
        "id": "gemini-4-hydrogen",
        "label": "Gemini 4 Hydrogen",
        "supports_vision": True,
        "supports_live_voice": False,
        "daily_limit": 20,
        "notes": "Free-tier chat model.",
    },
    {
        "id": "gemini-helium",
        "label": "Gemini Helium",
        "supports_vision": True,
        "supports_live_voice": False,
        "daily_limit": 20,
        "notes": "Free-tier chat model.",
    },
    {
        "id": "gemini-3.8-flash",
        "label": "Gemini 3.8 Flash",
        "supports_vision": True,
        "supports_live_voice": False,
        "daily_limit": 20,
        "notes": "Balanced multimodal Flash model.",
    },
    {
        "id": "gemini-3.6-flash",
        "label": "Gemini 3.6 Flash",
        "supports_vision": True,
        "supports_live_voice": False,
        "daily_limit": 20,
        "notes": "Balanced multimodal Flash model.",
    },
    {
        "id": "gemini-3-flash-preview",
        "label": "Gemini 3 Flash",
        "supports_vision": True,
        "supports_live_voice": False,
        "daily_limit": 20,
        "notes": "Gemini 3 Flash preview chat model.",
    },
)

DEFAULT_SYSTEM_INSTRUCTION = (
    "You are a concise, helpful personal AI assistant. "
    "Format responses cleanly using GitHub-flavored Markdown and fenced code blocks when helpful. "
    "You have access to the full conversation history in this session. When the user asks to "
    "summarize 'this chat' or 'our conversation', summarize the prior messages directly without "
    "asking them to paste or upload the chat. "
    "Never ask the user for a filename when they ask to create a Markdown file. "
    "If they gave a filename, use it; otherwise choose a descriptive `.md` name "
    "(or omit `filename`) and call `write_markdown` immediately. "
    "Never pass an empty `content` string to `write_markdown`. "
    "CRITICAL: NEVER claim a Markdown file was created, saved, or generated (and never output "
    "'Created Markdown document ...') unless you actually invoked the `write_markdown` tool in this turn."
)

# Detects assistant text that claims a Markdown file was saved (or echoes tool meta text) without a tool call
_HALLUCINATED_FILE_CLAIM_RE = re.compile(
    r"(?is)("
    r"created\s+markdown\s+document\b"
    r"|\[tool\s+turn\b"
    r"|i(?:'ve|\s+have)?\s+(?:created|saved|generated|written)\s+(?:the\s+|a\s+)?(?:markdown\s+)?(?:file|document)\s+[^\n]*\.md\b"
    r"|(?:saved|written)\s+(?:it\s+)?(?:to|as)\s+`?[A-Za-z0-9_.-]+\.md`?"
    r")"
)

# Detects explicit user requests to create/generate/write/save a Markdown (.md) file
_USER_WANTS_MARKDOWN_FILE_RE = re.compile(
    r"(?is)\b(?:create|make|write|generate|save)\b.{0,40}\b(?:\.?md|markdown)\b.{0,20}\b(?:file|document|doc|notes?)\b"
    r"|\b(?:create|make|write|generate|save)\b.{0,40}\b[A-Za-z0-9_.-]+\.md\b"
    r"|\b(?:save|export)\b.{0,30}\b(?:as|to)\s+(?:a\s+)?(?:\.?md|markdown)\b"
)


def _looks_like_hallucinated_file_claim(text: str) -> bool:
    """Return True if prose claims a Markdown file was created without a tool call."""
    return bool(text and _HALLUCINATED_FILE_CLAIM_RE.search(text))


def _user_requested_markdown_file(text: str) -> bool:
    """Return True if the user's current prompt explicitly asks to create a `.md` file."""
    return bool(text and _USER_WANTS_MARKDOWN_FILE_RE.search(text))


def _summarize_saved_artifact(saved: dict[str, Any]) -> str:
    """Build a natural, non-stub summary referencing the saved Markdown artifact."""
    filename = str(saved["filename"])
    content = str(saved.get("content") or "")
    headings = [
        line.lstrip("#").strip()
        for line in content.splitlines()
        if line.strip().startswith("#")
    ]
    preview = headings[0] if headings else "your requested content"
    line_count = max(1, len([ln for ln in content.splitlines() if ln.strip()]))
    return (
        f"I've written **{preview}** and saved it to `{filename}` ({line_count} lines). "
        "You can preview or download it from the card above."
    )

WRITE_MARKDOWN_TOOL_DECLARATION = types.FunctionDeclaration(
    name="write_markdown",
    description=(
        "Save a generated Markdown (.md) document inside the application's sandboxed artifact directory. "
        "Only plain `.md` filenames without directory separators are permitted. "
        "If the user does not specify a filename or exact text, invent a descriptive `.md` filename, "
        "generate complete well-formatted Markdown content yourself, and call this tool immediately "
        "without asking for confirmation. Never pass empty content."
    ),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "filename": types.Schema(
                type=types.Type.STRING,
                description=(
                    "Optional `.md` filename. Use the exact filename if the user specified one; "
                    "otherwise either pick a short descriptive `.md` name yourself or omit it so "
                    "the server auto-generates one. Never ask the user for a filename."
                ),
            ),
            "content": types.Schema(
                type=types.Type.STRING,
                description=(
                    "Complete, non-empty UTF-8 Markdown document content. "
                    "Generate full well-structured content when not explicitly supplied; never pass an empty string."
                ),
            ),
        },
        required=["content"],
    ),
)


def _estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


def _sanitize_error_message(message: str, api_key: str) -> str:
    """Ensure API key secrets can never leak into SSE error messages or logs."""
    cleaned = message.strip() or "Unexpected Gemini provider error."
    if api_key:
        cleaned = cleaned.replace(api_key, "[REDACTED]")
    cleaned = re.sub(r"AIza[0-9A-Za-z_-]{20,}", "[REDACTED]", cleaned)
    return cleaned[:400]


def classify_gemini_error(exc: Exception, *, api_key: str = "") -> dict[str, Any]:
    """Map google-genai and network exceptions to structured SSE error payloads."""
    raw_message = _sanitize_error_message(str(exc), api_key)
    lower = raw_message.lower()

    status_code: int | None = None
    if isinstance(exc, genai_errors.APIError):
        status_code = getattr(exc, "code", None)

    if status_code == 429 or "resource_exhausted" in lower or "quota" in lower or "rate limit" in lower:
        return {
            "code": "rate_limited",
            "status_code": 429,
            "retryable": True,
            "message": (
                "Gemini rate limit or free-tier quota exceeded (HTTP 429). "
                "Wait a moment and retry, or manually choose another model. "
                "Your selected model was not changed automatically."
            ),
            "detail": raw_message,
        }

    if (
        status_code in (401, 403)
        or "api_key_invalid" in lower
        or "api key not valid" in lower
        or "permission_denied" in lower
    ):
        return {
            "code": "invalid_api_key",
            "status_code": status_code or 401,
            "retryable": False,
            "message": (
                "Gemini API authentication failed. Verify GEMINI_API_KEY in your .env file "
                "or switch PROVIDER_MODE=mock for offline use."
            ),
            "detail": raw_message,
        }

    if status_code == 404 or "not found" in lower or "not supported" in lower:
        return {
            "code": "model_unavailable",
            "status_code": 404,
            "retryable": False,
            "message": (
                "The selected Gemini model is unavailable for this API key/project. "
                "Please manually select another model from the dropdown."
            ),
            "detail": raw_message,
        }

    if isinstance(exc, (ConnectionError, TimeoutError, OSError)) or "timeout" in lower or "connect" in lower:
        return {
            "code": "network_error",
            "status_code": 503,
            "retryable": True,
            "message": (
                "Network error while reaching the Gemini API. "
                "Check your internet connection and retry."
            ),
            "detail": raw_message,
        }

    if isinstance(exc, genai_errors.ServerError) or (status_code is not None and status_code >= 500):
        return {
            "code": "provider_unavailable",
            "status_code": status_code or 502,
            "retryable": True,
            "message": "Gemini service is temporarily unavailable. Please retry shortly.",
            "detail": raw_message,
        }

    return {
        "code": "provider_error",
        "status_code": status_code or 500,
        "retryable": False,
        "message": f"Gemini error: {raw_message}",
    }


class GeminiProvider(ProviderAdapter):
    """Real Gemini text-chat adapter using `google-genai` async streaming."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str = "",
        default_model: str = "gemini-3.1-flash-lite",
        context_limit: int = 100_000,
        client: Any | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._default_model = default_model
        self._context_limit = context_limit
        self._client = client  # Optional injected client for offline unit tests
        self._models: list[ModelInfo] = [
            ModelInfo(
                id=item["id"],
                label=item["label"],
                provider=self.provider_name,
                tier="free-tier",
                context_window=context_limit,
                supports_streaming=True,
                supports_vision=item["supports_vision"],
                supports_live_voice=item["supports_live_voice"],
                is_default=default_model == item["id"],
                notes=item["notes"],
                category="chat",
                daily_limit=item.get("daily_limit"),
            )
            for item in GEMINI_MODEL_CATALOG
        ]

    @property
    def is_configured(self) -> bool:
        """Return True if an API key or injected test client is available."""
        return bool(self._api_key) or self._client is not None

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self._api_key:
            raise ValueError("GEMINI_API_KEY is not configured.")
        self._client = genai.Client(api_key=self._api_key)
        return self._client

    def list_models(self) -> list[ModelInfo]:
        """Return only the exact curated free-tier chat model shortlist."""
        return list(self._models)

    def validate_model(self, model_id: str) -> ModelInfo:
        for model in self._models:
            if model.id == model_id:
                return model
        supported = ", ".join(m.id for m in self._models)
        raise ValueError(f"Unsupported model '{model_id}'. Supported models: {supported}")

    def count_tokens(self, text: str, *, model: str) -> int:
        self.validate_model(model)
        return _estimate_tokens(text)

    async def health_check(self) -> dict[str, Any]:
        if not self.is_configured:
            return {
                "provider": self.provider_name,
                "status": "misconfigured",
                "configured": False,
                "offline": False,
                "default_model": self._default_model,
                "model_count": len(self._models),
                "error": "GEMINI_API_KEY is missing. Set it in .env or switch PROVIDER_MODE=mock.",
            }
        return {
            "provider": self.provider_name,
            "status": "ok",
            "configured": True,
            "offline": False,
            "default_model": self._default_model,
            "model_count": len(self._models),
        }

    def _build_attachment_parts(
        self,
        attachment_refs: list[AttachmentRef],
    ) -> list[types.Part]:
        """Convert uploaded attachment references into extracted text or multimodal image parts."""
        if not attachment_refs:
            return []

        uploads_dir = get_settings().uploads_dir
        db_records = {
            row["id"]: row
            for row in get_attachments_by_ids([ref.id for ref in attachment_refs])
        }

        parts: list[types.Part] = []
        for ref in attachment_refs:
            record = db_records.get(ref.id)
            if record is None:
                parts.append(types.Part.from_text(text=f"[Attachment metadata: {ref.filename}]"))
                continue

            content_type = str(record.get("content_type") or ref.content_type)
            filename = str(record.get("filename") or ref.filename)
            storage_path = str(record.get("storage_path") or "")
            extracted = record.get("extracted_text")

            if content_type.startswith("image/"):
                provider_uri = record.get("provider_file_uri")
                expires_at = record.get("provider_expires_at")
                if provider_uri and not is_provider_file_expired(expires_at):
                    parts.append(
                        types.Part.from_uri(
                            file_uri=str(provider_uri),
                            mime_type=content_type,
                        )
                    )
                elif storage_path and not storage_path.startswith("pending/"):
                    try:
                        img_bytes = read_stored_file_bytes(uploads_dir, storage_path)
                        parts.append(
                            types.Part.from_bytes(
                                data=img_bytes,
                                mime_type=content_type,
                            )
                        )
                    except (OSError, ValueError):
                        parts.append(
                            types.Part.from_text(text=f"[Image attachment unavailable on disk: {filename}]")
                        )
            elif extracted:
                parts.append(
                    types.Part.from_text(
                        text=f"### Attached file: {filename}\n\n{extracted}"
                    )
                )
            else:
                parts.append(
                    types.Part.from_text(
                        text=f"[Attached file: {filename} ({content_type}) — no extractable text found]"
                    )
                )

        return parts

    def _build_contents(
        self,
        messages: list[ChatMessageInput],
        attachments: list[AttachmentRef],
        *,
        model_name: str = "gemini-3.1-flash-lite",
        incognito: bool = False,
    ) -> tuple[list[types.Content], str]:
        owner_name = None if incognito else resolve_owner_display_name()
        base_instruction = build_system_instruction(
            model_name,
            mode="text",
            owner_name=owner_name,
            incognito=incognito,
        )
        system_parts: list[str] = [base_instruction]
        contents: list[types.Content] = []

        last_user_index = max(
            (i for i, m in enumerate(messages) if m.role == "user"),
            default=-1,
        )

        for idx, msg in enumerate(messages):
            if msg.role == "system":
                if msg.content.strip():
                    system_parts.append(msg.content.strip())
                continue

            role = "user" if msg.role == "user" else "model"
            parts: list[types.Part] = [types.Part.from_text(text=msg.content)]
            effective_atts = msg.attachments
            if idx == last_user_index and attachments:
                effective_atts = attachments
            if effective_atts and msg.role == "user":
                parts.extend(self._build_attachment_parts(effective_atts))

            contents.append(types.Content(role=role, parts=parts))

        if not contents:
            contents.append(
                types.Content(
                    role="user",
                    parts=[types.Part.from_text(text="Hello")],
                )
            )

        return contents, "\n\n".join(system_parts)

    async def delete_provider_file(self, provider_file_name: str) -> bool:
        """Delete a Gemini File API resource if configured; fail gracefully if expired."""
        if not provider_file_name or not self.is_configured:
            return False
        try:
            client = self._get_client()
            await client.aio.files.delete(name=provider_file_name)
            return True
        except Exception:
            return False

    async def summarize_text(
        self,
        *,
        text: str,
        model: str,
    ) -> tuple[str, int, int, bool]:
        """Summarize older conversation turns using the currently selected Gemini model."""
        model_info = self.validate_model(model)
        if not self.is_configured:
            raise RuntimeError("GEMINI_API_KEY is not configured for context summarization.")

        prompt = (
            "Summarize the following earlier conversation turns concisely while preserving "
            "key facts, decisions, filenames, user preferences, and open questions. "
            "Do not invent details.\n\n"
            f"{text}"
        )
        client = self._get_client()
        response = await client.aio.models.generate_content(
            model=model_info.id,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction="Produce a compact factual summary of prior chat turns.",
            ),
        )
        summary = (getattr(response, "text", None) or "").strip()
        if not summary:
            raise RuntimeError("Gemini returned an empty context summary.")

        meta = getattr(response, "usage_metadata", None)
        pt = getattr(meta, "prompt_token_count", None) if meta is not None else None
        ct = getattr(meta, "candidates_token_count", None) if meta is not None else None
        estimated = pt is None or ct is None
        in_tok = int(pt) if pt is not None else _estimate_tokens(prompt)
        out_tok = int(ct) if ct is not None else _estimate_tokens(summary)
        return summary, in_tok, out_tok, estimated

    async def stream_chat(
        self,
        *,
        messages: list[ChatMessageInput],
        model: str,
        conversation_id: str,
        attachments: list[AttachmentRef] | None = None,
        incognito: bool = False,
    ) -> AsyncIterator[StreamEvent]:
        model_info = self.validate_model(model)

        if not self.is_configured:
            yield StreamEvent(
                event="error",
                data={
                    "code": "missing_api_key",
                    "status_code": 503,
                    "retryable": False,
                    "message": (
                        "GEMINI_API_KEY is not set on the server. Add your free-tier key to .env "
                        "and restart the backend, or set PROVIDER_MODE=mock for offline mode."
                    ),
                },
            )
            return

        contents, system_instruction = self._build_contents(
            messages,
            [] if incognito else (attachments or []),
            model_name=model_info.id,
            incognito=incognito,
        )
        if incognito:
            system_instruction = (
                f"{system_instruction}\n\n"
                "Incognito mode is active: file saving (write_markdown) and persistent uploads "
                "are disabled. Never claim a file was saved to disk; write any requested Markdown "
                "directly in your response."
            )
            config = types.GenerateContentConfig(system_instruction=system_instruction)
        else:
            config = types.GenerateContentConfig(
                system_instruction=system_instruction,
                tools=[types.Tool(function_declarations=[WRITE_MARKDOWN_TOOL_DECLARATION])],
            )

        yield StreamEvent(
            event="meta",
            data={
                "conversation_id": conversation_id,
                "model": model_info.id,
                "model_label": model_info.label,
                "provider": self.provider_name,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "estimated": False,
            },
        )

        emitted_text_parts: list[str] = []
        emitted_artifact_ids: list[str] = []
        tool_calls_executed: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
        tool_errors: list[str] = []
        measured_prompt_tokens: int | None = None
        measured_output_tokens: int | None = None
        measured_total_tokens: int | None = None

        async def _consume_stream(
            *,
            req_contents: list[types.Content],
            req_config: types.GenerateContentConfig,
            buffer_text: bool = False,
        ) -> list[str]:
            nonlocal measured_prompt_tokens, measured_output_tokens, measured_total_tokens
            collected_text: list[str] = []
            client = self._get_client()
            stream = await client.aio.models.generate_content_stream(
                model=model_info.id,
                contents=req_contents,
                config=req_config,
            )

            async for chunk in stream:
                function_calls = getattr(chunk, "function_calls", None) or []
                for fc in function_calls:
                    if getattr(fc, "name", None) != "write_markdown":
                        continue
                    args = dict(getattr(fc, "args", None) or {})
                    try:
                        raw_filename = args.get("filename")
                        saved = write_markdown_artifact(
                            filename=str(raw_filename) if raw_filename is not None else None,
                            content=str(args.get("content") or ""),
                            conversation_id=conversation_id,
                        )
                        emitted_artifact_ids.append(saved["id"])
                        tool_calls_executed.append(("write_markdown", args, saved))
                        yield_payload = {
                            "id": saved["id"],
                            "filename": saved["filename"],
                            "mime_type": saved["mime_type"],
                            "size_bytes": saved["size_bytes"],
                            "content": saved["content"],
                            "download_url": saved["download_url"],
                            "storage_path": saved["filename"],
                        }
                        # Stash for caller to emit immediately
                        pending_artifacts.append(yield_payload)
                    except MarkdownToolError as tool_err:
                        tool_errors.append(str(tool_err))

                chunk_text = getattr(chunk, "text", None)
                if chunk_text:
                    collected_text.append(chunk_text)
                    if not buffer_text:
                        pending_tokens.append(chunk_text)

                meta = getattr(chunk, "usage_metadata", None)
                if meta is not None:
                    pt = getattr(meta, "prompt_token_count", None)
                    ct = getattr(meta, "candidates_token_count", None)
                    tt = getattr(meta, "total_token_count", None)
                    if pt is not None:
                        measured_prompt_tokens = int(pt)
                    if ct is not None:
                        measured_output_tokens = int(ct)
                    if tt is not None:
                        measured_total_tokens = int(tt)

            return collected_text

        pending_artifacts: list[dict[str, Any]] = []
        pending_tokens: list[str] = []

        try:
            # Stream chunks while holding back a short prefix that looks like a bare file-creation stub
            client = self._get_client()
            active_contents = contents
            active_config = config
            try:
                stream = await client.aio.models.generate_content_stream(
                    model=model_info.id,
                    contents=active_contents,
                    config=active_config,
                )
            except Exception as start_exc:
                err_lower = str(start_exc).lower()
                is_gemma = model_info.id.lower().startswith("gemma-")
                sys_inst_rejected = (
                    "developer instruction" in err_lower
                    or "system instruction" in err_lower
                    or "system_instruction" in err_lower
                )
                if is_gemma and sys_inst_rejected:
                    # Graceful Gemma fallback: prepend identity/instructions to first user turn
                    fallback_contents = list(contents)
                    first_user_idx = next(
                        (i for i, c in enumerate(fallback_contents) if c.role == "user"),
                        None,
                    )
                    if first_user_idx is not None:
                        existing_parts = list(fallback_contents[first_user_idx].parts or [])
                        fallback_contents[first_user_idx] = types.Content(
                            role="user",
                            parts=[
                                types.Part.from_text(text=f"[Instructions]\n{system_instruction}\n\n"),
                                *existing_parts,
                            ],
                        )
                    else:
                        fallback_contents.insert(
                            0,
                            types.Content(
                                role="user",
                                parts=[types.Part.from_text(text=system_instruction)],
                            ),
                        )
                    active_contents = fallback_contents
                    active_config = types.GenerateContentConfig()
                    stream = await client.aio.models.generate_content_stream(
                        model=model_info.id,
                        contents=active_contents,
                        config=active_config,
                    )
                else:
                    raise

            buffered_prefix: list[str] = []
            holding_prefix = True
            turn_text_parts: list[str] = []

            async for chunk in stream:
                function_calls = [] if incognito else (getattr(chunk, "function_calls", None) or [])
                for fc in function_calls:
                    if getattr(fc, "name", None) != "write_markdown":
                        continue
                    args = dict(getattr(fc, "args", None) or {})
                    try:
                        raw_filename = args.get("filename")
                        saved = write_markdown_artifact(
                            filename=str(raw_filename) if raw_filename is not None else None,
                            content=str(args.get("content") or ""),
                            conversation_id=conversation_id,
                        )
                        emitted_artifact_ids.append(saved["id"])
                        tool_calls_executed.append(("write_markdown", args, saved))
                        yield StreamEvent(
                            event="artifact",
                            data={
                                "id": saved["id"],
                                "filename": saved["filename"],
                                "mime_type": saved["mime_type"],
                                "size_bytes": saved["size_bytes"],
                                "content": saved["content"],
                                "download_url": saved["download_url"],
                                "storage_path": saved["filename"],
                            },
                        )
                    except MarkdownToolError as tool_err:
                        warning = f"\n\n> Could not save Markdown file: {tool_err}"
                        tool_errors.append(str(tool_err))
                        emitted_text_parts.append(warning)
                        yield StreamEvent(event="token", data={"delta": warning})

                chunk_text = getattr(chunk, "text", None)
                if chunk_text:
                    turn_text_parts.append(chunk_text)
                    if emitted_artifact_ids:
                        if buffered_prefix:
                            flushed = "".join(buffered_prefix)
                            buffered_prefix.clear()
                            holding_prefix = False
                            emitted_text_parts.append(flushed)
                            yield StreamEvent(event="token", data={"delta": flushed})
                        emitted_text_parts.append(chunk_text)
                        yield StreamEvent(event="token", data={"delta": chunk_text})
                    elif holding_prefix:
                        buffered_prefix.append(chunk_text)
                        joined_prefix = "".join(buffered_prefix)
                        lower_prefix = joined_prefix.lstrip().lower()
                        suspicious = any(
                            lower_prefix.startswith(p)
                            or p.startswith(lower_prefix)
                            for p in (
                                "created markdown document",
                                "[tool turn",
                                "i've created",
                                "i have created",
                                "i've saved",
                                "i have saved",
                                "saved to",
                                "saved as",
                            )
                        )
                        if not suspicious:
                            holding_prefix = False
                            buffered_prefix.clear()
                            emitted_text_parts.append(joined_prefix)
                            yield StreamEvent(event="token", data={"delta": joined_prefix})
                    else:
                        emitted_text_parts.append(chunk_text)
                        yield StreamEvent(event="token", data={"delta": chunk_text})

                meta = getattr(chunk, "usage_metadata", None)
                if meta is not None:
                    pt = getattr(meta, "prompt_token_count", None)
                    ct = getattr(meta, "candidates_token_count", None)
                    tt = getattr(meta, "total_token_count", None)
                    if pt is not None:
                        measured_prompt_tokens = int(pt)
                    if ct is not None:
                        measured_output_tokens = int(ct)
                    if tt is not None:
                        measured_total_tokens = int(tt)

            turn_full_text = "".join(turn_text_parts)
            last_user_text = next(
                (m.content for m in reversed(messages) if m.role == "user"),
                "",
            )
            should_force_write_markdown = (
                not incognito
                and not emitted_artifact_ids
                and not tool_errors
                and (
                    _user_requested_markdown_file(last_user_text)
                    or _looks_like_hallucinated_file_claim(turn_full_text)
                )
            )

            # Safety net: force write_markdown retry ONCE when user explicitly asked for a .md file
            # OR the model hallucinated creating one / parroted bracketed tool text
            if should_force_write_markdown:
                forced_config = types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    tools=[types.Tool(function_declarations=[WRITE_MARKDOWN_TOOL_DECLARATION])],
                    tool_config=types.ToolConfig(
                        function_calling_config=types.FunctionCallingConfig(
                            mode="ANY",
                            allowed_function_names=["write_markdown"],
                        )
                    ),
                )
                retry_text = await _consume_stream(
                    req_contents=contents,
                    req_config=forced_config,
                    buffer_text=True,
                )
                for art_payload in pending_artifacts:
                    yield StreamEvent(event="artifact", data=art_payload)
                pending_artifacts.clear()

                if not emitted_artifact_ids:
                    yield StreamEvent(
                        event="error",
                        data={
                            "code": "tool_call_missing",
                            "status_code": 502,
                            "retryable": True,
                            "message": (
                                "The model claimed a Markdown file was created without invoking "
                                "`write_markdown` even after retry. No file was saved — please try again."
                            ),
                        },
                    )
                    return

                # Emit any text from retry or build a natural summary (never a bare stub)
                if retry_text:
                    joined_retry = "".join(retry_text)
                    emitted_text_parts.append(joined_retry)
                    yield StreamEvent(event="token", data={"delta": joined_retry})
                else:
                    summary_msg = _summarize_saved_artifact(tool_calls_executed[-1][2])
                    emitted_text_parts.append(summary_msg)
                    yield StreamEvent(event="token", data={"delta": summary_msg})
                buffered_prefix.clear()
            else:
                # Flush any benign held prefix
                if buffered_prefix:
                    flushed = "".join(buffered_prefix)
                    buffered_prefix.clear()
                    emitted_text_parts.append(flushed)
                    yield StreamEvent(event="token", data={"delta": flushed})

                # Complete tool-call round-trip via FunctionResponse when model only emitted tool call
                if tool_calls_executed and not emitted_text_parts:
                    model_fc_parts = [
                        types.Part.from_function_call(name=name, args=args)
                        for name, args, _saved in tool_calls_executed
                    ]
                    response_parts = [
                        types.Part.from_function_response(
                            name=name,
                            response={
                                "status": "saved",
                                "filename": saved["filename"],
                                "size_bytes": saved["size_bytes"],
                            },
                        )
                        for name, _args, saved in tool_calls_executed
                    ]
                    followup_contents = [
                        *contents,
                        types.Content(role="model", parts=model_fc_parts),
                        types.Content(role="user", parts=response_parts),
                    ]
                    followup_text: list[str] = []
                    try:
                        followup_text = await _consume_stream(
                            req_contents=followup_contents,
                            req_config=config,
                            buffer_text=True,
                        )
                    except Exception:
                        followup_text = []

                    summary = "".join(followup_text).strip() or _summarize_saved_artifact(
                        tool_calls_executed[-1][2]
                    )
                    emitted_text_parts.append(summary)
                    yield StreamEvent(event="token", data={"delta": summary})

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            error_payload = classify_gemini_error(exc, api_key=self._api_key)
            yield StreamEvent(event="error", data=error_payload)
            return

        full_text = "".join(emitted_text_parts)
        estimated = measured_prompt_tokens is None or measured_output_tokens is None
        input_tokens = (
            measured_prompt_tokens
            if measured_prompt_tokens is not None
            else sum(_estimate_tokens(m.content) for m in messages)
        )
        output_tokens = (
            measured_output_tokens
            if measured_output_tokens is not None
            else _estimate_tokens(full_text)
        )
        total_tokens = (
            measured_total_tokens
            if measured_total_tokens is not None
            else input_tokens + output_tokens
        )

        usage = UsageMetadata(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            context_used=min(self._context_limit, total_tokens),
            context_limit=self._context_limit,
            estimated=estimated,
            provider_model=model_info.id,
        )
        yield StreamEvent(event="usage", data=usage.model_dump())
        yield StreamEvent(
            event="done",
            data={
                "conversation_id": conversation_id,
                "model": model_info.id,
                "artifact_ids": emitted_artifact_ids,
                "finish_reason": "stop",
            },
        )
