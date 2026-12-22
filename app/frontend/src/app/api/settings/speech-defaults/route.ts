// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

import { NextResponse } from 'next/server'

export const dynamic = 'force-dynamic'

const PRESETS = {
  zh: { ttsLanguage: 'Chinese', ttsVoice: 'zf_xiaoxiao' },
  en: { ttsLanguage: 'English (American)', ttsVoice: 'af_heart' },
  auto: { ttsLanguage: 'Chinese', ttsVoice: 'zf_xiaoxiao' },
} as const

export async function GET() {
  const configuredLanguage = process.env.DEMO_STT_LANGUAGE?.trim().toLowerCase()
  const sttLanguage =
    configuredLanguage === 'zh' ||
    configuredLanguage === 'en' ||
    configuredLanguage === 'auto'
      ? configuredLanguage
      : 'zh'
  const preset = PRESETS[sttLanguage]

  return NextResponse.json(
    {
      sttLanguage,
      ttsLanguage:
        process.env.DEMO_TTS_LANGUAGE?.trim() || preset.ttsLanguage,
      ttsVoice: process.env.DEMO_TTS_VOICE?.trim() || preset.ttsVoice,
    },
    { headers: { 'Cache-Control': 'no-store' } },
  )
}
