// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

import fs from 'node:fs/promises'
import path from 'node:path'
import { NextResponse } from 'next/server'

export const dynamic = 'force-dynamic'

export async function GET() {
  const scenario = process.env.DEMO_AVATAR_SCENARIO?.trim()
  const promptFile = process.env.DEMO_AVATAR_SYSTEM_PROMPT_FILE?.trim()
  const rawKbId = process.env.DEMO_AVATAR_KB_ID?.trim()
  const knowledgeBaseName = process.env.DEMO_AVATAR_KB_NAME?.trim() || null
  const rawAutomaticVoice =
    process.env.DEMO_AVATAR_AUTOMATIC_VOICE?.trim().toLowerCase() || 'false'
  const openccMode = process.env.DEMO_AVATAR_OPENCC_MODE?.trim() || 'off'

  try {
    if (rawAutomaticVoice !== 'true' && rawAutomaticVoice !== 'false') {
      throw new Error('Automatic Voice Mode must be true or false.')
    }
    const automaticVoice = rawAutomaticVoice === 'true'
    if (
      openccMode !== 'off' &&
      openccMode !== 'zh-TW' &&
      openccMode !== 'zh-CN'
    ) {
      throw new Error('OpenCC mode must be off, zh-TW or zh-CN.')
    }
    const sttLanguage =
      process.env.DEMO_STT_LANGUAGE?.trim().toLowerCase() || 'zh'
    if (openccMode !== 'off' && sttLanguage !== 'zh') {
      throw new Error('OpenCC zh-TW/zh-CN requires STT language zh.')
    }

    const hasAnyRagSetting = Boolean(
      scenario || promptFile || rawKbId || knowledgeBaseName,
    )
    if (!hasAnyRagSetting) {
      return NextResponse.json(
        {
          enabled: false,
          scenario: null,
          systemPrompt: '',
          knowledgeBaseId: null,
          knowledgeBaseName: null,
          automaticVoice,
          openccMode,
        },
        { headers: { 'Cache-Control': 'no-store' } },
      )
    }

    if (
      scenario !== 'hospital' &&
      scenario !== 'train-station' &&
      scenario !== 'hotel'
    ) {
      throw new Error('Invalid Digital Avatar scenario.')
    }
    if (!promptFile || !path.isAbsolute(promptFile)) {
      throw new Error('System prompt file must be an absolute path.')
    }
    const knowledgeBaseId = Number(rawKbId)
    if (!Number.isInteger(knowledgeBaseId) || knowledgeBaseId <= 0) {
      throw new Error('Knowledge base ID must be a positive integer.')
    }
    const info = await fs.stat(promptFile)
    if (!info.isFile() || info.size <= 0 || info.size > 65536) {
      throw new Error('System prompt file must contain 1 to 65536 bytes.')
    }
    const systemPrompt = await fs.readFile(promptFile, 'utf8')
    if (!systemPrompt.trim() || systemPrompt.includes('\0')) {
      throw new Error('System prompt file is empty or is not plain text.')
    }
    return NextResponse.json(
      {
        enabled: true,
        scenario,
        systemPrompt,
        knowledgeBaseId,
        knowledgeBaseName,
        automaticVoice,
        openccMode,
      },
      { headers: { 'Cache-Control': 'no-store' } },
    )
  } catch (error) {
    return NextResponse.json(
      {
        error:
          error instanceof Error
            ? error.message
            : 'Unable to load Digital Avatar launch settings.',
      },
      { status: 500, headers: { 'Cache-Control': 'no-store' } },
    )
  }
}
