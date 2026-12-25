/* eslint-disable no-undef */
/**
 * AudioWorkletProcessor that downsamples microphone Float32 input
 * (e.g., 48 kHz on iPhone Safari) to 16 kHz, 16-bit little-endian mono PCM
 * and emits ~100ms (1,600-sample / 3,200-byte) ArrayBuffer chunks.
 */
class PcmCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetSampleRate = 16000;
    this.chunkSamples = 1600; // 100ms at 16 kHz
    this.ratio = sampleRate / this.targetSampleRate;
    this.residual = 0;
    this.pcmBuffer = new Int16Array(this.chunkSamples);
    this.writeIndex = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) {
      return true;
    }

    const channel = input[0];
    let energySum = 0;
    let position = this.residual;

    while (position < channel.length) {
      const idx = Math.floor(position);
      const nextIdx = Math.min(idx + 1, channel.length - 1);
      const frac = position - idx;
      // Linear interpolation for smooth downsampling from 44.1/48 kHz -> 16 kHz
      const sample = channel[idx] * (1 - frac) + channel[nextIdx] * frac;
      energySum += sample * sample;

      const clamped = Math.max(-1, Math.min(1, sample));
      this.pcmBuffer[this.writeIndex++] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;

      if (this.writeIndex >= this.chunkSamples) {
        const out = new Int16Array(this.pcmBuffer);
        const rms = Math.sqrt(energySum / this.chunkSamples);
        this.port.postMessage(
          { type: "pcm", buffer: out.buffer, rms },
          [out.buffer]
        );
        this.writeIndex = 0;
        energySum = 0;
      }

      position += this.ratio;
    }

    this.residual = position - channel.length;
    return true;
  }
}

registerProcessor("pcm-capture-processor", PcmCaptureProcessor);
