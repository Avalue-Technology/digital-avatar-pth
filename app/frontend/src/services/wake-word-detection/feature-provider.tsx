// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

'use client'

import { useCallback, useMemo } from 'react'
import {
  useFeatureHandles,
  useFeaturePublish,
  useSingletonGroup,
} from '@/context/feature-collector'
import { dispatchWakeWordDetected } from '@/context/wake-word-event'
import type { DetectionEvent } from './hooks/use-detection-events'
import { useWakeWordTrigger } from './hooks/use-wake-word-trigger'
import { useWakeWordHealth } from './hooks'
import { serviceConfig } from './config'

/**
 * Headless feature provider for the optional wake-word integration. Publishes
 * the Wake Word config group and, on detection, calls the `stt.startRecording`
 * handle exposed by the speech-to-text provider (a no-op when STT is excluded).
 * See docs/OPTIONAL-SERVICES.md.
 */
function modelKey(model: string) {
  return model
    .split(/[\\/]/)
    .pop()!
    .replace(/\.(onnx|tflite)$/i, '')
    .replace(/[_-]v?\d+(?:[._-]\d+)*$/i, '')
    .trim()
    .toLowerCase()
}

function wakePhrase(model: string) {
  const key = modelKey(model)
  const known = serviceConfig.availableModels?.find(
    (candidate) => modelKey(candidate.value) === key,
  )
  return known?.label ?? key
    .replace(/[_-]+/g, ' ')
    .trim()
    .replace(/\b[a-z]/g, (letter) => letter.toUpperCase())
}

export function WakeWordFeatureProvider() {
  const { getHandle } = useFeatureHandles()

  const onWakeWord = useCallback(
    (event: DetectionEvent) => {
      const useDefaultSttAction = dispatchWakeWordDetected({
        model: event.model,
        score: event.score,
        timestamp: event.timestamp,
      })
      if (useDefaultSttAction) getHandle('stt.startRecording')?.()
    },
    [getHandle],
  )

  const wakeWord = useWakeWordTrigger({ onWakeWord })

  const health = useWakeWordHealth(wakeWord.ready)
  const groups = useSingletonGroup(wakeWord.group)
  const exports = useMemo(() => {
    const modelNames =
      wakeWord.ready && !health.isError && health.data?.detection_active
        ? health.data.models ?? []
        : []
    return {
      wakeWordReady: wakeWord.ready,
      wakeWordPhrases: [...new Set(modelNames.map(wakePhrase).filter(Boolean))],
    }
  }, [wakeWord.ready, health.data, health.isError])

  useFeaturePublish('wake-word-detection', { groups, exports })

  return null
}
