"""Authenticated file upload, preview, and download endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import Response

from app.auth.dependencies import get_current_owner
from app.config import Settings, get_settings
from app.database.repository import (
    create_attachment,
    create_conversation,
    get_attachment,
    get_conversation,
)
from app.files.storage import (
    MAX_PREVIEW_CHARS,
    FileValidationError,
    read_stored_file_bytes,
    save_uploaded_file,
    validate_and_extract,
)

router = APIRouter(prefix="/api/files", tags=["files"])


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_files(
    conversation_id: str = Form(..., min_length=1, max_length=128),
    incognito: bool = Form(default=False),
    files: list[UploadFile] = File(...),
    _owner: dict[str, Any] = Depends(get_current_owner),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Validate, persist, and extract text from uploaded attachments."""
    if incognito or conversation_id.startswith("incognito"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File uploads are disabled in Incognito mode.",
        )

    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No files were provided.",
        )

    if len(files) > settings.max_upload_files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum {settings.max_upload_files} files allowed per upload.",
        )

    # Ensure conversation exists in SQLite so drafts can hold attachments
    if get_conversation(conversation_id) is None:
        create_conversation(
            conversation_id=conversation_id,
            title="New chat",
            model=settings.default_model,
        )

    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    uploaded_records: list[dict[str, Any]] = []

    for upload in files:
        raw_bytes = await upload.read(max_bytes + 1)
        try:
            safe_name, canonical_mime, extracted_text = validate_and_extract(
                filename=upload.filename or "attachment",
                declared_content_type=upload.content_type,
                content=raw_bytes,
                max_size_mb=settings.max_upload_size_mb,
            )
            att_id, storage_name = save_uploaded_file(
                filename=safe_name,
                content=raw_bytes,
                uploads_dir=settings.uploads_dir,
            )
        except FileValidationError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail=f"{upload.filename or 'File'}: {exc}",
            ) from exc

        record = create_attachment(
            attachment_id=att_id,
            conversation_id=conversation_id,
            filename=safe_name,
            storage_path=storage_name,
            content_type=canonical_mime,
            size_bytes=len(raw_bytes),
            extracted_text=extracted_text,
        )
        uploaded_records.append(
            {
                "id": record["id"],
                "filename": record["filename"],
                "content_type": record["content_type"],
                "size_bytes": record["size_bytes"],
                "is_image": record["is_image"],
                "extracted_chars": record["extracted_chars"],
                "preview_url": record["preview_url"],
            }
        )

    return {
        "conversation_id": conversation_id,
        "attachments": uploaded_records,
    }


@router.get("/{attachment_id}/preview")
async def preview_file(
    attachment_id: str,
    _owner: dict[str, Any] = Depends(get_current_owner),
    settings: Settings = Depends(get_settings),
) -> Any:
    """Return image bytes for image attachments or safe extracted text JSON for documents."""
    record = get_attachment(attachment_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Attachment not found.",
        )

    content_type = str(record["content_type"])
    storage_path = str(record["storage_path"])
    if content_type.startswith("image/"):
        try:
            image_bytes = read_stored_file_bytes(settings.uploads_dir, storage_path)
        except (OSError, FileValidationError) as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Image file is unavailable on disk.",
            ) from exc
        return Response(
            content=image_bytes,
            media_type=content_type,
            headers={
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, max-age=3600",
            },
        )

    extracted = str(record.get("extracted_text") or "")
    truncated = len(extracted) > MAX_PREVIEW_CHARS
    return {
        "id": str(record["id"]),
        "filename": str(record["filename"]),
        "content_type": content_type,
        "size_bytes": int(record["size_bytes"]),
        "is_image": False,
        "preview_text": extracted[:MAX_PREVIEW_CHARS],
        "truncated": truncated,
    }


@router.get("/{attachment_id}/download")
async def download_file(
    attachment_id: str,
    _owner: dict[str, Any] = Depends(get_current_owner),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Download an uploaded attachment safely with nosniff headers."""
    record = get_attachment(attachment_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Attachment not found.",
        )
    try:
        file_bytes = read_stored_file_bytes(settings.uploads_dir, str(record["storage_path"]))
    except (OSError, FileValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Attachment file is unavailable on disk.",
        ) from exc

    safe_filename = str(record["filename"]).replace('"', "").replace("\n", "").replace("\r", "")
    return Response(
        content=file_bytes,
        media_type=str(record["content_type"]),
        headers={
            "Content-Disposition": f'attachment; filename="{safe_filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
