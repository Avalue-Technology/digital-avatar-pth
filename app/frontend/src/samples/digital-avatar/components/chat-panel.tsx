// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

'use client'

import { ImagePlus, Keyboard, MessageSquare, Mic, Sparkles } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import type {
  ChatMsg,
  ChatStatus,
} from '@/services/text-generation/components/chat-helpers'
import { VlmChatPanel } from '@/services/text-generation/components/vlm-chat-panel'

const messageFontSizes = {
  14: '[--avatar-message-size:14px]',
  15: '[--avatar-message-size:15px]',
  16: '[--avatar-message-size:16px]',
  17: '[--avatar-message-size:17px]',
  18: '[--avatar-message-size:18px]',
  19: '[--avatar-message-size:19px]',
  20: '[--avatar-message-size:20px]',
  21: '[--avatar-message-size:21px]',
} as const

type MessageFontSize = keyof typeof messageFontSizes

interface ChatPanelProps {
  messages: ChatMsg[]
  status: ChatStatus
  input: string
  onInputChange: (value: string) => void
  onSend: () => void
  onStop?: () => void
  onReset: () => void
  isConnected: boolean
  interactionLocked?: boolean
  sttOnline?: boolean
  toolbarEnd?: ReactNode
  isVlm?: boolean
  imagePreviews?: string[]
  onImageSelect?: (e: React.ChangeEvent<HTMLInputElement>) => void
  onImageRemove?: (index: number) => void
}

export function ChatPanel({
  messages,
  status,
  input,
  onInputChange,
  onSend,
  onStop,
  onReset,
  isConnected,
  interactionLocked,
  sttOnline,
  toolbarEnd,
  isVlm,
  imagePreviews,
  onImageSelect,
  onImageRemove,
}: ChatPanelProps) {
  const [fontSize, setFontSize] = useState<MessageFontSize>(19)

  return (
    <VlmChatPanel
      messages={messages}
      status={status}
      input={input}
      onInputChange={onInputChange}
      onSend={onSend}
      onStop={onStop}
      onReset={onReset}
      disabled={!isConnected || interactionLocked}
      sttOnline={sttOnline}
      toolbarEnd={
        <div className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-x-3 gap-y-1">
          <label className="flex items-center gap-1.5 text-xs whitespace-nowrap">
            Font size
            <select
              className="border-input bg-background h-7 rounded border px-1"
              value={fontSize}
              onChange={(event) => {
                const size = Number(event.target.value)
                if (Object.hasOwn(messageFontSizes, size)) {
                  setFontSize(size as MessageFontSize)
                }
              }}
            >
              {Object.keys(messageFontSizes).map((size) => (
                <option key={size} value={size}>{size} px</option>
              ))}
            </select>
          </label>
          {toolbarEnd}
        </div>
      }
      isVlm={isVlm}
      imagePreviews={imagePreviews}
      onImageSelect={onImageSelect}
      onImageRemove={onImageRemove}
      className="max-h-[600px]"
      messagesClassName={messageFontSizes[fontSize] + " [&_:is(.rounded-tr-sm,[data-testid=assistant-message])]:text-(length:--avatar-message-size)"}
      placeholder={
        !isConnected ? 'Connect to the avatar first…' : 'Type a message…'
      }
      emptyState={
        isConnected ? (
          <div className="flex h-full flex-col items-center justify-center px-4 text-center">
            <div className="bg-primary/10 mb-4 flex h-12 w-12 items-center justify-center rounded-xl">
              <Sparkles className="text-primary h-6 w-6" />
            </div>
            <p className="text-foreground mb-1 text-sm font-medium">
              Ready to chat
            </p>
            <p className="text-muted-foreground max-w-[240px] text-xs leading-relaxed">
              Type a message below. The avatar will speak the AI&apos;s response
              with real-time lip sync.
            </p>
            <div className="text-muted-foreground/60 mt-5 flex flex-wrap items-center justify-center gap-3 text-[11px]">
              <span className="flex items-center gap-1">
                <Keyboard className="h-3 w-3" /> Text input
              </span>
              {sttOnline && (
                <span className="flex items-center gap-1">
                  <Mic className="h-3 w-3" /> Voice input
                </span>
              )}
              {isVlm && (
                <span className="flex items-center gap-1">
                  <ImagePlus className="h-3 w-3" /> Image input
                </span>
              )}
            </div>
          </div>
        ) : (
          <div className="flex h-full flex-col items-center justify-center px-4 text-center">
            <div className="bg-muted/60 mb-4 flex h-12 w-12 items-center justify-center rounded-xl">
              <MessageSquare className="text-muted-foreground/40 h-6 w-6" />
            </div>
            <p className="text-muted-foreground max-w-[220px] text-sm leading-relaxed">
              Connect to the avatar stream to start chatting
            </p>
          </div>
        )
      }
    />
  )
}
