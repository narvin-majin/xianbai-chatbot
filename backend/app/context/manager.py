"""Context budget calculator and non-destructive rolling summarization (Phase 6)."""

from dataclasses import asdict, dataclass
from typing import Any

from app.config import Settings, get_settings
from app.database.repository import (
    get_attachments_by_ids,
    get_context_summary,
    record_api_usage_event,
    upsert_context_summary,
)
from app.providers.base import AttachmentRef, ChatMessageInput, ProviderAdapter
from app.providers.gemini_provider import DEFAULT_SYSTEM_INSTRUCTION
from app.quota.service import get_effective_limits

# Standard conservative token estimate per inline multimodal image
TOKENS_PER_IMAGE_ESTIMATE = 258


@dataclass(frozen=True)
class ContextBudget:
    """Breakdown of outgoing token budget for a single turn."""

    system_tokens: int
    tool_tokens: int
    summary_tokens: int
    history_tokens: int
    attachment_tokens: int
    reserved_output_tokens: int
    total_tokens: int
    context_limit: int | None
    usage_percent: float
    level: str  # normal | warn | summarized | critical | blocked
    summary_active: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ContextPreparationResult:
    """Outgoing compressed context and notification metadata for streaming."""

    outgoing_messages: list[ChatMessageInput]
    budget: ContextBudget
    blocked: bool = False
    summarized_this_turn: bool = False
    summary_failed: bool = False
    warning: str | None = None
    message: str | None = None

    def to_sse_data(self) -> dict[str, Any]:
        return {
            **self.budget.to_dict(),
            "blocked": self.blocked,
            "summarized_this_turn": self.summarized_this_turn,
            "summary_failed": self.summary_failed,
            "warning": self.warning,
            "message": self.message,
        }


def _classify_level(
    *,
    total_tokens: int,
    context_limit: int | None,
    warn_threshold: int,
    summarize_threshold: int,
    critical_threshold: int,
) -> tuple[float, str]:
    if context_limit is None or context_limit <= 0:
        return 0.0, "normal"
    pct = round((total_tokens / context_limit) * 100.0, 1)
    if total_tokens > context_limit:
        return pct, "blocked"
    if pct >= critical_threshold:
        return pct, "critical"
    if pct >= summarize_threshold:
        return pct, "summarized"
    if pct >= warn_threshold:
        return pct, "warn"
    return pct, "normal"


def _estimate_attachment_tokens(
    attachments: list[AttachmentRef],
    provider: ProviderAdapter,
    model: str,
) -> int:
    if not attachments:
        return 0
    rows_by_id = {
        row["id"]: row
        for row in get_attachments_by_ids([att.id for att in attachments])
    }
    total = 0
    for att in attachments:
        rec = rows_by_id.get(att.id)
        if rec is None:
            continue
        content_type = str(rec.get("content_type") or att.content_type)
        if content_type.startswith("image/"):
            total += TOKENS_PER_IMAGE_ESTIMATE
        elif rec.get("extracted_text"):
            total += provider.count_tokens(str(rec["extracted_text"]), model=model)
    return total


def calculate_context_budget(
    *,
    messages: list[ChatMessageInput],
    attachments: list[AttachmentRef],
    model: str,
    provider: ProviderAdapter,
    summary_text: str | None = None,
    context_limit: int | None = None,
    settings: Settings | None = None,
) -> ContextBudget:
    """Compute outgoing token budget including system, tools, summary, history, files, and reserve."""
    cfg = settings or get_settings()
    system_tokens = provider.count_tokens(DEFAULT_SYSTEM_INSTRUCTION, model=model)
    tool_tokens = max(0, int(cfg.context_tool_overhead_tokens))
    summary_tokens = provider.count_tokens(summary_text, model=model) if summary_text else 0
    history_tokens = sum(provider.count_tokens(m.content, model=model) for m in messages)

    all_attachments: list[AttachmentRef] = list(attachments)
    seen_ids = {a.id for a in all_attachments}
    for msg in messages:
        for att in msg.attachments:
            if att.id not in seen_ids:
                all_attachments.append(att)
                seen_ids.add(att.id)

    attachment_tokens = _estimate_attachment_tokens(all_attachments, provider, model)
    reserved_output_tokens = max(0, int(cfg.context_reserved_output_tokens))

    total_tokens = (
        system_tokens
        + tool_tokens
        + summary_tokens
        + history_tokens
        + attachment_tokens
        + reserved_output_tokens
    )
    pct, level = _classify_level(
        total_tokens=total_tokens,
        context_limit=context_limit,
        warn_threshold=cfg.context_warn_threshold,
        summarize_threshold=cfg.context_summarize_threshold,
        critical_threshold=cfg.context_hard_limit_threshold,
    )

    return ContextBudget(
        system_tokens=system_tokens,
        tool_tokens=tool_tokens,
        summary_tokens=summary_tokens,
        history_tokens=history_tokens,
        attachment_tokens=attachment_tokens,
        reserved_output_tokens=reserved_output_tokens,
        total_tokens=total_tokens,
        context_limit=context_limit,
        usage_percent=pct,
        level=level,
        summary_active=bool(summary_text),
    )


def _format_turns_for_summary(
    existing_summary: str | None,
    older_messages: list[ChatMessageInput],
) -> str:
    parts: list[str] = []
    if existing_summary:
        parts.append(f"Previous summary:\n{existing_summary}")
    for msg in older_messages:
        label = "User" if msg.role == "user" else "Assistant" if msg.role == "assistant" else "System"
        parts.append(f"{label}: {msg.content}")
    return "\n\n".join(parts)


async def prepare_context_for_turn(
    *,
    conversation_id: str,
    full_messages: list[ChatMessageInput],
    attachments: list[AttachmentRef],
    model: str,
    provider: ProviderAdapter,
    settings: Settings | None = None,
) -> ContextPreparationResult:
    """Budget outgoing context, auto-summarise older turns at 80%+, and block oversized turns.

    Original SQLite `messages` are NEVER modified or deleted.
    """
    cfg = settings or get_settings()
    limits = get_effective_limits(model=model, settings=cfg)
    context_limit: int | None = limits["context_limit"]

    summary_record = get_context_summary(conversation_id)
    existing_summary = str(summary_record["summary"]) if summary_record else None

    keep_recent = max(2, int(cfg.context_recent_verbatim_messages))
    # Calculate initial budget using full transcript (or existing summary + recent slice)
    baseline_budget = calculate_context_budget(
        messages=full_messages,
        attachments=attachments,
        model=model,
        provider=provider,
        summary_text=existing_summary,
        context_limit=context_limit,
        settings=cfg,
    )

    outgoing_messages: list[ChatMessageInput] = list(full_messages)
    if existing_summary and len(full_messages) > keep_recent:
        recent = full_messages[-keep_recent:]
        outgoing_messages = [
            ChatMessageInput(
                role="system",
                content=f"Earlier conversation summary:\n{existing_summary}",
            ),
            *recent,
        ]
        baseline_budget = calculate_context_budget(
            messages=recent,
            attachments=attachments,
            model=model,
            provider=provider,
            summary_text=existing_summary,
            context_limit=context_limit,
            settings=cfg,
        )

    # If no limit is configured, avoid fabricating thresholds or blocking
    if context_limit is None or context_limit <= 0:
        return ContextPreparationResult(
            outgoing_messages=outgoing_messages,
            budget=baseline_budget,
        )

    summarized_this_turn = False
    summary_failed = False
    warning: str | None = None
    message: str | None = None
    active_summary = existing_summary

    # Trigger auto-summarisation at >= 80% (tightening verbatim tail at >= 90%)
    if baseline_budget.usage_percent >= cfg.context_summarize_threshold:
        effective_keep = max(2, min(keep_recent, 4)) if baseline_budget.usage_percent >= cfg.context_hard_limit_threshold else keep_recent
        if len(full_messages) > effective_keep:
            older = full_messages[:-effective_keep]
            recent = full_messages[-effective_keep:]
            source_text = _format_turns_for_summary(existing_summary, older)
            try:
                summary_text, in_tok, out_tok, estimated = await provider.summarize_text(
                    text=source_text,
                    model=model,
                )
                # Always count summarisation requests toward quota usage
                record_api_usage_event(
                    conversation_id=conversation_id,
                    model=model,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    request_type="context_summary",
                    estimated=estimated,
                )
                upsert_context_summary(
                    conversation_id=conversation_id,
                    summary=summary_text,
                    token_count=out_tok,
                )
                active_summary = summary_text
                summarized_this_turn = True
                outgoing_messages = [
                    ChatMessageInput(
                        role="system",
                        content=f"Earlier conversation summary:\n{summary_text}",
                    ),
                    *recent,
                ]
            except Exception as exc:
                # Never silently discard context when summarisation fails!
                summary_failed = True
                warning = (
                    f"Automatic context summarisation failed ({exc}). "
                    "Full existing context was kept without discarding messages."
                )

    final_budget = calculate_context_budget(
        messages=[m for m in outgoing_messages if not (active_summary and m.role == "system" and m.content.startswith("Earlier conversation summary:"))],
        attachments=attachments,
        model=model,
        provider=provider,
        summary_text=active_summary,
        context_limit=context_limit,
        settings=cfg,
    )

    if final_budget.total_tokens > context_limit:
        return ContextPreparationResult(
            outgoing_messages=outgoing_messages,
            budget=final_budget,
            blocked=True,
            summarized_this_turn=summarized_this_turn,
            summary_failed=summary_failed,
            warning=warning,
            message=(
                f"Context limit exceeded ({final_budget.total_tokens:,} / {context_limit:,} tokens "
                "including system instructions, tools, attachments, and output reserve). "
                "Start a new chat or remove large attachments before retrying."
            ),
        )

    if final_budget.level == "critical":
        message = (
            f"Context usage is at {final_budget.usage_percent:.0f}%. "
            "Older turns were compressed, and starting a new chat is recommended soon."
        )
    elif summarized_this_turn:
        message = (
            f"Older conversation turns were summarised to save context ({final_budget.usage_percent:.0f}% used). "
            "Full history remains saved in SQLite."
        )
    elif final_budget.level == "summarized":
        message = (
            f"Context usage is at {final_budget.usage_percent:.0f}%. "
            "Automatic summarisation is active; full history remains saved in SQLite."
        )
    elif final_budget.level == "warn":
        message = (
            f"Context usage reached {final_budget.usage_percent:.0f}%. "
            "Older messages will be summarised automatically at 80%."
        )

    return ContextPreparationResult(
        outgoing_messages=outgoing_messages,
        budget=final_budget,
        blocked=False,
        summarized_this_turn=summarized_this_turn,
        summary_failed=summary_failed,
        warning=warning,
        message=message,
    )
