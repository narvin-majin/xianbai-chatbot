import { act, render, renderHook, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Composer } from "../src/components/Composer";
import { LiveVoiceBar } from "../src/components/LiveVoiceBar";
import {
  appendTranscriptChunk,
  useVoiceController,
  type VoiceControllerState,
} from "../src/voice/useVoiceController";

function makeVoiceState(overrides: Partial<VoiceControllerState> = {}): VoiceControllerState {
  return {
    status: "listening",
    capabilities: {
      hasGetUserMedia: true,
      hasAudioWorklet: true,
      hasSpeechRecognition: true,
      hasSpeechSynthesis: true,
    },
    muted: false,
    pushToTalk: false,
    pttPressed: false,
    userTranscript: "",
    assistantTranscript: "",
    errorMessage: null,
    offerFallback: false,
    goAwayMessage: null,
    isDictating: false,
    isSpeakingTts: false,
    startLiveSession: vi.fn().mockResolvedValue(undefined),
    endLiveSession: vi.fn(),
    reconnectLiveSession: vi.fn().mockResolvedValue(undefined),
    toggleMute: vi.fn(),
    togglePushToTalk: vi.fn(),
    setPttPressed: vi.fn(),
    interrupt: vi.fn(),
    startFallbackDictation: vi.fn(),
    stopFallbackDictation: vi.fn(),
    speakText: vi.fn(),
    stopSpeakingTts: vi.fn(),
    enterFallbackMode: vi.fn(),
    dismissError: vi.fn(),
    ...overrides,
  };
}

describe("Phase 7 LiveVoiceBar controls and fallback detection", () => {
  it("renders Mute, Push-to-Talk, Hold, Interrupt, and End controls", async () => {
    const user = userEvent.setup();
    const toggleMute = vi.fn();
    const togglePushToTalk = vi.fn();
    const interrupt = vi.fn();
    const endLiveSession = vi.fn();

    render(
      <LiveVoiceBar
        voice={makeVoiceState({
          status: "speaking",
          pushToTalk: true,
          userTranscript: "Explain ACID",
          assistantTranscript: "ACID stands for Atomicity...",
          toggleMute,
          togglePushToTalk,
          interrupt,
          endLiveSession,
        })}
      />
    );

    expect(screen.getByText("Speaking")).toBeInTheDocument();
    expect(screen.getByText(/Explain ACID/)).toBeInTheDocument();
    expect(screen.getByText(/ACID stands for Atomicity/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Mute microphone" }));
    expect(toggleMute).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: "Toggle push-to-talk" }));
    expect(togglePushToTalk).toHaveBeenCalledTimes(1);

    expect(screen.getByRole("button", { name: "Hold to talk" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Interrupt voice reply" }));
    expect(interrupt).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: "End live voice session" }));
    expect(endLiveSession).toHaveBeenCalledTimes(1);
  });

  it("offers Simple Voice Fallback on HTTP 429 when browser supports STT/TTS", async () => {
    const user = userEvent.setup();
    const enterFallbackMode = vi.fn();

    render(
      <LiveVoiceBar
        voice={makeVoiceState({
          status: "error",
          errorMessage: "Gemini Live quota exhausted (HTTP 429).",
          offerFallback: true,
          enterFallbackMode,
        })}
      />
    );

    expect(screen.getByTestId("voice-error-notice")).toHaveTextContent("HTTP 429");
    await user.click(screen.getByRole("button", { name: "Use Simple Voice Fallback" }));
    expect(enterFallbackMode).toHaveBeenCalledTimes(1);
  });

  it("hides unsupported fallback button cleanly when SpeechRecognition and speechSynthesis are unavailable", () => {
    render(
      <LiveVoiceBar
        voice={makeVoiceState({
          status: "error",
          errorMessage: "Gemini Live quota exhausted (HTTP 429).",
          offerFallback: true,
          capabilities: {
            hasGetUserMedia: true,
            hasAudioWorklet: true,
            hasSpeechRecognition: false,
            hasSpeechSynthesis: false,
          },
        })}
      />
    );

    expect(
      screen.queryByRole("button", { name: "Use Simple Voice Fallback" })
    ).not.toBeInTheDocument();
    expect(screen.getByTestId("fallback-unavailable")).toHaveTextContent(
      "unavailable on this device"
    );
  });

  it("shows GoAway reconnect action when session nears timeout", async () => {
    const user = userEvent.setup();
    const reconnectLiveSession = vi.fn().mockResolvedValue(undefined);

    render(
      <LiveVoiceBar
        voice={makeVoiceState({
          status: "reconnecting",
          goAwayMessage: "Voice session expiring soon (30s).",
          reconnectLiveSession,
        })}
      />
    );

    expect(screen.getByTestId("go-away-notice")).toHaveTextContent("30s");
    await user.click(screen.getByRole("button", { name: "Reconnect voice session" }));
    expect(reconnectLiveSession).toHaveBeenCalledTimes(1);
  });

  it("shows explicit dictation unsupported feedback and pulsing active state on Composer mic", async () => {
    const user = userEvent.setup();
    const onValidationNotice = vi.fn();

    const { rerender } = render(
      <Composer
        value=""
        onChange={vi.fn()}
        attachments={[]}
        onAddAttachments={vi.fn()}
        onRemoveAttachment={vi.fn()}
        onSend={vi.fn()}
        onStop={vi.fn()}
        isStreaming={false}
        onVoicePlaceholder={vi.fn()}
        micSupported={false}
        isDictating={false}
        onValidationNotice={onValidationNotice}
      />
    );

    const unsupportedMic = screen.getByRole("button", {
      name: "Dictation unavailable in this browser",
    });
    expect(unsupportedMic).toHaveAttribute("aria-disabled", "true");
    await user.click(unsupportedMic);
    expect(onValidationNotice).toHaveBeenCalledWith(
      expect.stringContaining("Dictation is not supported in this browser")
    );

    rerender(
      <Composer
        value=""
        onChange={vi.fn()}
        attachments={[]}
        onAddAttachments={vi.fn()}
        onRemoveAttachment={vi.fn()}
        onSend={vi.fn()}
        onStop={vi.fn()}
        isStreaming={false}
        onVoicePlaceholder={vi.fn()}
        micSupported={true}
        isDictating={true}
        onValidationNotice={onValidationNotice}
      />
    );
    const activeMic = screen.getByRole("button", { name: "Stop voice dictation" });
    expect(activeMic).toHaveClass("active-voice", "pulsing");
  });

  it("cancels delayed Live Voice start and stops late mic tracks when Incognito toggles on", async () => {
    const origAudioCtx = window.AudioContext;
    const origWebSocket = window.WebSocket;
    const origMediaDevices = navigator.mediaDevices;

    const wsConstructorSpy = vi.fn();
    const stopTrackSpy = vi.fn();

    class FakeAudioContext {
      state = "running";
      destination = {};
      audioWorklet = { addModule: vi.fn().mockResolvedValue(undefined) };
      resume = vi.fn().mockResolvedValue(undefined);
      close = vi.fn().mockResolvedValue(undefined);
      createMediaStreamSource = vi.fn().mockReturnValue({ connect: vi.fn() });
    }

    (window as unknown as { AudioContext: typeof FakeAudioContext }).AudioContext = FakeAudioContext;
    (window as unknown as { WebSocket: unknown }).WebSocket = function FakeWS(url: string) {
      wsConstructorSpy(url);
      return { readyState: 1, send: vi.fn(), close: vi.fn() };
    };

    let resolveConv!: (id: string) => void;
    const delayedResolveConv = () =>
      new Promise<string>((resolve) => {
        resolveConv = resolve;
      });

    let resolveMic: ((stream: MediaStream) => void) | null = null;
    const getUserMedia = vi.fn(
      () =>
        new Promise<MediaStream>((resolve) => {
          resolveMic = resolve;
        })
    );
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia },
    });

    try {
      // (a) Cancelled during delayed conversation creation -> never opens WebSocket
      const { result, rerender } = renderHook(
        ({ incognito }) =>
          useVoiceController({
            conversationId: "",
            incognito,
          }),
        { initialProps: { incognito: false } }
      );

      let pendingStart!: Promise<void>;
      act(() => {
        pendingStart = result.current.startLiveSession(delayedResolveConv);
      });

      // Toggle Incognito ON before conversation creation resolves
      rerender({ incognito: true });
      await act(async () => {
        resolveConv("conv-late");
        await pendingStart;
      });
      expect(wsConstructorSpy).not.toHaveBeenCalled();

      // (b) Cancelled during delayed getUserMedia -> late MediaStream tracks stopped immediately
      const origAudioWorkletNode = (window as unknown as { AudioWorkletNode?: unknown }).AudioWorkletNode;
      (window as unknown as { AudioWorkletNode: unknown }).AudioWorkletNode = vi.fn();
      try {
        const hook2 = renderHook(
          ({ incognito }) =>
            useVoiceController({
              conversationId: "conv-ok",
              incognito,
            }),
          { initialProps: { incognito: false } }
        );

        let pendingMicStart!: Promise<void>;
        act(() => {
          pendingMicStart = hook2.result.current.startLiveSession();
        });
        await Promise.resolve();

        // Toggle Incognito ON while permission prompt is still pending
        hook2.rerender({ incognito: true });
        await act(async () => {
          const finishMic = resolveMic as ((stream: MediaStream) => void) | null;
          if (finishMic) {
            finishMic({ getTracks: () => [{ stop: stopTrackSpy }] } as unknown as MediaStream);
          }
          await pendingMicStart;
        });
        expect(stopTrackSpy).toHaveBeenCalledTimes(1);
      } finally {
        (window as unknown as { AudioWorkletNode?: unknown }).AudioWorkletNode = origAudioWorkletNode;
      }
    } finally {
      window.AudioContext = origAudioCtx;
      window.WebSocket = origWebSocket;
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: origMediaDevices,
      });
    }
  });

  it("normalizes transcript spacing and clears Live Voice bar buffers on turn_complete", async () => {
    expect(appendTranscriptChunk("Tell me a joke.", "Wow.")).toBe("Tell me a joke. Wow.");
    expect(appendTranscriptChunk("Hel", "lo")).toBe("Hello");
    expect(appendTranscriptChunk("Hi there", " friend")).toBe("Hi there friend");

    const origAudioCtx = window.AudioContext;
    const origWebSocket = window.WebSocket;
    let fakeWsInstance: {
      readyState: number;
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
      onmessage: ((evt: { data: string }) => void) | null;
    } | null = null;

    class FakeAudioContext {
      state = "running";
      destination = {};
      audioWorklet = { addModule: vi.fn().mockResolvedValue(undefined) };
      resume = vi.fn().mockResolvedValue(undefined);
      close = vi.fn().mockResolvedValue(undefined);
      createMediaStreamSource = vi.fn().mockReturnValue({ connect: vi.fn() });
    }

    (window as unknown as { AudioContext: typeof FakeAudioContext }).AudioContext = FakeAudioContext;
    (window as unknown as { WebSocket: unknown }).WebSocket = function FakeWS() {
      fakeWsInstance = {
        readyState: 1,
        send: vi.fn(),
        close: vi.fn(),
        onmessage: null,
      };
      return fakeWsInstance;
    };

    try {
      const { result } = renderHook(() =>
        useVoiceController({ conversationId: "conv-live-clear" })
      );

      await act(async () => {
        await result.current.startLiveSession();
      });

      act(() => {
        fakeWsInstance?.onmessage?.({
          data: JSON.stringify({ type: "input_transcript", text: "Tell me a joke." }),
        });
        fakeWsInstance?.onmessage?.({
          data: JSON.stringify({ type: "output_transcript", text: "Why did the DB break up?" }),
        });
      });

      expect(result.current.userTranscript).toBe("Tell me a joke.");
      expect(result.current.assistantTranscript).toBe("Why did the DB break up?");

      // Next user turn before turn_complete resets previous AI text cleanly
      act(() => {
        fakeWsInstance?.onmessage?.({
          data: JSON.stringify({ type: "input_transcript", text: "Another one." }),
        });
      });
      expect(result.current.userTranscript).toBe("Another one.");
      expect(result.current.assistantTranscript).toBe("");

      // turn_complete clears both current-turn preview buffers
      act(() => {
        fakeWsInstance?.onmessage?.({
          data: JSON.stringify({ type: "output_transcript", text: "No relation." }),
        });
        fakeWsInstance?.onmessage?.({
          data: JSON.stringify({ type: "turn_complete" }),
        });
      });
      expect(result.current.userTranscript).toBe("");
      expect(result.current.assistantTranscript).toBe("");
    } finally {
      window.AudioContext = origAudioCtx;
      window.WebSocket = origWebSocket;
    }
  });
});
