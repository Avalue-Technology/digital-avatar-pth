// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

export const WAKE_WORD_DETECTED_EVENT = 'edge-ai-demo-studio:wake-word-detected'

export interface WakeWordEventDetail {
  model: string
  score: number
  timestamp: string
}

/**
 * Publish a cancelable browser event before the default Wake Word -> STT action.
 * A sample with a richer conversation state machine can prevent the default and
 * take ownership of the detected wake word without coupling the optional Wake
 * Word service to that sample.
 */
export function dispatchWakeWordDetected(detail: WakeWordEventDetail): boolean {
  return window.dispatchEvent(
    new CustomEvent<WakeWordEventDetail>(WAKE_WORD_DETECTED_EVENT, {
      detail,
      cancelable: true,
    }),
  )
}
