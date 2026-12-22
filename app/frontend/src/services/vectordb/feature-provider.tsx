// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

'use client'

import { useEffect, useMemo, useRef } from 'react'
import { useAvatarLaunchConfig } from '@/context/avatar-launch-context'
import { useFeaturePublish } from '@/context/feature-collector'
import { KnowledgeBasePanel } from './components/knowledge-base-panel'
import { useConfigureEmbedding, useKnowledgeBases } from './hooks'
import { useRagParams } from './hooks/use-rag-params'

/**
 * Headless feature provider for the optional RAG integration (embeddings +
 * vectordb + rerank). Auto-registered into `featureProviderRegistry` by codegen
 * and keyed by `vectordb` (its owning folder); a host sample mounts it via
 * `useFeatureProviders` to surface the RAG + Rerank config groups (with the
 * KnowledgeBasePanel embedded) and contribute `knowledgeBaseId` to the chat
 * request body. See docs/OPTIONAL-SERVICES.md.
 */
export function RagFeatureProvider() {
  const launchConfig = useAvatarLaunchConfig()
  const launchSelectionAttemptedRef = useRef<number | null>(null)
  const rag = useRagParams()
  const {
    groups: ragGroups,
    vectordbOnline,
    embeddingsOnline,
    selectedKb,
    onSelectKb,
    embeddingPort,
    embeddingModelName,
    rerankPort,
    rerankModelName,
    extraBody,
  } = rag
  const { mutateAsync: configureEmbedding } = useConfigureEmbedding()
  const knowledgeBases = useKnowledgeBases(
    launchConfig.enabled && vectordbOnline,
  )

  useEffect(() => {
    const requestedId = launchConfig.knowledgeBaseId
    if (!launchConfig.enabled || requestedId == null) return
    if (launchSelectionAttemptedRef.current === requestedId) return
    if (!knowledgeBases.isSuccess) return
    if (!embeddingPort || !embeddingModelName) return
    const match = knowledgeBases.data.find((kb) => kb.id === requestedId)
    if (!match) {
      console.error(`Configured knowledge base ID ${requestedId} was not found.`)
      return
    }
    if (
      launchConfig.knowledgeBaseName &&
      match.name !== launchConfig.knowledgeBaseName
    ) {
      console.error(
        `Configured knowledge base ID ${requestedId} is named "${match.name}", ` +
          `not "${launchConfig.knowledgeBaseName}".`,
      )
      return
    }
    void configureEmbedding({
      embeddingUrl: `http://localhost:${embeddingPort}/v1`,
      embeddingModel: embeddingModelName,
      rerankerUrl: rerankPort
        ? `http://localhost:${rerankPort}/v1`
        : undefined,
      rerankerModel: rerankModelName,
    })
      .then(async () => {
        const response = await fetch(
          `/api/vectordb/v1/kb/${requestedId}/chunks`,
        )
        if (!response.ok) throw new Error(await response.text())
        const chunks = (await response.json()) as { total_chunks?: number }
        if (
          typeof chunks.total_chunks !== 'number' ||
          !Number.isInteger(chunks.total_chunks) ||
          chunks.total_chunks <= 0
        ) {
          throw new Error(
            `Configured knowledge base ID ${requestedId} has no indexed chunks.`,
          )
        }
        if (launchSelectionAttemptedRef.current === requestedId) return
        launchSelectionAttemptedRef.current = requestedId
        onSelectKb(match)
      })
      .catch((error) => {
        console.error('Could not prepare the configured knowledge base.', error)
      })
  }, [
    configureEmbedding,
    embeddingModelName,
    embeddingPort,
    knowledgeBases.data,
    knowledgeBases.isSuccess,
    launchConfig,
    onSelectKb,
    rerankModelName,
    rerankPort,
  ])

  // Embed the KnowledgeBasePanel as children of the vectordb group when both
  // embeddings and vectordb are online (mirrors the former use-rag-chat-setup).
  const groups = useMemo(
    () =>
      ragGroups.map((group) =>
        group.serviceId === 'vectordb' && vectordbOnline && embeddingsOnline
          ? {
              ...group,
              children: (
                <KnowledgeBasePanel
                  selectedKb={selectedKb}
                  onSelectKb={onSelectKb}
                  embeddingsOnline={embeddingsOnline}
                  embeddingPort={embeddingPort}
                  embeddingModelName={embeddingModelName}
                  rerankPort={rerankPort}
                  rerankModelName={rerankModelName}
                />
              ),
            }
          : group,
      ),
    [
      ragGroups,
      vectordbOnline,
      embeddingsOnline,
      selectedKb,
      onSelectKb,
      embeddingPort,
      embeddingModelName,
      rerankPort,
      rerankModelName,
    ],
  )

  useFeaturePublish('vectordb', { groups, extraBody })

  return null
}
