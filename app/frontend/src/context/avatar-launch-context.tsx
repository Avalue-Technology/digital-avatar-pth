// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

'use client'

import { createContext, useContext, type ReactNode } from 'react'

export interface AvatarLaunchConfig {
  enabled: boolean
  scenario: 'hospital' | 'train-station' | null
  systemPrompt: string
  knowledgeBaseId: number | null
  knowledgeBaseName: string | null
  automaticVoice: boolean
  openccMode: 'off' | 'zh-TW' | 'zh-CN'
}

export const DISABLED_AVATAR_LAUNCH_CONFIG: AvatarLaunchConfig = {
  enabled: false,
  scenario: null,
  systemPrompt: '',
  knowledgeBaseId: null,
  knowledgeBaseName: null,
  automaticVoice: false,
  openccMode: 'off',
}

const AvatarLaunchContext = createContext<AvatarLaunchConfig>(
  DISABLED_AVATAR_LAUNCH_CONFIG,
)

export function AvatarLaunchProvider({
  value,
  children,
}: {
  value: AvatarLaunchConfig
  children: ReactNode
}) {
  return (
    <AvatarLaunchContext.Provider value={value}>
      {children}
    </AvatarLaunchContext.Provider>
  )
}

export function useAvatarLaunchConfig(): AvatarLaunchConfig {
  return useContext(AvatarLaunchContext)
}
