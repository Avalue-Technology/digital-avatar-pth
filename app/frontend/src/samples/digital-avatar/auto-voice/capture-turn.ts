// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

import { EndpointDetector, rms } from './endpoint-detector'

export class NoSpeechDetectedError extends Error {
  constructor() {
    super('No speech detected within 15 seconds. Select Voice to try again.')
    this.name = 'NoSpeechDetectedError'
  }
}

export function aborted(): DOMException {
  return new DOMException('Voice turn cancelled', 'AbortError')
}

/** One click, one recording. Aborting discards audio instead of transcribing. */
export async function captureTurn(
  signal: AbortSignal,
  onRecording: () => void,
): Promise<Blob> {
  signal.throwIfAborted()
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    },
  })
  let context: AudioContext | undefined
  try {
    signal.throwIfAborted()
    context = new AudioContext()
    await context.resume()
    signal.throwIfAborted()
    if (context.state !== 'running')
      throw new Error(
        'Microphone audio could not start. Select Voice to try again.',
      )
    const source = context.createMediaStreamSource(stream)
    const analyser = context.createAnalyser()
    analyser.fftSize = 2048
    source.connect(analyser)
    const samples = new Float32Array(analyser.fftSize)
    const recorder = new MediaRecorder(stream)
    const chunks: Blob[] = []
    const detector = new EndpointDetector(performance.now())
    return await new Promise<Blob>((resolve, reject) => {
      let settled = false
      let completed = false
      const finish = (error?: Error) => {
        if (settled) return
        settled = true
        clearInterval(timer)
        signal.removeEventListener('abort', cancel)
        recorder.onstop = null
        recorder.ondataavailable = null
        if (recorder.state !== 'inactive') recorder.stop()
        if (error) reject(error)
        else
          resolve(new Blob(chunks, { type: recorder.mimeType || 'audio/webm' }))
      }
      const cancel = () => finish(aborted())
      signal.addEventListener('abort', cancel, { once: true })
      recorder.ondataavailable = (event) => {
        if (!settled && event.data.size) chunks.push(event.data)
      }
      recorder.onerror = () =>
        finish(new Error('Recording failed. Check your microphone.'))
      recorder.onstop = () => {
        if (signal.aborted) finish(aborted())
        else if (completed) finish()
        else
          finish(
            new Error(
              'Microphone disconnected. The recording was not submitted.',
            ),
          )
      }
      const timer = setInterval(() => {
        if (signal.aborted) return cancel()
        if (context!.state !== 'running')
          return finish(
            new Error('Recording was interrupted. Nothing was submitted.'),
          )
        analyser.getFloatTimeDomainData(samples)
        const result = detector.sample(rms(samples), performance.now())
        if (result === 'continue') return
        clearInterval(timer)
        if (result === 'no-speech') return finish(new NoSpeechDetectedError())
        if (result === 'limit')
          return finish(
            new Error(
              'Recording exceeded 60 seconds. Nothing was submitted. Please ask a shorter question.',
            ),
          )
        completed = true
        recorder.stop()
      }, 50)
      try {
        recorder.start()
        onRecording()
      } catch (error) {
        finish(
          error instanceof Error
            ? error
            : new Error('Unable to start recording.'),
        )
      }
    })
  } finally {
    for (const track of stream.getTracks()) track.stop()
    if (context && context.state !== 'closed')
      await context.close().catch(() => {})
  }
}
