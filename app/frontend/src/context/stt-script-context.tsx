'use client'

import { createContext, useContext, useState, type ReactNode } from 'react'

export type SttScript = 'original' | 'zh-TW' | 'zh-CN'
export type OpenccMode = 'off' | 'zh-TW' | 'zh-CN'

interface OpenccSettings {
  enabled: boolean
  target: 'zh-TW' | 'zh-CN'
  setEnabled: (enabled: boolean) => void
  setTarget: (target: 'zh-TW' | 'zh-CN') => void
}

// Outside Digital Avatar the default preserves the original STT behavior.
const SttScriptContext = createContext<OpenccSettings>({
  enabled: false,
  target: 'zh-TW',
  setEnabled: () => {},
  setTarget: () => {},
})

export function SttScriptProvider({
  children,
  initialMode = 'off',
}: {
  children: ReactNode
  initialMode?: OpenccMode
}) {
  const [enabled, setEnabled] = useState(initialMode !== 'off')
  const [target, setTarget] = useState<'zh-TW' | 'zh-CN'>(
    initialMode === 'zh-CN' ? 'zh-CN' : 'zh-TW',
  )
  return (
    <SttScriptContext.Provider
      value={{ enabled, target, setEnabled, setTarget }}
    >
      {children}
    </SttScriptContext.Provider>
  )
}

export const useOpenccSettings = () => useContext(SttScriptContext)
export function useSttScript(): SttScript {
  const { enabled, target } = useOpenccSettings()
  return enabled ? target : 'original'
}
