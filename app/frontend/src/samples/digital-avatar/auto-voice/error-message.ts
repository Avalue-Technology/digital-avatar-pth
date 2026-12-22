// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

/** Keep browser-localized errors from changing the language of this panel. */
export function voiceErrorMessage(
  error: unknown,
  fallback = 'Voice interaction failed. Please try again.',
): string {
  if (!(error instanceof Error)) return fallback
  if (['NotAllowedError', 'PermissionDeniedError'].includes(error.name)) {
    return 'Access denied. Check your browser permissions.'
  }
  if (['NotFoundError', 'DevicesNotFoundError'].includes(error.name)) {
    return 'No microphone found. Connect a microphone and try again.'
  }
  if (error.name === 'NotReadableError') {
    return 'The microphone is unavailable. Close other recording apps and try again.'
  }
  const message = error.message.trim()
  return message && !/[^\x20-\x7e]/.test(message) ? message : fallback
}
