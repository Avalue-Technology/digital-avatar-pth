// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

import type { SttScript } from '@/context/stt-script-context'

export interface PlaybackStatus {
  supported: boolean
  idle: boolean
  enqueued: number
  delivered: number
  discarded: number
  pending_audio: number
}

export async function playbackStatus(
  sessionId: string,
  signal: AbortSignal,
): Promise<PlaybackStatus> {
  const response = await fetch(
    `/api/lipsync/v1/lipsync/auto-voice/${encodeURIComponent(sessionId)}`,
    {
      signal,
      cache: 'no-store',
    },
  )
  if (!response.ok)
    throw new Error(
      `Unable to retrieve playback status. Verify the update and restart the services. HTTP ${response.status}`,
    )
  const status: PlaybackStatus = await response.json()
  if (!status.supported)
    throw new Error(
      'This lipsync version does not support automatic voice mode. Install the compatible update.',
    )
  return status
}

export async function transcribeTurn(
  audio: Blob,
  signal: AbortSignal,
  openccMode: SttScript = 'original',
): Promise<string> {
  const form = new FormData()
  const extension = audio.type.includes('mp4')
    ? 'mp4'
    : audio.type.includes('ogg')
      ? 'ogg'
      : 'webm'
  form.append('file', audio, `recording.${extension}`)
  form.append('language', 'auto')
  form.append('opencc_mode', openccMode)
  form.append('use_denoise', 'false')
  const response = await fetch('/api/speech-to-text/v1/audio/transcriptions', {
    method: 'POST',
    body: form,
    signal,
  })
  if (!response.ok)
    throw new Error(`Speech recognition failed. HTTP ${response.status}`)
  const result = await response.json()
  if (
    result.status === false ||
    typeof result.text !== 'string' ||
    !result.text.trim()
  ) {
    throw new Error('No speech was recognized. Nothing was submitted.')
  }
  return result.text.trim()
}

export async function cancelPlayback(sessionId: string): Promise<void> {
  const response = await fetch(
    `/api/lipsync/v1/lipsync/auto-voice/${encodeURIComponent(sessionId)}/cancel`,
    {
      method: 'POST',
      signal: AbortSignal.timeout(10000),
    },
  )
  if (!response.ok && response.status !== 404)
    throw new Error(`Unable to stop playback. HTTP ${response.status}`)
}

export function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    signal.throwIfAborted()
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', cancel)
      resolve()
    }, ms)
    const cancel = () => {
      clearTimeout(timer)
      reject(signal.reason)
    }
    signal.addEventListener('abort', cancel, { once: true })
  })
}
