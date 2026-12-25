"""Builds Live voice system instructions with summaries and extracted document text."""

from app.database.db import get_connection
from app.database.repository import get_context_summary, get_conversation

MAX_CONTEXT_CHARS = 24_000


def build_live_system_instruction(conversation_id: str) -> str:
    """Inject summary, recent transcript, and extracted PDF/text content (never raw PDFs)."""
    sections: list[str] = [
        "You are a concise, natural voice assistant in a real-time spoken conversation. "
        "Keep spoken responses brief and conversational. Stop immediately when interrupted."
    ]

    summary_row = get_context_summary(conversation_id)
    if summary_row and summary_row.get("summary"):
        sections.append(f"Earlier conversation summary:\n{str(summary_row['summary']).strip()}")

    conv = get_conversation(conversation_id)
    if conv and conv.get("messages"):
        recent = conv["messages"][-10:]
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
