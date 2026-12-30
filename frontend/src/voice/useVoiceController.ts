import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Pcm24PlaybackQueue } from "./audioPlayback";
import {
  detectVoiceCapabilities,
  getSpeechRecognitionCtor,
  type VoiceCapabilities,
} from "./capabilities";

export type LiveVoiceStatus =
  | "idle"
  | "connecting"
  | "listening"
  | "speaking"
  | "reconnecting"
  | "fallback"
  | "error";

interface UseVoiceControllerOptions {
  conversationId: string;
  incognito?: boolean;
  onTurnTranscriptCommitted?: (conversationId?: string) => void;
  onDictationText?: (text: string) => void;
  onNotice?: (message: string) => void;
}

export interface VoiceControllerState {
  status: LiveVoiceStatus;
  capabilities: VoiceCapabilities;
  muted: boolean;
  pushToTalk: boolean;
  pttPressed: boolean;
  userTranscript: string;
  assistantTranscript: string;
  errorMessage: string | null;
  offerFallback: boolean;
  goAwayMessage: string | null;
  isDictating: boolean;
  isSpeakingTts: boolean;
  startLiveSession: (resolveConversationId?: () => Promise<string>) => Promise<void>;
  endLiveSession: () => void;
  reconnectLiveSession: () => Promise<void>;
  toggleMute: () => void;
  togglePushToTalk: () => void;
  setPttPressed: (pressed: boolean) => void;
  interrupt: () => void;
  startFallbackDictation: () => void;
  stopFallbackDictation: () => void;
  speakText: (text: string) => void;
  stopSpeakingTts: () => void;
  enterFallbackMode: () => void;
  dismissError: () => void;
}

function buildWebSocketUrl(conversationId: string): string {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/ws/voice?conversation_id=${encodeURIComponent(conversationId)}`;
}

/**
 * Append a streaming transcription chunk with clean spacing around sentence
 * boundaries (prevents smashing chunks together like "joke.Wow.") without
 * breaking mid-word subword deltas.
 */
export function appendTranscriptChunk(prev: string, chunk: string): string {
  const incoming = chunk;
  if (!incoming) return prev;
  if (!prev) return incoming.trimStart();

  const needsSpace =
    !/\s$/.test(prev) &&
    !/^\s/.test(incoming) &&
    /[.!?]$/.test(prev) &&
    /^[A-Za-z0-9"']/.test(incoming);

  const combined = needsSpace ? `${prev} ${incoming}` : `${prev}${incoming}`;
  return combined.replace(/[ \t]{2,}/g, " ");
}

export function useVoiceController({
  conversationId,
  incognito = false,
  onTurnTranscriptCommitted,
  onDictationText,
  onNotice,
}: UseVoiceControllerOptions): VoiceControllerState {
  const capabilities = useMemo(() => detectVoiceCapabilities(), []);

  const [status, setStatus] = useState<LiveVoiceStatus>("idle");
  const [muted, setMuted] = useState(false);
  const [pushToTalk, setPushToTalk] = useState(false);
  const [pttPressed, setPttPressedState] = useState(false);
  const [userTranscript, setUserTranscript] = useState("");
  const [assistantTranscript, setAssistantTranscript] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [offerFallback, setOfferFallback] = useState(false);
  const [goAwayMessage, setGoAwayMessage] = useState<string | null>(null);
  const [isDictating, setIsDictating] = useState(false);
  const [isSpeakingTts, setIsSpeakingTts] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const playbackRef = useRef<Pcm24PlaybackQueue | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const workletNodeRef = useRef<AudioWorkletNode | null>(null);
  const recognitionRef = useRef<{ stop: () => void; abort: () => void } | null>(null);

  const mutedRef = useRef(false);
  const pttRef = useRef(false);
  const pttPressedRef = useRef(false);
  const activeConvIdRef = useRef(conversationId);
  const startIdRef = useRef(0);
  const hasAssistantInTurnRef = useRef(false);

  useEffect(() => {
    activeConvIdRef.current = conversationId;
  }, [conversationId]);

  useEffect(() => {
    mutedRef.current = muted;
  }, [muted]);

  useEffect(() => {
    pttRef.current = pushToTalk;
  }, [pushToTalk]);

  useEffect(() => {
    pttPressedRef.current = pttPressed;
  }, [pttPressed]);

  const cleanupAudioAndSocket = useCallback(() => {
    // Invalidate any in-flight startLiveSession awaiting conversation/mic/AudioContext
    startIdRef.current += 1;
    if (workletNodeRef.current) {
      workletNodeRef.current.port.onmessage = null;
      workletNodeRef.current.disconnect();
      workletNodeRef.current = null;
    }
    if (mediaStreamRef.current) {
      for (const track of mediaStreamRef.current.getTracks()) {
        track.stop();
      }
      mediaStreamRef.current = null;
    }
    if (playbackRef.current) {
      playbackRef.current.flush();
      playbackRef.current = null;
    }
    if (wsRef.current) {
      try {
        if (wsRef.current.readyState === WebSocket.OPEN) {
          wsRef.current.send(JSON.stringify({ type: "end" }));
        }
        wsRef.current.close();
      } catch {
        // ignore close errors
      }
      wsRef.current = null;
    }
    if (audioCtxRef.current) {
      void audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
  }, []);

  useEffect(() => {
    return () => {
      cleanupAudioAndSocket();
      recognitionRef.current?.abort();
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, [cleanupAudioAndSocket]);

  const interrupt = useCallback(() => {
    playbackRef.current?.flush();
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "interrupt" }));
    }
    setStatus((prev) => (prev === "speaking" ? "listening" : prev));
  }, []);

  useEffect(() => {
    if (incognito) {
      cleanupAudioAndSocket();
      setStatus((prev) =>
        prev === "connecting" || prev === "listening" || prev === "speaking" || prev === "reconnecting"
          ? "idle"
          : prev
      );
    }
  }, [incognito, cleanupAudioAndSocket]);

  const startLiveSession = useCallback(async (resolveConversationId?: () => Promise<string>) => {
    if (incognito) {
      onNotice?.("Live Voice is disabled in Incognito mode.");
      return;
    }
    cleanupAudioAndSocket();
    const myStartId = ++startIdRef.current;
    setErrorMessage(null);
    setOfferFallback(false);
    setGoAwayMessage(null);
    setUserTranscript("");
    setAssistantTranscript("");
    hasAssistantInTurnRef.current = false;
    setStatus("connecting");

    // Initialize and resume AudioContext strictly inside the user gesture handler (iPhone Safari)
    const AudioCtxCtor =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtxCtor) {
      setStatus("error");
      setErrorMessage("Web Audio API is not supported in this browser.");
      setOfferFallback(true);
      return;
    }

    const ctx = new AudioCtxCtor();
    audioCtxRef.current = ctx;
    if (ctx.state === "suspended") {
      try {
        await ctx.resume();
      } catch {
        // continue gracefully; Safari may still warn
      }
      if (startIdRef.current !== myStartId) {
        void ctx.close().catch(() => {});
        return;
      }
    }
    playbackRef.current = new Pcm24PlaybackQueue(ctx);

    let targetConversationId = activeConvIdRef.current || conversationId;
    if (resolveConversationId) {
      try {
        targetConversationId = await resolveConversationId();
      } catch {
        if (startIdRef.current !== myStartId) return;
        setStatus("error");
        setErrorMessage("Could not create a new chat for Live voice.");
        return;
      }
      if (startIdRef.current !== myStartId) {
        return;
      }
    }
    activeConvIdRef.current = targetConversationId;

    if (startIdRef.current !== myStartId) {
      return;
    }

    const ws = new WebSocket(buildWebSocketUrl(targetConversationId));
    ws.binaryType = "arraybuffer";
    wsRef.current = ws;

    ws.onmessage = (event) => {
      if (event.data instanceof ArrayBuffer) {
        playbackRef.current?.enqueue(event.data);
        setStatus("speaking");
        return;
      }

      if (typeof event.data !== "string") return;
      let payload: Record<string, unknown>;
      try {
        payload = JSON.parse(event.data) as Record<string, unknown>;
      } catch {
        return;
      }

      const type = String(payload.type || "");
      if (type === "ready") {
        setStatus("listening");
      } else if (type === "input_transcript" && typeof payload.text === "string") {
        const chunk = payload.text;
        // If user starts speaking a new turn while previous AI text is still visible, reset live preview
        if (hasAssistantInTurnRef.current) {
          hasAssistantInTurnRef.current = false;
          setAssistantTranscript("");
          setUserTranscript(chunk.trimStart());
        } else {
          setUserTranscript((prev) => appendTranscriptChunk(prev, chunk));
        }
      } else if (type === "output_transcript" && typeof payload.text === "string") {
        hasAssistantInTurnRef.current = true;
        setAssistantTranscript((prev) => appendTranscriptChunk(prev, payload.text as string));
      } else if (type === "interrupted") {
        playbackRef.current?.flush();
        setStatus("listening");
      } else if (type === "turn_complete") {
        // Clear current-turn preview buffers since finished turns render in chat history above
        hasAssistantInTurnRef.current = false;
        setUserTranscript("");
        setAssistantTranscript("");
        setStatus("listening");
        onTurnTranscriptCommitted?.(activeConvIdRef.current);
      } else if (type === "go_away") {
        setGoAwayMessage(
          typeof payload.message === "string"
            ? payload.message
            : "Voice session expiring soon. Reconnect to continue."
        );
        setStatus("reconnecting");
      } else if (type === "error") {
        setErrorMessage(
          typeof payload.message === "string"
            ? payload.message
            : "Gemini Live voice error."
        );
        setOfferFallback(Boolean(payload.offer_fallback));
        setStatus("error");
      } else if (type === "session_ended") {
        onTurnTranscriptCommitted?.(activeConvIdRef.current);
      }
    };

    ws.onerror = () => {
      setErrorMessage("Could not connect to Live voice WebSocket (/ws/voice).");
      setOfferFallback(true);
      setStatus("error");
    };

    ws.onclose = () => {
      setStatus((prev) =>
        prev === "error" || prev === "fallback" || prev === "reconnecting" ? prev : "idle"
      );
      onTurnTranscriptCommitted?.(activeConvIdRef.current);
    };

    // Capture microphone with echo cancellation, noise suppression & AGC
    if (capabilities.hasGetUserMedia && capabilities.hasAudioWorklet) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
            channelCount: 1,
          },
        });
        if (startIdRef.current !== myStartId) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }
        mediaStreamRef.current = stream;

        await ctx.audioWorklet.addModule("/pcm-capture-worklet.js");
        if (startIdRef.current !== myStartId) {
          stream.getTracks().forEach((track) => track.stop());
          mediaStreamRef.current = null;
          return;
        }
        const sourceNode = ctx.createMediaStreamSource(stream);
        const workletNode = new AudioWorkletNode(ctx, "pcm-capture-processor");
        workletNodeRef.current = workletNode;

        workletNode.port.onmessage = (evt) => {
          const msg = evt.data as { type?: string; buffer?: ArrayBuffer; rms?: number };
          if (msg.type !== "pcm" || !msg.buffer) return;
          if (mutedRef.current) return;
          if (pttRef.current && !pttPressedRef.current) return;

          // Flush playback immediately on strong local barge-in speech
          if (playbackRef.current?.isPlaying && (msg.rms ?? 0) > 0.08) {
            playbackRef.current.flush();
            if (ws.readyState === WebSocket.OPEN) {
              ws.send(JSON.stringify({ type: "interrupt" }));
            }
          }

          if (ws.readyState === WebSocket.OPEN) {
            ws.send(msg.buffer);
          }
        };

        sourceNode.connect(workletNode);
      } catch (err) {
        onNotice?.(`Microphone unavailable (${(err as Error).message}). Text chat remains active.`);
      }
    } else {
      onNotice?.("AudioWorklet mic capture is unavailable in this browser; fallback options shown.");
    }
  }, [
    capabilities.hasAudioWorklet,
    capabilities.hasGetUserMedia,
    cleanupAudioAndSocket,
    conversationId,
    incognito,
    onNotice,
    onTurnTranscriptCommitted,
  ]);

  const endLiveSession = useCallback(() => {
    cleanupAudioAndSocket();
    hasAssistantInTurnRef.current = false;
    setUserTranscript("");
    setAssistantTranscript("");
    setGoAwayMessage(null);
    setStatus("idle");
    onTurnTranscriptCommitted?.();
  }, [cleanupAudioAndSocket, onTurnTranscriptCommitted]);

  const reconnectLiveSession = useCallback(async () => {
    await startLiveSession();
  }, [startLiveSession]);

  const toggleMute = useCallback(() => {
    setMuted((prev) => !prev);
  }, []);

  const togglePushToTalk = useCallback(() => {
    setPushToTalk((prev) => {
      const next = !prev;
      if (!next) setPttPressedState(false);
      return next;
    });
  }, []);

  const setPttPressed = useCallback(
    (pressed: boolean) => {
      setPttPressedState(pressed);
      if (pressed && playbackRef.current?.isPlaying) {
        interrupt();
      } else if (!pressed && wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: "audio_end" }));
      }
    },
    [interrupt]
  );

  const stopFallbackDictation = useCallback(() => {
    recognitionRef.current?.stop();
    recognitionRef.current = null;
    setIsDictating(false);
  }, []);

  const startFallbackDictation = useCallback(() => {
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      onNotice?.("Browser speech recognition is not supported on this device.");
      return;
    }
    if (isDictating) {
      stopFallbackDictation();
      return;
    }

    try {
      const recognition = new Ctor();
      recognition.lang = "en-US";
      recognition.interimResults = false;
      recognition.continuous = false;

      recognition.onresult = (event) => {
        const last = event.results[event.results.length - 1];
        const transcript = last?.[0]?.transcript?.trim();
        if (transcript) {
          onDictationText?.(transcript);
        }
      };
      recognition.onerror = () => {
        setIsDictating(false);
      };
      recognition.onend = () => {
        setIsDictating(false);
        recognitionRef.current = null;
      };

      recognitionRef.current = recognition;
      recognition.start();
      setIsDictating(true);
    } catch {
      setIsDictating(false);
      onNotice?.("Could not start browser speech recognition.");
    }
  }, [isDictating, onDictationText, onNotice, stopFallbackDictation]);

  const stopSpeakingTts = useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setIsSpeakingTts(false);
  }, []);

  const speakText = useCallback(
    (text: string) => {
      if (!capabilities.hasSpeechSynthesis) {
        onNotice?.("Browser text-to-speech is not supported on this device.");
        return;
      }
      window.speechSynthesis.cancel();
      const plain = text.replace(/[#*`_~>|]/g, " ").replace(/\s+/g, " ").trim();
      if (!plain) return;
      const utterance = new SpeechSynthesisUtterance(plain);
      utterance.onstart = () => setIsSpeakingTts(true);
      utterance.onend = () => setIsSpeakingTts(false);
      utterance.onerror = () => setIsSpeakingTts(false);
      window.speechSynthesis.speak(utterance);
    },
    [capabilities.hasSpeechSynthesis, onNotice]
  );

  const enterFallbackMode = useCallback(() => {
    cleanupAudioAndSocket();
    setStatus("fallback");
    setOfferFallback(false);
    setErrorMessage(null);
  }, [cleanupAudioAndSocket]);

  const dismissError = useCallback(() => {
    setErrorMessage(null);
    setOfferFallback(false);
    if (status === "error") setStatus("idle");
  }, [status]);

  return {
    status,
    capabilities,
    muted,
    pushToTalk,
    pttPressed,
    userTranscript,
    assistantTranscript,
    errorMessage,
    offerFallback,
    goAwayMessage,
    isDictating,
    isSpeakingTts,
    startLiveSession,
    endLiveSession,
    reconnectLiveSession,
    toggleMute,
    togglePushToTalk,
    setPttPressed,
    interrupt,
    startFallbackDictation,
    stopFallbackDictation,
    speakText,
    stopSpeakingTts,
    enterFallbackMode,
    dismissError,
  };
}
