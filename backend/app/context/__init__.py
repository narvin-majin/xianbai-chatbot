"""Context budget calculation and automatic non-destructive summarization."""

from app.context.manager import (
    ContextBudget,
    ContextPreparationResult,
    calculate_context_budget,
    prepare_context_for_turn,
)

__all__ = [
    "ContextBudget",
    "ContextPreparationResult",
    "calculate_context_budget",
    "prepare_context_for_turn",
]
