// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

'use client'

import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'
import type { VoiceInputControls } from '@/context/voice-input-context'
import type { SttScript } from '@/context/stt-script-context'
import { WAKE_WORD_DETECTED_EVENT } from '@/context/wake-word-event'
import { captureTurn } from './capture-turn'
import { monitorPlayback, waitForPlayback } from './playback-guard'
import {
  cancelPlayback,
  playbackStatus,
  transcribeTurn,
  wait,
} from './turn-api'
import { VoiceTurnController, type TurnView } from './turn-controller'

interface AutoVoiceOptions {
  initialEnabled?: boolean
  sessionId: string | null
  sttScript?: SttScript
  available: boolean
  wakeWordReady: boolean
  chatStatus: string
  videoRef: RefObject<HTMLVideoElement | null>
  sendText: (text: string) => Promise<void> | undefined
  setInput: (text: string) => void
  stopGeneration: () => unknown
}

export function useAutoVoiceTurn(options: AutoVoiceOptions) {
  const [enabled, setEnabledState] = useState(
    () => options.initialEnabled ?? false,
  )
  const [view, setView] = useState<TurnView>({ phase: 'idle', error: null })
  const [conversationActive, setConversationActive] = useState(false)
  const [controller] = useState(() => new VoiceTurnController(setView))
  const latest = useRef(options)
  const enabledRef = useRef(enabled)
  const conversationRef = useRef(false)
  useEffect(() => {
    latest.current = options
  }, [options])
  useEffect(() => {
    enabledRef.current = enabled
  }, [enabled])

  const runTurn = useCallback(async () => {
    const current = latest.current
    if (
      !enabledRef.current ||
      !current.available ||
      !current.sessionId ||
      controller.busy ||
      ['submitted', 'streaming'].includes(current.chatStatus)
    )
      return 'cancelled' as const
    const session = current.sessionId
    let monitor: Awaited<ReturnType<typeof monitorPlayback>> | undefined
    return controller.run({
      check: (signal) => playbackStatus(session, signal),
      monitor: async (signal) => {
        signal.throwIfAborted()
        monitor = await monitorPlayback(current.videoRef.current)
        if (signal.aborted) {
          await monitor.close()
          signal.throwIfAborted()
        }
        return monitor
      },
      capture: captureTurn,
      transcribe: (audio, signal) =>
        transcribeTurn(audio, signal, current.sttScript ?? 'original'),
      send: current.sendText,
      showText: current.setInput,
      chatFailed: () => latest.current.chatStatus === 'error',
      playback: (baseline, signal) =>
        waitForPlayback(session, baseline, monitor!, signal),
      stop: async () => {
        current.stopGeneration()
        await cancelPlayback(session)
        // Wait for already in-flight pipeline work to settle. No auto restart.
        const signal = AbortSignal.timeout(12000)
        while (true) {
          const status = await playbackStatus(session, signal)
          if (status.idle) break
          await wait(250, signal)
        }
        await wait(1500, signal)
      },
    })
  }, [controller])

  const finishConversation = useCallback(() => {
    conversationRef.current = false
    setConversationActive(false)
  }, [])

  const startConversation = useCallback(() => {
    const current = latest.current
    if (
      conversationRef.current ||
      !enabledRef.current ||
      !current.wakeWordReady ||
      !current.available ||
      !current.sessionId ||
      controller.busy
    )
      return
    conversationRef.current = true
    setConversationActive(true)
    void (async () => {
      try {
        while (conversationRef.current) {
          const outcome = await runTurn()
          if (!conversationRef.current) break
          if (outcome === 'completed') continue
          if (outcome === 'no-speech') controller.clearIdleError()
          break
        }
      } finally {
        finishConversation()
      }
    })()
  }, [controller, finishConversation, runTurn])

  const start = useCallback(() => {
    if (latest.current.wakeWordReady) return
    void runTurn()
  }, [runTurn])

  useEffect(() => {
    const onWakeWord = (event: Event) => {
      if (!enabledRef.current || !latest.current.wakeWordReady) return
      event.preventDefault()
      startConversation()
    }
    window.addEventListener(WAKE_WORD_DETECTED_EVENT, onWakeWord)
    return () =>
      window.removeEventListener(WAKE_WORD_DETECTED_EVENT, onWakeWord)
  }, [startConversation])

  const cancel = useCallback(() => {
    finishConversation()
    return controller.cancel()
  }, [controller, finishConversation])
  const setEnabled = useCallback(
    (next: boolean) => {
      setEnabledState(next)
      if (!next) {
        finishConversation()
        void controller.cancel()
      }
    },
    [controller, finishConversation],
  )

  useEffect(() => {
    if (!options.sessionId) controller.disconnected()
    else if (!options.available) void controller.cancel()
  }, [options.available, options.sessionId, controller])
  useEffect(() => {
    if (options.wakeWordReady || !conversationRef.current) return
    finishConversation()
    void controller.cancel()
  }, [options.wakeWordReady, controller, finishConversation])
  useEffect(() => () => controller.dispose(), [controller])

  const busy = view.phase !== 'idle' || conversationActive
  const controls: VoiceInputControls = {
    // The existing mic button uses isPending to disable itself through ALL stages.
    isRecording: false,
    isPending: options.wakeWordReady || busy || !options.available,
    micError: view.error,
    startRecording: start,
    stopRecording: () => {
      void cancel()
    },
  }
  return {
    enabled,
    setEnabled,
    busy,
    view,
    controls,
    cancel,
    conversationActive,
    wakeWordReady: options.wakeWordReady,
  }
}
