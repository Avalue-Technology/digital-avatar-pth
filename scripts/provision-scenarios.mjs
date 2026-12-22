#!/usr/bin/env node
import { createHash } from 'node:crypto'
import { readFile, readdir, rename, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../', import.meta.url))
const definitions = JSON.parse(await readFile(path.join(root, 'scenarios.json'), 'utf8'))
const localStudio = 'http://127.0.0.1:8080'

async function api(url, body, timeout = 120_000) {
  const data = body instanceof FormData ? { method: 'POST', body } : body === undefined ? {} : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }
  const response = await fetch(url, { ...data, redirect: 'error', signal: AbortSignal.timeout(timeout) })
  if (!response.ok) throw new Error(`${new URL(url).pathname}: HTTP ${response.status} ${(await response.text()).slice(0, 400)}`)
  return response
}

const json = async (...args) => (await api(...args)).json()
const basename = (source) => String(source ?? '').split(/[\\/]/).at(-1)
const localWorker = (row) => `http://127.0.0.1:${row.port}/v1`
const findUnique = (rows, key, value) => {
  const matches = rows.filter((row) => row[key] === value)
  if (matches.length > 1) throw new Error(`Multiple entries match ${value}`)
  return matches[0]
}

async function importKnowledgeBase(vectors, documents, name) {
  let kb = findUnique(await json(`${vectors}/kb`), 'name', name)
  if (!kb) kb = await json(`${vectors}/kb`, { name })
  if (!Number.isInteger(kb.id) || kb.id <= 0) throw new Error(`Invalid KB ID for ${name}`)

  const base = `${vectors}/kb/${kb.id}`
  const files = await json(`${base}/files`)
  const unexpected = files.filter((row) => !documents.has(row.name))
  if (unexpected.length) throw new Error(`${name} contains uploaded files outside the scenario bundle`)
  const indexed = await json(`${base}/chunks`)
  const existingSources = new Set(indexed.chunks.map((chunk) => basename(chunk.metadata?.source)))
  if ([...existingSources].some((source) => !documents.has(source))) {
    throw new Error(`${name} contains indexed sources outside the scenario bundle`)
  }
  if (files.length === documents.size && existingSources.size === documents.size) {
    console.log(`Using existing complete KB: ${name} (${kb.id})`)
    return kb.id
  }

  for (const [filename, contents] of documents) {
    const form = new FormData()
    form.set('file', new Blob([contents], { type: 'text/plain; charset=utf-8' }), filename)
    await json(`${base}/files`, form)
    const result = await json(`${base}/files/embed`, {
      filename, splitter_name: 'RecursiveCharacter', chunk_size: 800, chunk_overlap: 80,
    })
    if (!result.success) throw new Error(`Embedding failed for ${name}/${filename}`)
  }
  const index = await json(`${base}/chunks`)
  const actual = new Set(index.chunks.map((chunk) => basename(chunk.metadata?.source)))
  if (actual.size !== documents.size || [...documents.keys()].some((document) => !actual.has(document))) {
    throw new Error(`Incomplete vector index for ${name}`)
  }
  return kb.id
}

async function createSkin(lipsync, definition, contents) {
  const list = () => json(`${lipsync}/avatar`)
  const existing = findUnique((await list()).items, 'skin_name', definition.skin_name)
  if (existing) return existing.skin_id
  const form = new FormData()
  form.set('video', new Blob([contents], { type: 'video/mp4' }), definition.video)
  form.set('skin_name', definition.skin_name)
  const result = await json(`${lipsync}/avatar`, form)
  if (!/^[a-f0-9]{8}$/.test(result.taskId)) throw new Error('Invalid avatar task ID')
  const expires = Date.now() + 15 * 60_000
  while (Date.now() < expires) {
    const task = await json(`${lipsync}/tasks/${result.taskId}`, undefined, 30_000)
    if (task?.status === 'error') throw new Error(`Skin generation failed: ${task.detail}`)
    if (task?.status === 'finished') {
      const completed = findUnique((await list()).items, 'skin_name', definition.skin_name)
      if (!completed || completed.skin_id !== task.avatar_id) throw new Error('Skin metadata could not be verified')
      return completed.skin_id
    }
    await delay(2000)
  }
  throw new Error(`Avatar task ${result.taskId} is still running. Check Lipsync and rerun when it finishes.`)
}

async function main() {
  const [videosPath = path.join(root, 'avatar-assets'), ...extra] = process.argv.slice(2)
  if (extra.length) throw new Error('Usage: node scripts/provision-scenarios.mjs [/path/to/avatar-videos]')
  const items = []
  for (const [key, value] of Object.entries(definitions.scenarios)) {
    const contents = await readFile(path.join(videosPath, value.video))
    const sha = createHash('sha256').update(contents).digest('hex')
    if (sha !== value.video_sha256) throw new Error(`Incorrect video checksum: ${value.video}`)
    const data = path.join(root, 'scenarios', key)
    const prompt = path.join(data, value.prompt)
    await readFile(prompt)
    const folder = path.join(data, 'KB_split')
    const files = (await readdir(folder)).filter((name) => name.endsWith('.txt')).sort()
    if (files.length !== value.kb_document_count) throw new Error(`Wrong document count for ${key}`)
    const documents = new Map()
    for (const filename of files) documents.set(filename, await readFile(path.join(folder, filename)))
    items.push({ key, value, contents, prompt, documents })
  }

  const serviceRows = await json(`${localStudio}/api/services`, undefined, 5000)
  const workers = {}
  for (const [type, config] of Object.entries(definitions.model_defaults)) {
    const worker = findUnique(serviceRows, 'type', type)
    if (!worker || worker.status !== 'active' || worker.isHealthy !== true ||
        !Number.isInteger(worker.port) || worker.port < 1 || worker.port > 65535) {
      throw new Error(`${type} is not healthy. Start the online bootstrap first.`)
    }
    if (worker.models?.default?.name !== config.name ||
        worker.models.default.device?.toUpperCase() !== config.device.toUpperCase()) {
      throw new Error(`${type} is using settings different from the deployment preset`)
    }
    workers[type] = localWorker(worker)
  }

  const vectors = workers.vectordb
  const lipsync = workers.lipsync
  const modelName = (type) => {
    const { name, backend } = definitions.model_defaults[type]
    return `${backend}:${name}`
  }
  await json(`${vectors}/configure`, {
    embedding_url: workers.embeddings, embedding_model: modelName('embeddings'),
    reranker_url: workers.rerank, reranker_model: modelName('rerank'),
  })

  for (const [voice, lang_code, input] of [
    ['af_heart', 'a', 'Welcome. How can I help you?'],
    ['zf_xiaoxiao', 'z', '您好，欢迎光临。'],
  ]) {
    const audio = await api(`${workers['text-to-speech']}/audio/speech`, {
      input, voice, lang_code, stream: false, response_format: 'wav',
    })
    if ((await audio.arrayBuffer()).byteLength <= 44) throw new Error(`Could not prewarm the ${voice} voice`)
  }

  const settings = {}
  for (const { key, value, contents, documents } of items) {
    console.log(`Provisioning ${key}`)
    const kb_id = await importKnowledgeBase(vectors, documents, value.kb_name)
    const skin_id = await createSkin(lipsync, value, contents)
    if (!/^wav2lip_avatar_[A-Za-z0-9_]+_256$/.test(skin_id)) throw new Error(`Unexpected skin ID: ${skin_id}`)
    settings[key] = { kb_id, skin_id }
    console.log(`Ready: KB ${kb_id}, skin ${skin_id}`)
  }
  const state = path.join(root, 'local-scenarios.json')
  const temp = state + `.${process.pid}.tmp`
  await writeFile(temp, JSON.stringify(settings, null, 2) + '\n', { flag: 'wx' })
  await rename(temp, state)
  console.log('All scenarios are ready. Stop the bootstrap before launching a scenario.')
}

await main().catch((error) => {
  console.error(error instanceof Error ? error.message : error)
  process.exitCode = 1
})
