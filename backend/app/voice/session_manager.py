"""Concurrency & revocation guard for active Live voice sessions."""

import asyncio
import threading
from dataclasses import dataclass
from typing import Any


@dataclass
class _ActiveVoiceSession:
    owner_id: int
    session_id: str | None
    revoke_event: asyncio.Event | None
    loop: asyncio.AbstractEventLoop | None
    websocket: Any | None


class VoiceSessionManager:
    """Tracks active Live voice sessions by owner ID and server-side session ID."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active_by_owner: dict[int, _ActiveVoiceSession] = {}
        self._sessions_by_id: dict[str, set[int]] = {}

    def try_acquire(
        self,
        owner_id: int,
        *,
        session_id: str | None = None,
        revoke_event: asyncio.Event | None = None,
        websocket: Any | None = None,
    ) -> bool:
        """Reserve the owner's sole Live voice slot; return False if already active."""
        try:
            loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        with self._lock:
            if owner_id in self._active_by_owner:
                return False
            entry = _ActiveVoiceSession(
                owner_id=owner_id,
                session_id=session_id,
                revoke_event=revoke_event,
                loop=loop,
                websocket=websocket,
            )
            self._active_by_owner[owner_id] = entry
            if session_id:
                self._sessions_by_id.setdefault(session_id, set()).add(owner_id)
            return True

    def release(self, owner_id: int, *, session_id: str | None = None) -> None:
        """Release the owner's active Live voice slot."""
        with self._lock:
            entry = self._active_by_owner.pop(owner_id, None)
            sid = session_id or (entry.session_id if entry else None)
            if sid and sid in self._sessions_by_id:
                self._sessions_by_id[sid].discard(owner_id)
                if not self._sessions_by_id[sid]:
                    self._sessions_by_id.pop(sid, None)

    async def revoke_session(self, session_id: str | None) -> int:
        """Signal and close any active Live voice socket tied to a revoked session ID."""
        if not session_id:
            return 0
        with self._lock:
            owner_ids = list(self._sessions_by_id.get(session_id, ()))
            targets = [
                self._active_by_owner[oid]
                for oid in owner_ids
                if oid in self._active_by_owner
            ]

        closed_count = 0
        for entry in targets:
            closed_count += 1
            if entry.revoke_event is not None:
                if entry.loop is not None and not entry.loop.is_closed():
                    try:
                        running_loop = asyncio.get_running_loop()
                    except RuntimeError:
                        running_loop = None
                    if running_loop is entry.loop:
                        entry.revoke_event.set()
                    else:
                        entry.loop.call_soon_threadsafe(entry.revoke_event.set)
                else:
                    entry.revoke_event.set()
            if entry.websocket is not None:
                try:
                    await entry.websocket.close(code=4401, reason="Session revoked")
                except Exception:
                    pass
        return closed_count

    def reset(self) -> None:
        """Clear all active sessions (used in tests)."""
        with self._lock:
            self._active_by_owner.clear()
            self._sessions_by_id.clear()


voice_session_manager = VoiceSessionManager()
