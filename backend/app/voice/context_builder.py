"""Builds Live voice system instructions with identity, summaries, and extracted document text."""

from app.database.db import get_connection
from app.database.repository import get_context_summary, get_conversation
from app.providers.identity import build_system_instruction, resolve_owner_display_name
from app.quota.model_quotas import get_selected_live_model

MAX_CONTEXT_CHARS = 24_000


def build_live_system_instruction(
    conversation_id: str,
    *,
    model_name: str | None = None,
    owner_name: str | None = None,
) -> str:
    """Inject dynamic identity, summary, recent transcript, and extracted PDF/text content."""
    resolved_model = (model_name or "").strip() or get_selected_live_model()
    effective_owner = owner_name if owner_name is not None else resolve_owner_display_name()
    sections: list[str] = [
        build_system_instruction(
            resolved_model,
            mode="voice",
            owner_name=effective_owner,
            incognito=False,
        )
    ]

    summary_row = get_context_summary(conversation_id)
    if summary_row and summary_row.get("summary"):
        sections.append(f"Earlier conversation summary:\n{str(summary_row['summary']).strip()}")

    conv = get_conversation(conversation_id)
    if conv and conv.get("messages"):
        recent = conv["messages"][-20:]
        lines = [
            f"{'User' if m['role'] == 'user' else 'Assistant'}: {str(m['content']).strip()}"
            for m in recent
            if str(m.get("content") or "").strip()
        ]
        if lines:
            sections.append("Recent conversation context:\n" + "\n".join(lines))

    # Inject locally extracted text from PDF/TXT/MD/CSV attachments (never raw PDF binaries!)
    with get_connection() as conn:
        att_rows = conn.execute(
            """
            SELECT filename, content_type, extracted_text
            FROM attachments
            WHERE conversation_id = ? AND extracted_text IS NOT NULL AND extracted_text != ''
            ORDER BY created_at ASC, rowid ASC
            """,
            (conversation_id,),
        ).fetchall()

    doc_blocks: list[str] = []
    used_chars = 0
    for row in att_rows:
        filename = str(row["filename"])
        text = str(row["extracted_text"]).strip()
        if not text:
            continue
        remaining = max(0, 12_000 - used_chars)
        if remaining <= 0:
            break
        snippet = text[:remaining]
        doc_blocks.append(f"Document: {filename}\n{snippet}")
        used_chars += len(snippet)

    if doc_blocks:
        sections.append("Extracted reference documents:\n\n" + "\n\n---\n\n".join(doc_blocks))

    combined = "\n\n".join(sections)
    if len(combined) > MAX_CONTEXT_CHARS:
        return combined[:MAX_CONTEXT_CHARS] + "\n\n[...context truncated...]"
    return combined
