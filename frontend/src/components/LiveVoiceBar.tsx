import {
  AudioLines,
  Hand,
  Mic,
  MicOff,
  PhoneOff,
  RefreshCw,
  Square,
  Volume2,
  X,
} from "lucide-react";
import type { VoiceControllerState } from "../voice/useVoiceController";

interface LiveVoiceBarProps {
  voice: VoiceControllerState;
  liveModelLabel?: string;
}

const STATUS_LABELS: Record<VoiceControllerState["status"], string> = {
  idle: "Ready",
  connecting: "Connecting",
  listening: "Listening",
  speaking: "Speaking",
  reconnecting: "Session expiring soon",
  fallback: "Simple Voice Fallback",
  error: "Live voice unavailable",
};

export function LiveVoiceBar({ voice, liveModelLabel }: LiveVoiceBarProps) {
  if (voice.status === "idle" && !voice.errorMessage && !voice.goAwayMessage) {
    return null;
  }

  const canUseFallbackStt = voice.capabilities.hasSpeechRecognition;
  const canUseFallbackTts = voice.capabilities.hasSpeechSynthesis;
  const isLiveActive =
    voice.status === "connecting" ||
    voice.status === "listening" ||
    voice.status === "speaking" ||
    voice.status === "reconnecting";

  const statusText =
    isLiveActive && liveModelLabel
      ? `${STATUS_LABELS[voice.status]} · ${liveModelLabel}`
      : STATUS_LABELS[voice.status];

  return (
    <div
      className={`live-voice-bar ${voice.status}`}
      role="region"
      aria-label="Voice mode controls"
      data-testid="live-voice-bar"
    >
      <div className="live-voice-top">
        <div className="live-voice-status">
          <span className={`voice-dot ${voice.status}`} aria-hidden="true" />
          <span className="live-voice-label">{statusText}</span>
          {isLiveActive && (
            <span
              className="live-voice-model-badge"
              title="Voice uses the Default Voice Model configured in Settings (separate from chat model)."
            >
              Default Voice Model
            </span>
          )}
        </div>

        <div className="live-voice-controls">
          {isLiveActive && (
            <>
              <button
                type="button"
                className={`voice-ctrl-btn ${voice.muted ? "active" : ""}`}
                onClick={voice.toggleMute}
                aria-pressed={voice.muted}
                aria-label={voice.muted ? "Unmute microphone" : "Mute microphone"}
              >
                {voice.muted ? <MicOff size={15} /> : <Mic size={15} />}
                <span>{voice.muted ? "Muted" : "Mute"}</span>
              </button>

              <button
                type="button"
                className={`voice-ctrl-btn ${voice.pushToTalk ? "active" : ""}`}
                onClick={voice.togglePushToTalk}
                aria-pressed={voice.pushToTalk}
                aria-label="Toggle push-to-talk"
              >
                <Hand size={15} />
                <span>PTT</span>
              </button>

              {voice.pushToTalk && (
                <button
                  type="button"
                  className={`voice-ctrl-btn ptt-hold ${voice.pttPressed ? "pressed" : ""}`}
                  onPointerDown={() => voice.setPttPressed(true)}
                  onPointerUp={() => voice.setPttPressed(false)}
                  onPointerLeave={() => voice.setPttPressed(false)}
                  aria-label="Hold to talk"
                >
                  <AudioLines size={15} />
                  <span>{voice.pttPressed ? "Release" : "Hold"}</span>
                </button>
              )}

              {voice.status === "speaking" && (
                <button
                  type="button"
                  className="voice-ctrl-btn"
                  onClick={voice.interrupt}
                  aria-label="Interrupt voice reply"
                >
                  <Square size={12} fill="currentColor" />
                  <span>Interrupt</span>
                </button>
              )}

              {voice.goAwayMessage && (
                <button
                  type="button"
                  className="voice-ctrl-btn reconnect"
                  onClick={() => void voice.reconnectLiveSession()}
                  aria-label="Reconnect voice session"
                >
                  <RefreshCw size={14} />
                  <span>Reconnect</span>
                </button>
              )}

              <button
                type="button"
                className="voice-ctrl-btn danger"
                onClick={voice.endLiveSession}
                aria-label="End live voice session"
              >
                <PhoneOff size={14} />
                <span>End</span>
              </button>
            </>
          )}

          {voice.status === "fallback" && (
            <>
              {canUseFallbackStt ? (
                <button
                  type="button"
                  className={`voice-ctrl-btn ${voice.isDictating ? "active" : ""}`}
                  onClick={voice.startFallbackDictation}
                  aria-label={voice.isDictating ? "Stop dictation" : "Start dictation"}
                >
                  <Mic size={15} />
                  <span>{voice.isDictating ? "Stop" : "Dictate"}</span>
                </button>
              ) : (
                <span className="voice-unsupported-tag" data-testid="stt-unsupported">
                  Browser dictation unavailable
                </span>
              )}

              {!canUseFallbackTts && (
                <span className="voice-unsupported-tag" data-testid="tts-unsupported">
                  TTS unavailable
                </span>
              )}

              {voice.isSpeakingTts && (
                <button
                  type="button"
                  className="voice-ctrl-btn"
                  onClick={voice.stopSpeakingTts}
                  aria-label="Stop speech output"
                >
                  <Volume2 size={14} />
                  <span>Stop TTS</span>
                </button>
              )}

              <button
                type="button"
                className="voice-ctrl-btn"
                onClick={voice.dismissError}
                aria-label="Exit simple voice fallback"
              >
                <X size={14} />
                <span>Close</span>
              </button>
            </>
          )}

          {voice.status === "error" && (
            <button
              type="button"
              className="voice-ctrl-btn"
              onClick={voice.dismissError}
              aria-label="Dismiss voice error"
            >
              <X size={14} />
            </button>
          )}
        </div>
      </div>

      {voice.goAwayMessage && (
        <div className="live-voice-notice warn" data-testid="go-away-notice">
          {voice.goAwayMessage}
        </div>
      )}

      {voice.errorMessage && (
        <div className="live-voice-notice error" data-testid="voice-error-notice">
          <span>{voice.errorMessage}</span>
          {voice.offerFallback && (
            <div className="voice-fallback-actions">
              {(canUseFallbackStt || canUseFallbackTts) ? (
                <button
                  type="button"
                  className="voice-ctrl-btn active"
                  onClick={voice.enterFallbackMode}
                >
                  Use Simple Voice Fallback
                </button>
              ) : (
                <span className="voice-unsupported-tag" data-testid="fallback-unavailable">
                  Browser voice fallback unavailable on this device — continue with text chat.
                </span>
              )}
            </div>
          )}
        </div>
      )}

      {(voice.userTranscript || voice.assistantTranscript) && (
        <div className="live-voice-transcripts">
          {voice.userTranscript && (
            <div className="voice-tx-line user">
              <strong>You:</strong> {voice.userTranscript}
            </div>
          )}
          {voice.assistantTranscript && (
            <div className="voice-tx-line assistant">
              <strong>AI:</strong> {voice.assistantTranscript}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
