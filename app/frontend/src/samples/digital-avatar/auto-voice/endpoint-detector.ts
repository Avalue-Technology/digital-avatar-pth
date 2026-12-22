// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

export const AUTO_VOICE = {
  silenceMs: 1000,
  speechMs: 200,
  speechRms: 0.018,
  noSpeechMs: 15000,
  recordingMs: 60000,
  transcriptionMs: 90000,
  answerMs: 180000,
  playbackMs: 180000,
  remoteQuietMs: 1500,
  pollMs: 250,
} as const

/** Sound activity endpointing; it does not infer linguistic completeness. */
export class EndpointDetector {
  private candidateAt: number | null = null
  private lastSoundAt: number | null = null
  private speech = false

  constructor(
    private readonly startedAt: number,
    private readonly threshold: number = AUTO_VOICE.speechRms,
  ) {}

  sample(
    rms: number,
    now: number,
  ): 'continue' | 'complete' | 'no-speech' | 'limit' {
    if (now - this.startedAt >= AUTO_VOICE.recordingMs) return 'limit'
    if (rms >= this.threshold) {
      this.candidateAt ??= now
      if (now - this.candidateAt >= AUTO_VOICE.speechMs) this.speech = true
      if (this.speech) this.lastSoundAt = now
    } else {
      this.candidateAt = null
      if (this.speech && now - this.lastSoundAt! >= AUTO_VOICE.silenceMs) {
        return 'complete'
      }
    }
    if (!this.speech && now - this.startedAt >= AUTO_VOICE.noSpeechMs) {
      return 'no-speech'
    }
    return 'continue'
  }
}

export function rms(samples: Float32Array): number {
  let sum = 0
  for (const sample of samples) sum += sample * sample
  return Math.sqrt(sum / Math.max(1, samples.length))
}
