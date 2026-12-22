'use client'

import { useVoiceInput } from '@/context/voice-input-context'
import { Switch } from '@/components/ui/switch'

interface OpenccMenuProps {
  enabled: boolean
  target: 'zh-TW' | 'zh-CN'
  onEnabledChange: (enabled: boolean) => void
  onTargetChange: (target: 'zh-TW' | 'zh-CN') => void
  busy?: boolean
}

export function OpenccMenu({
  enabled,
  target,
  onEnabledChange,
  onTargetChange,
  busy,
}: OpenccMenuProps) {
  const voice = useVoiceInput()
  const locked = !!busy || !!voice?.isRecording || !!voice?.isPending

  return (
    <div
      className="ml-auto flex shrink-0 items-center gap-1 text-xs"
      role="group"
      aria-label="OpenCC speech recognition output"
      title="Convert recognized Chinese text before sending it to the language model."
    >
      <label htmlFor="avatar-opencc" className="flex items-center gap-2">
        <Switch
          id="avatar-opencc"
          checked={enabled}
          onCheckedChange={onEnabledChange}
          disabled={locked}
        />
        OpenCC
      </label>
      <select
        aria-label="OpenCC output script"
        value={target}
        disabled={!enabled || locked}
        onChange={(event) => {
          const value = event.target.value
          if (value === 'zh-TW' || value === 'zh-CN') onTargetChange(value)
        }}
        className="border-input bg-background h-7 rounded border px-1 disabled:opacity-50"
      >
        <option value="zh-TW">zh-TW</option>
        <option value="zh-CN">zh-CN</option>
      </select>
    </div>
  )
}
