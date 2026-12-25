/**
 * Scheduled 24 kHz 16-bit little-endian mono PCM playback queue.
 * Immediately flushes all active and queued nodes on barge-in.
 */
export class Pcm24PlaybackQueue {
  private readonly context: AudioContext;
  private readonly sampleRate = 24_000;
  private activeSources: Set<AudioBufferSourceNode> = new Set();
  private nextStartTime = 0;

  constructor(context: AudioContext) {
    this.context = context;
  }

  enqueue(pcmBytes: ArrayBuffer): void {
    const view = new Int16Array(pcmBytes);
    if (view.length === 0) return;

    const floatSamples = new Float32Array(view.length);
    for (let i = 0; i < view.length; i += 1) {
      floatSamples[i] = view[i] / 0x8000;
    }

    const buffer = this.context.createBuffer(1, floatSamples.length, this.sampleRate);
    buffer.copyToChannel(floatSamples, 0);

    const source = this.context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.context.destination);

    const now = this.context.currentTime;
    const startAt = this.nextStartTime > now ? this.nextStartTime : now + 0.02;
    this.nextStartTime = startAt + buffer.duration;

    this.activeSources.add(source);
    source.onended = () => {
      this.activeSources.delete(source);
    };
    source.start(startAt);
  }

  flush(): void {
    for (const source of this.activeSources) {
      try {
        source.stop();
        source.disconnect();
      } catch {
        // node may already have stopped
      }
    }
    this.activeSources.clear();
    this.nextStartTime = 0;
  }

  get isPlaying(): boolean {
    return this.activeSources.size > 0;
  }
}
