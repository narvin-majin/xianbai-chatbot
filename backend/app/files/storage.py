"""Validated file uploads, magic-byte checks, pypdf text extraction, and safe cleanup."""

import io
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from pypdf import PdfReader

from app.config import get_settings

MAX_EXTRACTED_CHARS = 120_000
MAX_PREVIEW_CHARS = 24_000

# Strict extension -> (canonical MIME, allowed client-declared MIMEs)
ALLOWED_EXTENSIONS: dict[str, tuple[str, set[str]]] = {
    ".pdf": ("application/pdf", {"application/pdf", "application/octet-stream", ""}),
    ".txt": ("text/plain", {"text/plain", "application/octet-stream", ""}),
    ".md": ("text/markdown", {"text/markdown", "text/x-markdown", "text/plain", "application/octet-stream", ""}),
    ".csv": ("text/csv", {"text/csv", "application/csv", "text/plain", "application/vnd.ms-excel", "application/octet-stream", ""}),
    ".png": ("image/png", {"image/png", "application/octet-stream", ""}),
    ".jpg": ("image/jpeg", {"image/jpeg", "image/pjpeg", "application/octet-stream", ""}),
    ".jpeg": ("image/jpeg", {"image/jpeg", "image/pjpeg", "application/octet-stream", ""}),
    ".webp": ("image/webp", {"image/webp", "application/octet-stream", ""}),
}


class FileValidationError(ValueError):
    """Raised when an uploaded file fails extension, MIME, magic-byte, or size validation."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def sanitize_display_filename(raw_name: str) -> str:
    """Strip paths and unsafe control characters from an uploaded filename."""
    base = raw_name.replace("\\", "/").split("/")[-1]
    base = re.sub(r"[\x00-\x1f\x7f\"<>:|?*]+", "_", base).strip(" .")
    if not base:
        return "attachment"
    if len(base) > 120:
        stem, dot, ext = base.rpartition(".")
        if dot:
            base = f"{stem[:100]}.{ext[:16]}"
        else:
            base = base[:120]
    return base


def _validate_magic_bytes(ext: str, content: bytes) -> None:
    if not content:
        raise FileValidationError("Uploaded file is empty.")

    if ext == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise FileValidationError("File content does not match a valid PDF header.")
        return

    if ext == ".png":
        if not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise FileValidationError("File content does not match a valid PNG signature.")
        return

    if ext in (".jpg", ".jpeg"):
        if not content.startswith(b"\xff\xd8\xff"):
            raise FileValidationError("File content does not match a valid JPEG signature.")
        return

    if ext == ".webp":
        if len(content) < 12 or content[:4] != b"RIFF" or content[8:12] != b"WEBP":
            raise FileValidationError("File content does not match a valid WebP signature.")
        return

    # Text-based formats (.txt, .md, .csv) must be valid UTF-8 and free of binary null bytes
    if b"\x00" in content[:8192]:
        raise FileValidationError("Text file contains unexpected binary null bytes.")
    try:
        content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FileValidationError("Text file must be valid UTF-8.") from exc


def extract_pdf_text(content: bytes) -> str:
    """Extract readable text from a PDF locally using pypdf."""
    try:
        reader = PdfReader(io.BytesIO(content))
    except Exception as exc:
        raise FileValidationError(f"Could not read PDF file: {exc}") from exc

    if getattr(reader, "is_encrypted", False):
        raise FileValidationError("Encrypted PDFs are not supported. Upload an unlocked copy.")

    parts: list[str] = []
    total_chars = 0
    for idx, page in enumerate(reader.pages, start=1):
        try:
            page_text = (page.extract_text() or "").strip()
        except Exception:
            page_text = ""
        if not page_text:
            continue
        block = f"--- Page {idx} ---\n{page_text}"
        parts.append(block)
        total_chars += len(block)
        if total_chars >= MAX_EXTRACTED_CHARS:
            break

    joined = "\n\n".join(parts)
    if len(joined) > MAX_EXTRACTED_CHARS:
        return joined[:MAX_EXTRACTED_CHARS] + "\n\n[...truncated...]"
    return joined


def validate_and_extract(
    *,
    filename: str,
    declared_content_type: str | None,
    content: bytes,
    max_size_mb: int | None = None,
) -> tuple[str, str, str | None]:
    """Validate upload metadata/bytes and return `(safe_filename, canonical_mime, extracted_text)`."""
    limit_mb = max_size_mb if max_size_mb is not None else get_settings().max_upload_size_mb
    max_bytes = limit_mb * 1024 * 1024

    if len(content) > max_bytes:
        raise FileValidationError(
            f"File exceeds the {limit_mb} MB per-file limit.",
            status_code=413,
        )

    safe_name = sanitize_display_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        allowed_list = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise FileValidationError(
            f"Unsupported file type '{ext or '(none)'}'. Approved formats: {allowed_list}."
        )

    canonical_mime, allowed_mimes = ALLOWED_EXTENSIONS[ext]
    declared = (declared_content_type or "").split(";")[0].strip().lower()
    if declared not in allowed_mimes:
        raise FileValidationError(
            f"Declared MIME type '{declared}' does not match extension '{ext}'."
        )

    _validate_magic_bytes(ext, content)

    extracted_text: str | None = None
    if ext == ".pdf":
        extracted_text = extract_pdf_text(content)
    elif ext in (".txt", ".md", ".csv"):
        decoded = content.decode("utf-8-sig")
        if len(decoded) > MAX_EXTRACTED_CHARS:
            extracted_text = decoded[:MAX_EXTRACTED_CHARS] + "\n\n[...truncated...]"
        else:
            extracted_text = decoded

    return safe_name, canonical_mime, extracted_text


def resolve_safe_path(base_dir: Path, relative_name: str) -> Path:
    """Resolve a stored filename strictly inside `base_dir`, blocking traversal and symlinks."""
    if not relative_name or "\x00" in relative_name:
        raise FileValidationError("Invalid storage path.")
    if relative_name.startswith("/") or relative_name.startswith("\\"):
        raise FileValidationError("Absolute storage paths are forbidden.")
    if ".." in Path(relative_name).parts:
        raise FileValidationError("Path traversal is forbidden.")

    base_resolved = base_dir.resolve()
    candidate = base_resolved / relative_name
    if candidate.is_symlink():
        raise FileValidationError("Symlink targets are forbidden.")
    resolved = candidate.resolve()
    try:
        resolved.relative_to(base_resolved)
    except ValueError as exc:
        raise FileValidationError("Storage path escapes permitted directory.") from exc
    return resolved


def save_uploaded_file(
    *,
    filename: str,
    content: bytes,
    uploads_dir: Path | None = None,
) -> tuple[str, str]:
    """Save validated upload bytes under a UUID-prefixed safe name; return `(attachment_id, storage_path)`."""
    target_dir = uploads_dir if uploads_dir is not None else get_settings().uploads_dir
    target_dir.mkdir(parents=True, exist_ok=True)

    att_id = f"att-{uuid.uuid4().hex[:12]}"
    safe_name = sanitize_display_filename(filename)
    storage_name = f"{att_id}_{re.sub(r'[^A-Za-z0-9._-]+', '_', safe_name)}"
    dest = resolve_safe_path(target_dir, storage_name)

    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(str(dest), flags, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(content)

    return att_id, storage_name


def read_stored_file_bytes(base_dir: Path, storage_path: str) -> bytes:
    """Read raw bytes from a safely contained stored file."""
    path = resolve_safe_path(base_dir, storage_path)
    return path.read_bytes()


def safe_delete_stored_file(base_dir: Path, storage_path: str) -> bool:
    """Delete a stored file only if safely contained inside `base_dir` and not a symlink."""
    if not storage_path or storage_path.startswith("pending/"):
        return False
    try:
        base_resolved = base_dir.resolve()
        candidate = base_resolved / storage_path
        if candidate.is_symlink():
            return False
        resolved = candidate.resolve()
        resolved.relative_to(base_resolved)
        if resolved.is_file():
            resolved.unlink()
            return True
    except (ValueError, OSError):
        return False
    return False


def is_provider_file_expired(expires_at_iso: str | None) -> bool:
    """Return True if a Gemini File API URI timestamp is missing or expired."""
    if not expires_at_iso:
        return True
    try:
        parsed = datetime.fromisoformat(expires_at_iso.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) >= parsed.astimezone(timezone.utc)
    except ValueError:
        return True
