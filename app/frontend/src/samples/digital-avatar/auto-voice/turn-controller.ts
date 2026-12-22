// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

import { AUTO_VOICE } from './endpoint-detector'
import { voiceErrorMessage } from './error-message'
import { NoSpeechDetectedError } from './capture-turn'

export type TurnPhase =
  | 'idle'
  | 'checking'
  | 'listening'
  | 'transcribing'
  | 'generating'
  | 'playing'
  | 'stopping'
  | 'fault'
export interface TurnView {
  phase: TurnPhase
  error: string | null
}
export type TurnOutcome = 'completed' | 'no-speech' | 'failed' | 'cancelled'
export interface TurnDriver {
  check: (signal: AbortSignal) => Promise<{ idle: boolean; enqueued: number }>
  monitor: (signal: AbortSignal) => Promise<{ close: () => Promise<void> }>
  capture: (signal: AbortSignal, onRecording: () => void) => Promise<Blob>
  transcribe: (blob: Blob, signal: AbortSignal) => Promise<string>
  send: (text: string) => Promise<void> | undefined
  showText: (text: string) => void
  chatFailed: () => boolean
  playback: (baseline: number, signal: AbortSignal) => Promise<void>
  stop: () => Promise<void>
}

function stage<T>(
  controller: AbortController,
  ms: number,
  message: string,
  work: () => Promise<T>,
): Promise<T> {
  const { signal } = controller
  signal.throwIfAborted()
  return new Promise((resolve, reject) => {
    let settled = false
    const finish = (done: () => void) => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      signal.removeEventListener('abort', abort)
      done()
    }
    const abort = () => finish(() => reject(signal.reason))
    signal.addEventListener('abort', abort, { once: true })
    const timer = setTimeout(() => controller.abort(new Error(message)), ms)
    Promise.resolve()
      .then(() => {
        signal.throwIfAborted()
        return work()
      })
      .then(
        (value) => finish(() => resolve(value)),
        (error: unknown) => finish(() => reject(error)),
      )
  })
}

/** Generation tokens prevent late STT/capture completions from sending a turn. */
export class VoiceTurnController {
  private sequence = 0
  private controller: AbortController | null = null
  private driver: TurnDriver | null = null
  private stopping: Promise<void> | null = null
  private phase: TurnPhase = 'idle'

  constructor(private readonly publish: (view: TurnView) => void) {}

  get busy() {
    return this.phase !== 'idle'
  }

  private update(phase: TurnPhase, error: string | null = null) {
    this.phase = phase
    this.publish({ phase, error })
  }

  async run(driver: TurnDriver): Promise<TurnOutcome> {
    if (this.busy) return 'cancelled'
    this.driver = driver
    const token = ++this.sequence
    const controller = new AbortController()
    this.controller = controller
    let monitor: Awaited<ReturnType<TurnDriver['monitor']>> | undefined
    let attemptedSend = false
    let failure: string | null = null
    let fault = false
    let outcome: TurnOutcome = 'completed'
    const current = () => {
      controller.signal.throwIfAborted()
      if (token !== this.sequence) throw new Error('Cancelled voice turn')
    }
    this.update('checking')
    try {
      // Create browser audio contexts from the user's click, before network waits.
      monitor = await stage(
        controller,
        15000,
        'Audio setup timed out. Check your browser permissions.',
        () => driver.monitor(controller.signal),
      )
      current()
      const baseline = await stage(
        controller,
        10000,
        'The playback status check timed out.',
        () => driver.check(controller.signal),
      )
      current()
      if (!baseline.idle)
        throw new Error(
          'The avatar is still speaking. Wait before selecting Voice.',
        )
      const audio = await stage(
        controller,
        AUTO_VOICE.recordingMs + 15000,
        'Recording timed out. Check your microphone permissions.',
        () =>
          driver.capture(controller.signal, () => {
            if (token === this.sequence && !controller.signal.aborted)
              this.update('listening')
          }),
      )
      current()
      this.update('transcribing')
      const text = (
        await stage(
          controller,
          AUTO_VOICE.transcriptionMs,
          'Speech recognition timed out. Nothing was submitted.',
          () => driver.transcribe(audio, controller.signal),
        )
      ).trim()
      current()
      if (!text)
        throw new Error('No speech was recognized. Nothing was submitted.')
      driver.showText(text)
      this.update('generating')
      attemptedSend = true
      await stage(
        controller,
        AUTO_VOICE.answerMs,
        'Response generation timed out. A stop was requested.',
        async () => {
          current()
          const completion = driver.send(text)
          if (!completion)
            throw new Error(
              'The model is busy. Your text remains in the input field and was not submitted.',
            )
          await completion
        },
      )
      current()
      if (driver.chatFailed())
        throw new Error(
          'Response generation failed. Check the language model and retrieval services.',
        )
      this.update('playing')
      await stage(
        controller,
        AUTO_VOICE.playbackMs + 10000,
        'Avatar playback timed out. A stop was requested.',
        () => driver.playback(baseline.enqueued, controller.signal),
      )
      current()
    } catch (error) {
      if (token !== this.sequence) return 'cancelled'
      outcome =
        error instanceof NoSpeechDetectedError
          ? 'no-speech'
          : controller.signal.aborted && error instanceof DOMException
            ? 'cancelled'
            : 'failed'
      failure = voiceErrorMessage(error)
      controller.abort(error)
      if (attemptedSend) {
        this.update('stopping', failure)
        try {
          await driver.stop()
        } catch {
          fault = true
          failure +=
            ' Stop was not confirmed. Retry Stop or disconnect and reconnect.'
        }
      }
    } finally {
      await monitor?.close()
      if (token === this.sequence) {
        this.controller = null
        this.update(fault ? 'fault' : 'idle', failure)
      }
    }
    return outcome
  }

  clearIdleError() {
    if (this.phase === 'idle') this.update('idle')
  }

  cancel(): Promise<void> {
    if (this.stopping) return this.stopping
    if (!this.driver || !this.busy) return Promise.resolve()
    const token = ++this.sequence
    this.controller?.abort(
      new DOMException('Voice turn cancelled', 'AbortError'),
    )
    this.controller = null
    this.update('stopping')
    const stopping = this.driver
      .stop()
      .then(
        () => {
          if (token === this.sequence) this.update('idle')
        },
        (error: unknown) => {
          if (token === this.sequence)
            this.update(
              'fault',
              `${voiceErrorMessage(error, 'Unable to stop playback.')} Retry Stop or disconnect and reconnect.`,
            )
        },
      )
      .finally(() => {
        if (this.stopping === stopping) this.stopping = null
      })
    this.stopping = stopping
    return stopping
  }

  dispose() {
    ++this.sequence
    this.controller?.abort(
      new DOMException('Voice turn disposed', 'AbortError'),
    )
    if (this.busy && !this.stopping) void this.driver?.stop().catch(() => {})
    this.phase = 'idle'
  }

  disconnected() {
    this.dispose()
    this.stopping = null
    this.driver = null
    this.update('idle')
  }
}
