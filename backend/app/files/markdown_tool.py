"""Sandboxed write_markdown tool restricted strictly to the artifacts directory."""

import os
import re
import uuid
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.database.repository import save_artifact

MAX_MARKDOWN_BYTES = 2 * 1024 * 1024  # 2 MB cap per generated Markdown artifact


class MarkdownToolError(ValueError):
    """Raised when write_markdown input violates sandbox or filename rules."""


def sanitize_markdown_filename(raw_filename: str) -> str:
    """Validate and sanitize a `.md` filename while blocking traversal/absolute paths."""
    if not raw_filename or not raw_filename.strip():
        raise MarkdownToolError("Filename is required.")

    candidate = raw_filename.strip()
    if "\x00" in candidate:
        raise MarkdownToolError("Filename contains invalid null byte.")
    if candidate.startswith("/") or candidate.startswith("\\"):
        raise MarkdownToolError("Absolute paths are not allowed in write_markdown.")
    if "/" in candidate or "\\" in candidate or ".." in candidate:
        raise MarkdownToolError("Path traversal characters are not allowed in write_markdown.")
    if re.match(r"^[A-Za-z]:", candidate):
        raise MarkdownToolError("Drive-prefixed paths are not allowed in write_markdown.")

    if not candidate.lower().endswith(".md"):
        raise MarkdownToolError("Only Markdown (.md) files may be generated.")

    stem = candidate[:-3]
    clean_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("._-")
    if not clean_stem:
        raise MarkdownToolError("Filename must contain alphanumeric characters.")
    return f"{clean_stem[:64]}.md"


def _create_unique_artifact_file(artifacts_dir: Path, desired_filename: str, content_bytes: bytes) -> tuple[str, Path]:
    """Write exclusively without overwriting existing files (auto-suffixes `_2`, `_3`, ...)."""
    base_resolved = artifacts_dir.resolve()
    stem = desired_filename[:-3]

    for suffix_num in range(1, 500):
        candidate_name = desired_filename if suffix_num == 1 else f"{stem}_{suffix_num}.md"
        candidate_path = base_resolved / candidate_name

        if candidate_path.is_symlink():
            raise MarkdownToolError("Refusing to write to a symlink inside artifacts directory.")
        if candidate_path.resolve().parent != base_resolved:
            raise MarkdownToolError("Artifact path escapes artifacts directory.")

        try:
            fd = os.open(
                str(candidate_path),
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o644,
            )
        except FileExistsError:
            continue

        with os.fdopen(fd, "wb") as handle:
            handle.write(content_bytes)
        return candidate_name, candidate_path

    raise MarkdownToolError("Too many existing artifacts with the same filename.")


def generate_markdown_filename(content: str) -> str:
    """Derive a clean lowercase snake_case `.md` filename from heading or opening words."""
    source_line = ""
    for raw_line in content.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            source_line = stripped.lstrip("#").strip()
            break
        if not source_line:
            source_line = stripped

    words = re.findall(r"[A-Za-z0-9]+", source_line.lower())
    if words:
        slug_parts: list[str] = []
        total_len = 0
        for word in words[:6]:
            added = len(word) + (1 if slug_parts else 0)
            if total_len + added > 40:
                break
            slug_parts.append(word)
            total_len += added
        slug = "_".join(slug_parts) if slug_parts else words[0][:40]
        return f"{slug}.md"

    return "document.md"


def write_markdown_artifact(
    *,
    filename: str | None = None,
    content: str,
    conversation_id: str,
    message_id: str | None = None,
    artifact_id: str | None = None,
    artifacts_dir: Path | None = None,
) -> dict[str, Any]:
    """Controlled `write_markdown` implementation restricted to `artifacts_dir`."""
    if not isinstance(content, str) or not content.strip():
        raise MarkdownToolError("Markdown content must not be empty.")
    content_bytes = content.encode("utf-8")
    if len(content_bytes) > MAX_MARKDOWN_BYTES:
        raise MarkdownToolError("Markdown artifact exceeds 2 MB limit.")

    if filename is None or not str(filename).strip():
        safe_name = generate_markdown_filename(content)
    else:
        safe_name = sanitize_markdown_filename(str(filename))

    target_dir = artifacts_dir if artifacts_dir is not None else get_settings().artifacts_dir
    target_dir.mkdir(parents=True, exist_ok=True)

    actual_filename, written_path = _create_unique_artifact_file(
        target_dir,
        safe_name,
        content_bytes,
    )

    art_id = artifact_id or f"art-{uuid.uuid4().hex[:12]}"
    try:
        saved = save_artifact(
            artifact_id=art_id,
            conversation_id=conversation_id,
            message_id=message_id,
            filename=actual_filename,
            content=content,
            mime_type="text/markdown",
            storage_path=actual_filename,
        )
    except Exception:
        # Roll back the newly created file so disk and SQLite never diverge
        written_path.unlink(missing_ok=True)
        raise
    return saved
