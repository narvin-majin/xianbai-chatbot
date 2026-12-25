export interface VoiceCapabilities {
  hasGetUserMedia: boolean;
  hasAudioWorklet: boolean;
  hasSpeechRecognition: boolean;
  hasSpeechSynthesis: boolean;
}

type SpeechRecognitionCtor = new () => {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
};

export interface SpeechRecognitionEventLike {
  results: ArrayLike<{
    isFinal: boolean;
    0: { transcript: string };
  }>;
}

export function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const win = window as unknown as Record<string, unknown>;
  const ctor = win.SpeechRecognition ?? win.webkitSpeechRecognition;
  return typeof ctor === "function" ? (ctor as SpeechRecognitionCtor) : null;
}

export function detectVoiceCapabilities(): VoiceCapabilities {
  if (typeof window === "undefined") {
    return {
      hasGetUserMedia: false,
      hasAudioWorklet: false,
      hasSpeechRecognition: false,
      hasSpeechSynthesis: false,
    };
  }

  const nav = typeof navigator !== "undefined" ? navigator : null;
  const hasGetUserMedia = Boolean(nav?.mediaDevices && typeof nav.mediaDevices.getUserMedia === "function");
  const hasAudioWorklet = typeof AudioWorkletNode !== "undefined";
  const hasSpeechRecognition = getSpeechRecognitionCtor() !== null;
  const hasSpeechSynthesis =
    typeof window.speechSynthesis !== "undefined" &&
    typeof window.SpeechSynthesisUtterance !== "undefined";

  return {
    hasGetUserMedia,
    hasAudioWorklet,
    hasSpeechRecognition,
    hasSpeechSynthesis,
  };
}
