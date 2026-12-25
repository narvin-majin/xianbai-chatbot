"""Deterministic offline MockLiveSession for end-to-end voice relay tests."""

import asyncio
import math
import struct
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any


def build_mock_pcm24_chunk(duration_ms: int = 120, freq_hz: float = 440.0) -> bytes:
    """Generate a tiny soft 24 kHz 16-bit little-endian mono PCM tone for offline tests."""
    sample_rate = 24_000
    sample_count = int(sample_rate * (duration_ms / 1000.0))
    frames = bytearray()
    for i in range(sample_count):
        # Very soft sine wave with short fade envelope
        env = min(1.0, i / 120.0, (sample_count - i) / 120.0)
        val = int(2800 * env * math.sin(2.0 * math.pi * freq_hz * i / sample_rate))
        frames.extend(struct.pack("<h", val))
    return bytes(frames)


class MockLiveSession:
    """Simulates a Gemini Live bidirectional session without any API key or network."""

    def __init__(self, *, system_instruction: str = "", model: str = "mock-live") -> None:
        self.system_instruction = system_instruction
        self.model = model
        self._out_queue: asyncio.Queue[Any] = asyncio.Queue()
        self._closed = False
        self._audio_chunks_seen = 0
        self._emitted_audio_reply = False

    async def send_realtime_input(self, *, audio: Any = None, **_kwargs: Any) -> None:
        if self._closed or audio is None:
            return
        self._audio_chunks_seen += 1
        # Emit one deterministic response after receiving a couple of mic chunks
        if not self._emitted_audio_reply and self._audio_chunks_seen >= 2:
            self._emitted_audio_reply = True
            await self._queue_mock_reply("Voice check received (offline MockLiveSession).")

    async def send_client_content(
        self,
        *,
        turns: Any = None,
        turn_complete: bool = True,
        **_kwargs: Any,
    ) -> None:
        if self._closed:
            return
        user_text = ""
        if isinstance(turns, dict):
            parts = turns.get("parts") or []
            user_text = " ".join(
                str(p.get("text") or "") for p in parts if isinstance(p, dict)
            ).strip()

        if user_text == "__simulate_go_away__":
            await self._out_queue.put(
                SimpleNamespace(
                    go_away=SimpleNamespace(time_left="30s"),
                    server_content=None,
                )
            )
            return

        if user_text:
            await self._out_queue.put(
                SimpleNamespace(
                    go_away=None,
                    server_content=SimpleNamespace(
                        input_transcription=SimpleNamespace(text=user_text),
                        output_transcription=None,
                        model_turn=None,
                        interrupted=False,
                        turn_complete=False,
                    ),
                )
            )
            await self._queue_mock_reply(f"Mock Live heard: {user_text}")
        elif turn_complete:
            await self._queue_mock_reply("Ready for your next question.")

    async def trigger_interrupt(self) -> None:
        """Immediately emit a barge-in interrupted event."""
        if self._closed:
            return
        await self._out_queue.put(
            SimpleNamespace(
                go_away=None,
                server_content=SimpleNamespace(
                    input_transcription=None,
                    output_transcription=None,
                    model_turn=None,
                    interrupted=True,
                    turn_complete=False,
                ),
            )
        )

    async def _queue_mock_reply(self, text: str) -> None:
        pcm = build_mock_pcm24_chunk(duration_ms=100)
        await self._out_queue.put(
            SimpleNamespace(
                go_away=None,
                server_content=SimpleNamespace(
                    input_transcription=None,
                    output_transcription=SimpleNamespace(text=text),
                    model_turn=SimpleNamespace(
                        parts=[
                            SimpleNamespace(
                                inline_data=SimpleNamespace(
                                    data=pcm,
                                    mime_type="audio/pcm;rate=24000",
                                )
                            )
                        ]
                    ),
                    interrupted=False,
                    turn_complete=True,
                ),
            )
        )

    async def receive(self) -> AsyncIterator[Any]:
        while not self._closed:
            item = await self._out_queue.get()
            if item is None:
                break
            yield item

    async def close(self) -> None:
        self._closed = True
        await self._out_queue.put(None)
