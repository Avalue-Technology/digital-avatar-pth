// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import {
  AvatarLaunchProvider,
  type AvatarLaunchConfig,
  useAvatarLaunchConfig,
} from '@/context/avatar-launch-context'
import { useGetService } from '@/context/service-status-context'
import { useFeatureCollector } from '@/context/feature-collector'
import {
  FeatureContexts,
  sttOnlineFromExports,
} from '@/samples/common/feature-providers/feature-contexts'
import { useFeatureProviders } from '@/samples/common/feature-providers/use-feature-providers'
import { useTextGenerationParams } from '@/samples/common/hooks/use-text-generation-params'
import { useTtsParams } from '@/services/text-to-speech/hooks/use-tts-params'
import { useTextGenChat } from '@/services/text-generation/hooks/use-chat'
import { AvatarStream } from '@/services/lipsync/components/avatar-stream'
import {
  buildIceConfig,
  useLipsyncOffer,
  waitForIceGathering,
} from '@/services/lipsync/hooks'
import type { Sample } from '../types'
import { ChatPanel } from './components/chat-panel'
import { OpenccMenu } from './components/opencc-menu'
import {
  SttScriptProvider,
  useOpenccSettings,
  useSttScript,
} from '@/context/stt-script-context'
import { SampleParamsSlot } from '../common/sample-params-slot'
import { AutoVoicePanel } from './auto-voice/auto-voice-panel'
import { useAutoVoiceTurn } from './auto-voice/use-auto-voice-turn'

// Optional-service feature integrations this sample wires (explicit opt-in).
// TTS + lipsync are required (handled directly). See docs/OPTIONAL-SERVICES.md.
const FEATURE_SERVICES = [
  'speech-to-text',
  'wake-word-detection',
  'vectordb',
  'mcp',
]

type SpeechDefaults = {
  ttsLanguage: string
  ttsVoice: string
}

const FALLBACK_SPEECH_DEFAULTS: SpeechDefaults = {
  ttsLanguage: 'Chinese',
  ttsVoice: 'zf_xiaoxiao',
}

export function DigitalAvatarDemo({ sample }: { sample: Sample }) {
  const [speechDefaults, setSpeechDefaults] =
    useState<SpeechDefaults | null>(null)
  const [launchConfig, setLaunchConfig] = useState<AvatarLaunchConfig | null>(
    null,
  )
  const [startupError, setStartupError] = useState<string | null>(null)

  useEffect(() => {
    let active = true

    const getJson = async <T,>(url: string): Promise<T> => {
      const response = await fetch(url, { cache: 'no-store' })
      const body = await response.json()
      if (!response.ok) {
        throw new Error(
          typeof body?.error === 'string'
            ? body.error
            : `${url} request failed: ${response.status}`,
        )
      }
      return body as T
    }

    Promise.all([
      getJson<Partial<SpeechDefaults>>('/api/settings/speech-defaults').catch(
        () => FALLBACK_SPEECH_DEFAULTS,
      ),
      getJson<AvatarLaunchConfig>('/api/settings/avatar-launch'),
    ])
      .then(([defaults, launch]) => {
        if (!active) return
        setSpeechDefaults({
          ttsLanguage:
            typeof defaults.ttsLanguage === 'string'
              ? defaults.ttsLanguage
              : FALLBACK_SPEECH_DEFAULTS.ttsLanguage,
          ttsVoice:
            typeof defaults.ttsVoice === 'string'
              ? defaults.ttsVoice
              : FALLBACK_SPEECH_DEFAULTS.ttsVoice,
        })
        setLaunchConfig(launch)
      })
      .catch((error) => {
        if (!active) return
        setStartupError(
          error instanceof Error
            ? error.message
            : 'Unable to load Digital Avatar startup settings.',
        )
      })

    return () => {
      active = false
    }
  }, [])

  if (startupError) {
    return (
      <div className="border-destructive/40 bg-destructive/5 text-destructive rounded-lg border p-4 text-sm">
        Digital Avatar startup configuration failed: {startupError}
      </div>
    )
  }
  if (speechDefaults === null || launchConfig === null) return null

  return (
    <AvatarLaunchProvider value={launchConfig}>
      <SttScriptProvider initialMode={launchConfig.openccMode}>
        <DigitalAvatarContent sample={sample} speechDefaults={speechDefaults} />
      </SttScriptProvider>
    </AvatarLaunchProvider>
  )
}

function DigitalAvatarContent({
  sample,
  speechDefaults,
}: {
  sample: Sample
  speechDefaults: SpeechDefaults
}) {
  const {
    enabled: openccEnabled,
    target: openccTarget,
    setEnabled: setOpenccEnabled,
    setTarget: setOpenccTarget,
  } = useOpenccSettings()
  const sttScript = useSttScript()
  const launchConfig = useAvatarLaunchConfig()
  const textGen = useTextGenerationParams({
    initial: {
      disableReasoning: true,
      maxTokens: 1024,
      temperature: 0.2,
      topP: 0.8,
      topK: 35,
      repetitionPenalty: 1,
      systemPrompt: launchConfig.systemPrompt,
    },
    explicitInitialParams: true,
  })
  const tts = useTtsParams(sample.id, {
    optional: false,
    initial: {
      language: speechDefaults.ttsLanguage,
      voice: speechDefaults.ttsVoice,
    },
  })

  const featureProviders = useFeatureProviders(FEATURE_SERVICES)
  const collector = useFeatureCollector(FEATURE_SERVICES)
  const sttOnline = sttOnlineFromExports(collector.exports)
  const wakeWordReady = collector.exports.wakeWordReady ?? false

  const [sessionId, setSessionId] = useState<string | null>(null)
  const [statusMessage, setStatusMessage] = useState<string | null>(null)
  const [isConnecting, setIsConnecting] = useState(false)
  const [isMediaConnected, setIsMediaConnected] = useState(false)

  const videoRef = useRef<HTMLVideoElement>(null)
  const pcRef = useRef<RTCPeerConnection | null>(null)
  const iceGatheringTimedOutRef = useRef(false)
  const autoConnectAttemptedRef = useRef(false)
  const disconnectTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(
    null,
  )

  const { mutateAsync: offerMutateAsync } = useLipsyncOffer()
  const lipsyncService = useGetService('lipsync')
  const ttsService = useGetService('text-to-speech')
  const textGenService = useGetService('text-generation')
  const isMultimodal = textGenService?.currentModelType === 'multimodal'
  const clientIceServerUrl = (
    lipsyncService?.metadata as { clientIceServerUrl?: string } | undefined
  )?.clientIceServerUrl

  const connect = useCallback(async () => {
    setStatusMessage(null)
    setIsConnecting(true)
    setIsMediaConnected(false)
    iceGatheringTimedOutRef.current = false

    let createdPc: RTCPeerConnection | null = null
    try {
      const pc = new RTCPeerConnection(
        buildIceConfig(clientIceServerUrl, 'stun'),
      )
      createdPc = pc

      pc.addEventListener('track', (event) => {
        if (videoRef.current && event.streams[0]) {
          videoRef.current.srcObject = event.streams[0]
        }
      })

      pc.addEventListener('connectionstatechange', () => {
        if (pc.connectionState === 'connected') {
          if (disconnectTimeoutRef.current) {
            clearTimeout(disconnectTimeoutRef.current)
            disconnectTimeoutRef.current = null
          }
          iceGatheringTimedOutRef.current = false
          setIsMediaConnected(true)
          setStatusMessage('Connected')
        } else if (pc.connectionState === 'failed') {
          if (disconnectTimeoutRef.current) {
            clearTimeout(disconnectTimeoutRef.current)
            disconnectTimeoutRef.current = null
          }
          setSessionId(null)
          setStatusMessage(null)
          toast.error(
            iceGatheringTimedOutRef.current
              ? 'Could not establish media connection — check the configured ICE server'
              : 'WebRTC connection lost',
          )
        } else if (pc.connectionState === 'disconnected') {
          setStatusMessage('Reconnecting...')
          if (!disconnectTimeoutRef.current) {
            disconnectTimeoutRef.current = setTimeout(() => {
              disconnectTimeoutRef.current = null
              if (pc.connectionState !== 'connected') {
                setSessionId(null)
                setStatusMessage(null)
                toast.error('WebRTC connection lost')
              }
            }, 10_000)
          }
        }
      })

      pc.addTransceiver('video', { direction: 'recvonly' })
      pc.addTransceiver('audio', { direction: 'recvonly' })

      const offer = await pc.createOffer()
      await pc.setLocalDescription(offer)

      const gatheringCompleted = await waitForIceGathering(pc)
      if (!gatheringCompleted) {
        iceGatheringTimedOutRef.current = true
        toast.warning(
          'ICE gathering timed out — the configured ICE server may be unreachable. Trying to connect anyway…',
        )
      }

      const answer = await offerMutateAsync({
        sdp: pc.localDescription?.sdp ?? offer.sdp,
        type: (pc.localDescription?.type ?? offer.type) as RTCSdpType,
      })

      await pc.setRemoteDescription(
        new RTCSessionDescription({ sdp: answer.sdp, type: answer.type }),
      )

      pcRef.current = pc
      setSessionId(answer.session_id)
    } catch (e) {
      createdPc?.close()
      toast.error(e instanceof Error ? e.message : 'Failed to connect')
    } finally {
      setIsConnecting(false)
    }
  }, [offerMutateAsync, clientIceServerUrl])

  useEffect(() => {
    if (autoConnectAttemptedRef.current) return
    const params = new URLSearchParams(window.location.search)
    if (params.get('autoconnect') !== '1') return
    if (
      launchConfig.enabled &&
      collector.extraBody.knowledgeBaseId !== launchConfig.knowledgeBaseId
    ) {
      return
    }
    autoConnectAttemptedRef.current = true
    void connect()
  }, [collector.extraBody.knowledgeBaseId, connect, launchConfig])

  const disconnect = useCallback(() => {
    if (disconnectTimeoutRef.current) {
      clearTimeout(disconnectTimeoutRef.current)
      disconnectTimeoutRef.current = null
    }
    if (pcRef.current) {
      pcRef.current.close()
      pcRef.current = null
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null
    }
    setSessionId(null)
    setStatusMessage(null)
    setIsMediaConnected(false)
  }, [])

  useEffect(() => {
    if (sessionId === null) return
    window.addEventListener('beforeunload', disconnect)
    return () => window.removeEventListener('beforeunload', disconnect)
  }, [sessionId, disconnect])

  // ── Chat (text-generation) with server-side sentence splitting ─
  const ttsUrl = ttsService
    ? `http://localhost:${ttsService.port}/v1`
    : undefined

  const lipsyncExtraBody = sessionId
    ? {
        lipsync: {
          sessionId,
          voice: tts.values.voice,
          speed: String(tts.values.speed),
          ttsUrl,
        },
      }
    : {}

  const chat = useTextGenChat({
    textGenValues: textGen.values,
    requestParams: textGen.requestParams,
    extraBody: { ...collector.extraBody, ...lipsyncExtraBody },
  })

  const isSpeaking = chat.status === 'streaming' && !!sessionId

  const autoVoice = useAutoVoiceTurn({
    initialEnabled: launchConfig.automaticVoice,
    sessionId,
    sttScript,
    available: !!sttOnline && isMediaConnected,
    wakeWordReady,
    chatStatus: chat.status,
    videoRef,
    sendText: chat.handleSendText,
    setInput: chat.setInput,
    stopGeneration: chat.handleStop,
  })

  const handleStop = () => {
    void autoVoice.cancel()
    void chat.handleStop()
    if (!sessionId) return
    void fetch('/api/lipsync/v1/lipsync/stop', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ chat_type: 'stop', session_id: sessionId }),
    })
      .then(async (response) => {
        const result = await response.json()
        if (!response.ok || result.status !== 'success') {
          throw new Error(result.status || 'Lipsync stop request failed')
        }
      })
      .catch((error) => {
        toast.error(
          error instanceof Error
            ? error.message
            : 'Could not stop avatar audio',
        )
      })
  }

  const handleReset = () => {
    handleStop()
    chat.handleReset()
  }

  return (
    <div className="space-y-5">
      <collector.Provider>
        {featureProviders.map(({ serviceId, Provider }) => (
          <Provider
            key={serviceId}
            onTranscription={chat.setInput}
            sampleId={sample.id}
          />
        ))}
      </collector.Provider>

      <FeatureContexts exports={collector.exports}>
        <div className="grid grid-cols-1 gap-5 landscape:lg:grid-cols-[1fr_minmax(0,400px)]">
          <AvatarStream
            videoRef={videoRef}
            isConnected={sessionId !== null}
            isConnecting={isConnecting}
            isEstablishing={!isMediaConnected}
            statusMessage={statusMessage}
            isSpeaking={isSpeaking}
            onConnect={connect}
            onDisconnect={() => {
              handleStop()
              disconnect()
            }}
          />
          <SampleParamsSlot
            groups={[textGen.group, tts.group, ...collector.groups]}
          />
          <AutoVoicePanel
            auto={autoVoice}
            wakeWordPhrases={collector.exports.wakeWordPhrases}
            canWake={
              !!sessionId && !!sttOnline && isMediaConnected &&
              !['submitted', 'streaming'].includes(chat.status)
            }
            manual={collector.exports.voiceInput ?? null}
            onStop={handleStop}
          >
            <ChatPanel
              messages={chat.messages}
              status={chat.status}
              input={chat.input}
              onInputChange={chat.setInput}
              onSend={chat.handleSend}
              onStop={handleStop}
              onReset={handleReset}
              isConnected={sessionId !== null}
              interactionLocked={autoVoice.busy}
              sttOnline={sttOnline}
              toolbarEnd={
                <OpenccMenu
                  enabled={openccEnabled}
                  target={openccTarget}
                  onEnabledChange={setOpenccEnabled}
                  onTargetChange={setOpenccTarget}
                  busy={
                    autoVoice.busy ||
                    ['submitted', 'streaming'].includes(chat.status)
                  }
                />
              }
              isVlm={isMultimodal}
              imagePreviews={chat.imagePreviews}
              onImageSelect={chat.handleImageSelect}
              onImageRemove={chat.handleRemoveImage}
            />
          </AutoVoicePanel>
        </div>
      </FeatureContexts>
    </div>
  )
}
