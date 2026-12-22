// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

'use client'

import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'
import {
  VoiceInputProvider,
  type VoiceInputControls,
} from '@/context/voice-input-context'
import type { useAutoVoiceTurn } from './use-auto-voice-turn'
import type { TurnPhase } from './turn-controller'

const labels: Record<TurnPhase, string> = {
  idle: 'Select Voice to start a new turn.',
  checking: 'Preparing audio...',
  listening: 'Listening. Pause for 1 second to submit.',
  transcribing: 'Transcribing...',
  generating: 'Generating a response...',
  playing: 'Playing the response...',
  stopping: 'Stopping...',
  fault: 'Stop not confirmed. Retry Stop or reconnect.',
}

export function AutoVoicePanel({
  auto,
  wakeWordPhrases,
  canWake,
  manual,
  onStop,
  children,
}: {
  auto: ReturnType<typeof useAutoVoiceTurn>
  wakeWordPhrases?: readonly string[]
  canWake: boolean
  manual: VoiceInputControls | null
  onStop: () => void
  children: ReactNode
}) {
  const waitingForWakeWord = auto.wakeWordReady && !auto.busy
  const status = waitingForWakeWord
    ? 'Waiting for the wake word.'
    : labels[auto.view.phase]
  const showWakeHint = auto.enabled && canWake && waitingForWakeWord

  return (
    <VoiceInputProvider
      value={auto.enabled || auto.busy ? auto.controls : manual}
    >
      <div className="min-w-0 space-y-2">
        <div className="border-border rounded-xl border p-3 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
            <label
              htmlFor="avatar-auto-voice"
              className="flex items-center gap-2"
            >
              <Switch
                id="avatar-auto-voice"
                checked={auto.enabled}
                onCheckedChange={auto.setEnabled}
                disabled={!!manual?.isRecording || !!manual?.isPending}
              />
              Automatic Voice Mode
            </label>
            {showWakeHint && !!wakeWordPhrases?.length && (
              <p
                role="status"
                data-testid="wake-word-hint"
                className="ml-auto text-right text-xl font-semibold leading-tight text-green-700 dark:text-green-400"
              >
                Say
                {wakeWordPhrases.map((phrase, index) => (
                  <span key={phrase}>
                    {index > 0 && ' or '}
                    <strong className="font-extrabold">「{phrase}」</strong>
                  </span>
                ))}
                to wake up
              </p>
            )}
            {auto.busy && (
              <Button
                size="sm"
                variant="destructive"
                onClick={onStop}
                data-testid="auto-voice-stop"
              >
                {auto.wakeWordReady ? 'End Conversation' : 'Stop'}
              </Button>
            )}
          </div>
          {auto.enabled && (
            <p role="status" className="text-muted-foreground mt-2 text-xs">
              {status}
            </p>
          )}
          {auto.enabled && !auto.wakeWordReady && (
            <p className="text-muted-foreground mt-1 text-xs">
              Wake Word Detection is unavailable. Standard Automatic Voice Mode
              is active.
            </p>
          )}
          {auto.view.error && (
            <p role="alert" className="text-destructive mt-2 text-xs">
              {auto.view.error}
            </p>
          )}
        </div>
        {children}
      </div>
    </VoiceInputProvider>
  )
}
