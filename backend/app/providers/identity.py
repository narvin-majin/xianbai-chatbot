"""Shared dynamic system instruction builder for text chat and Live Voice."""

from app.config import get_settings
from app.database.repository import get_owner


def resolve_owner_display_name() -> str | None:
    """Return a personal owner display name when configured (skipping generic defaults)."""
    try:
        owner = get_owner()
        if owner and owner.get("username"):
            username = str(owner["username"]).strip()
            if username and username.lower() not in {"owner", "admin", "user"}:
                return username
    except Exception:
        # DB may not be initialized in isolated unit tests
        pass

    try:
        env_user = get_settings().owner_username.strip()
        if env_user and env_user.lower() not in {"owner", "admin", "user"}:
            return env_user
    except Exception:
        pass

    return None


def build_system_instruction(
    model_name: str,
    *,
    mode: str = "text",
    owner_name: str | None = None,
    incognito: bool = False,
) -> str:
    """Build dynamic identity + behavior system instruction for Gemini text or Live Voice."""
    active_model = (model_name or "").strip() or "gemini-3.1-flash-lite"

    identity = (
        f"You are a chatbot made by Narvin using the Google Gemini API, currently running the "
        f"{active_model} model. Whenever the user asks who you are, what you are, or who made "
        f"you, answer clearly that you are a chatbot made by Narvin using the Gemini API "
        f"powered by {active_model}."
    )

    sections: list[str] = [identity]

    # Only include personal owner context for non-incognito personal sessions
    if not incognito and owner_name and owner_name.strip():
        sections.append(f"You are currently speaking with {owner_name.strip()}.")

    if mode == "voice":
        sections.append(
            "You are in a real-time spoken conversation. "
            "Keep spoken responses concise, natural, and conversational. "
            "Stop immediately when interrupted. "
            "If earlier chat history is provided below, use it naturally so you remember prior turns."
        )
    else:
        sections.append(
            "Format responses cleanly using GitHub-flavored Markdown and fenced code blocks when helpful. "
            "You have access to the full conversation history in this session (including any prior Live Voice turns). "
            "When the user asks to summarize 'this chat' or 'our conversation', summarize the prior messages "
            "directly without asking them to paste or upload the chat. "
            "Never ask the user for a filename when they ask to create a Markdown file. "
            "If they gave a filename, use it; otherwise choose a descriptive `.md` name "
            "(or omit `filename`) and call `write_markdown` immediately. "
            "Never pass an empty `content` string to `write_markdown`. "
            "CRITICAL: NEVER claim a Markdown file was created, saved, or generated (and never output "
            "'Created Markdown document ...') unless you actually invoked the `write_markdown` tool in this turn."
        )

    return "\n\n".join(sections)
