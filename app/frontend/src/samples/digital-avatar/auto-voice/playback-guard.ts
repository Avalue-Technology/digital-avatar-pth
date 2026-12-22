// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

import { AUTO_VOICE, rms } from './endpoint-detector'
import { playbackStatus, wait } from './turn-api'

/** Observe the received WebRTC stream without rerouting or duplicating playback. */
export async function monitorPlayback(video: HTMLVideoElement | null) {
  const stream = video?.srcObject
  if (
    !video ||
    !(stream instanceof MediaStream) ||
    !stream.getAudioTracks().length
  ) {
    throw new Error(
      'Avatar audio is not connected. Wait for the connection to complete.',
    )
  }
  if (video.muted || video.volume === 0) {
    throw new Error(
      'Unmute the avatar and enable audio playback before selecting Voice.',
    )
  }
  const context = new AudioContext()
  try {
    const resumed = context.resume()
    if (video.paused) await video.play()
    await resumed
    if (context.state !== 'running')
      throw new Error(
        'Audio monitoring could not start. Check your browser permissions and try again.',
      )
    const source = context.createMediaStreamSource(stream)
    const analyser = context.createAnalyser()
    analyser.fftSize = 2048
    source.connect(analyser)
    const samples = new Float32Array(analyser.fftSize)
    let lastSound = performance.now()
    const timer = setInterval(() => {
      if (context.state !== 'running' || video.paused || video.muted) {
        lastSound = performance.now()
        return
      }
      analyser.getFloatTimeDomainData(samples)
      if (rms(samples) >= 0.005) lastSound = performance.now()
    }, 50)
    return {
      quietFor: () =>
        context.state === 'running' ? performance.now() - lastSound : 0,
      close: () => {
        clearInterval(timer)
        source.disconnect()
        return context.close().catch(() => {})
      },
    }
  } catch (error) {
    await context.close().catch(() => {})
    throw error
  }
}

/** A completed LLM request alone never releases the Voice button. */
export async function waitForPlayback(
  session: string,
  baseline: number,
  monitor: Awaited<ReturnType<typeof monitorPlayback>>,
  signal: AbortSignal,
): Promise<void> {
  const started = performance.now()
  let idleSince: number | null = null
  while (performance.now() - started < AUTO_VOICE.playbackMs) {
    const status = await playbackStatus(session, signal)
    if (
      status.idle &&
      status.enqueued === baseline &&
      performance.now() - started > 30000
    ) {
      throw new Error(
        'No avatar audio received within 30 seconds. Check the speech and lipsync services.',
      )
    }
    if (
      status.enqueued > baseline &&
      status.idle &&
      status.pending_audio === 0 &&
      status.delivered + status.discarded >= status.enqueued
    ) {
      idleSince ??= performance.now()
      if (
        performance.now() - idleSince >= AUTO_VOICE.remoteQuietMs &&
        monitor.quietFor() >= AUTO_VOICE.remoteQuietMs
      )
        return
    } else {
      idleSince = null
    }
    await wait(AUTO_VOICE.pollMs, signal)
  }
  throw new Error(
    'Avatar playback timed out. A stop was requested. Check the lipsync logs.',
  )
}
