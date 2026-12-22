#!/bin/bash
# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0
# Exhibition startup v2: two services per batch, then lipsync on its own.
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
NODE_PATH="$SCRIPT_DIR/thirdparty/node/bin"
FRONTEND_DIR="$SCRIPT_DIR/frontend"
if [ ! -d "$NODE_PATH" ] || [ ! -d "$FRONTEND_DIR" ]; then
    echo "Error: bundled Node.js or frontend is missing. Run setup.sh first." >&2
    exit 1
fi
export PATH="$NODE_PATH:$PATH"
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
    echo "Error: node and npm must be available. Run setup.sh first." >&2
    exit 1
fi
export DEMO_STUDIO_ROOT="$SCRIPT_DIR"

# Default language used when an STT client requests automatic detection.
# Override per launch with DEMO_STT_LANGUAGE=zh, en, or auto.
export DEMO_STT_LANGUAGE="${DEMO_STT_LANGUAGE:-zh}"
case "$DEMO_STT_LANGUAGE" in
    zh|en|auto) ;;
    *)
        echo "Error: DEMO_STT_LANGUAGE must be zh, en, or auto." >&2
        exit 1
        ;;
esac
echo "Default STT language: $DEMO_STT_LANGUAGE"

# Keep the Digital Avatar TTS default aligned with the selected STT language.
# Automatic STT detection cannot predict the answer language in advance, so it
# intentionally keeps the Chinese exhibition voice.
case "$DEMO_STT_LANGUAGE" in
    en)
        DEFAULT_TTS_LANGUAGE="English (American)"
        DEFAULT_TTS_VOICE="af_heart"
        ;;
    zh|auto)
        DEFAULT_TTS_LANGUAGE="Chinese"
        DEFAULT_TTS_VOICE="zf_xiaoxiao"
        ;;
esac
export DEMO_TTS_LANGUAGE="$DEFAULT_TTS_LANGUAGE"
export DEMO_TTS_VOICE="$DEFAULT_TTS_VOICE"
echo "Default TTS language: $DEMO_TTS_LANGUAGE"
echo "Default TTS voice: $DEMO_TTS_VOICE"

cd "$FRONTEND_DIR"

# The bundled Node.js handles HTTP/JSON; curl, jq and Python are not required.
exec node --input-type=module <<'NODE'
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { setTimeout as delay } from 'node:timers/promises';

const batches = [
  ['text-generation', 'embeddings'],
  ['rerank', 'vectordb'],
  ['speech-to-text', 'text-to-speech'],
  ['lipsync'],
];
const order = batches.flat();
const root = process.env.DEMO_STUDIO_ROOT;
const frontendDir = process.cwd();
function seconds(name, fallback) {
  const value = Number(process.env[name] ?? fallback);
  if (!Number.isFinite(value) || value <= 0) throw new Error(name + ' must be positive seconds.');
  return value * 1000;
}
function frontendPort() {
  if (process.env.PORT) return process.env.PORT;
  const file = path.join(frontendDir, '.env');
  if (!fs.existsSync(file)) return '8080';
  const values = [...fs.readFileSync(file, 'utf8').matchAll(/^PORT\s*=\s*(.*)$/gm)];
  return values.at(-1)?.[1].trim().replace(/^['"]|['"]$/g, '') || '8080';
}

let temporaryConfigDir, frontend;
let frontendExited = false, stopping = false, exitStatus = 0;
let lastServices = [], lastApiError = '';
const controller = new AbortController();
function assertRunning() {
  if (stopping) throw new Error('Startup interrupted.');
  if (frontendExited) throw new Error('Frontend process exited.');
}
async function pause(ms) {
  assertRunning();
  try {
    await delay(ms, undefined, { signal: controller.signal });
  } catch (error) {
    assertRunning();
    throw error;
  }
  assertRunning();
}
async function request(url, options = {}, timeoutMs = 10000) {
  const response = await fetch(url, {
    ...options, redirect: 'error',
    signal: AbortSignal.any([
      controller.signal, AbortSignal.timeout(Math.max(1, Math.ceil(timeoutMs))),
    ]),
  });
  const body = await response.text();
  if (!response.ok) throw new Error('HTTP ' + response.status + ': ' + body.slice(0, 500));
  return JSON.parse(body);
}
async function readServices(url, timeoutMs) {
  const services = await request(url + '/api/services', {}, timeoutMs);
  if (!Array.isArray(services)) throw new Error('/api/services did not return an array.');
  lastServices = services;
  return services;
}
function findService(services, type) {
  const service = services.find((item) => item.type === type);
  if (!service || !Number.isInteger(service.id) || service.id <= 0) {
    throw new Error('Required service is missing or has an invalid ID: ' + type);
  }
  return service;
}
// Color health booleans only on an interactive terminal.
const useStatusColor = Boolean(process.stdout.isTTY &&
  process.env.TERM !== 'dumb' && process.env.NO_COLOR === undefined);
function healthLabel(value) {
  const label = String(value ?? 'unknown');
  if (!useStatusColor || typeof value !== 'boolean') return label;
  return '\x1b[' + (value ? '32' : '31') + 'm' + label + '\x1b[0m';
}

function healthy(service) {
  return service.status === 'active' && service.isHealthy === true;
}
function showSummary() {
  console.log('\nService status (last successful API response):');
  for (const type of order) {
    const service = lastServices.find((item) => item.type === type);
    console.log('  ' + type + ': ' + (service?.status ?? 'unknown') +
      ' / healthy=' + healthLabel(service?.isHealthy) +
      (service?.statusMessage ? ' / ' + service.statusMessage : ''));
  }
  if (lastApiError) console.error('Last API error: ' + lastApiError);
}

// Keep model/device/metadata presets, but suppress automatic startup for these
// seven services during this launch. The original deployment.json is unchanged.
function deploymentEnvironment() {
  const candidates = [
    ...(process.env.DEPLOYMENT_CONFIG_PATH ? [path.resolve(process.env.DEPLOYMENT_CONFIG_PATH)] : []),
    path.join(root, 'deployment.json'), path.join(frontendDir, 'deployment.json'),
  ];
  const file = candidates.find((candidate) => fs.existsSync(candidate));
  if (process.env.DEPLOYMENT_CONFIG_PATH && file !== candidates[0]) {
    throw new Error('DEPLOYMENT_CONFIG_PATH does not exist: ' + candidates[0]);
  }
  const config = file ? JSON.parse(fs.readFileSync(file, 'utf8')) : { services: {} };
  if (!config || typeof config !== 'object' || Array.isArray(config) ||
      !config.services || typeof config.services !== 'object' || Array.isArray(config.services)) {
    throw new Error('deployment.json must contain a services object.');
  }
  for (const type of order) {
    const preset = config.services[type];
    if (preset !== undefined && (!preset || typeof preset !== 'object' || Array.isArray(preset))) {
      throw new Error('Invalid deployment preset for ' + type);
    }
    config.services[type] = { ...preset, status: 'offline' };
  }
  temporaryConfigDir = fs.mkdtempSync(path.join(os.tmpdir(), 'demo-studio-start-'));
  const configPath = path.join(temporaryConfigDir, 'deployment.json');
  fs.writeFileSync(configPath, JSON.stringify(config, null, 2), { mode: 0o600 });
  console.log('Deployment presets: ' + (file ?? 'saved database configuration / built-in defaults'));
  return { ...process.env, DEPLOYMENT_CONFIG_PATH: configPath };
}
function stopFrontend(signal) {
  if (!frontend || frontendExited) return;
  try {
    // npm and the frontend share a separate process group. The frontend's
    // existing shutdown handler stops the AI workers it owns.
    if (process.platform === 'win32') frontend.kill(signal);
    else process.kill(-frontend.pid, signal);
  } catch (error) {
    if (error.code !== 'ESRCH') console.error('Could not signal frontend: ' + error.message);
  }
}
for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => {
    if (stopping) return;
    stopping = true;
    exitStatus = signal === 'SIGINT' ? 130 : 143;
    console.log('\nStopping Demo Studio and its hosted services...');
    controller.abort();
    stopFrontend(signal);
  });
}

try {
  const serviceTimeout = seconds('AI_SERVICE_TIMEOUT', 600);
  const frontendTimeout = seconds('FRONTEND_START_TIMEOUT', 240);
  const pollInterval = seconds('AI_POLL_INTERVAL', 2);
  const port = Number(frontendPort());
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Invalid frontend PORT.');
  const url = 'http://localhost:' + port;
  let occupied = false;
  try {
    await fetch(url, { signal: AbortSignal.timeout(1500), redirect: 'manual' });
    occupied = true;
  } catch { /* npm will also report port bind errors. */ }
  assertRunning();
  if (occupied) throw new Error('An HTTP server is already running at ' + url + '. Stop it first.');

  const env = deploymentEnvironment();
  // Inherited PORT wins over dotenv files; server and checks use the same port.
  env.PORT = String(port);
  console.log('Starting frontend at ' + url + ' ...');
  frontend = spawn('npm', ['run', 'start'], {
    cwd: frontendDir, env, stdio: 'inherit', detached: process.platform !== 'win32',
  });
  const closed = new Promise((resolve) => {
    frontend.once('error', (error) => {
      console.error('Cannot launch frontend: ' + error.message);
      frontendExited = true;
      controller.abort();
      resolve(1);
    });
    frontend.once('exit', (code) => {
      frontendExited = true;
      controller.abort();
      resolve(code ?? 1);
    });
  });

  try {
    console.log('Waiting for frontend API ...');
    let services;
    const frontendDeadline = Date.now() + frontendTimeout;
    while (Date.now() < frontendDeadline) {
      assertRunning();
      try {
        services = await readServices(url, Math.min(10000, frontendDeadline - Date.now()));
        lastApiError = '';
        break;
      } catch (error) {
        assertRunning();
        lastApiError = error.message;
      }
      await pause(Math.min(pollInterval, Math.max(1, frontendDeadline - Date.now())));
    }
    if (!services) throw new Error('Frontend API timed out after ' + frontendTimeout / 1000 + 's.');
    // Validate all seven records before starting any of them.
    order.forEach((type) => findService(services, type));

    for (const [index, batch] of batches.entries()) {
      assertRunning();
      services = await readServices(url);
      const earlier = batches.slice(0, index).flat();
      const unavailable = earlier.filter((type) => !healthy(findService(services, type)));
      if (unavailable.length) throw new Error('Services became unavailable: ' + unavailable.join(', '));
      console.log('\n[Batch ' + (index + 1) + '/' + batches.length + '] ' + batch.join(' + '));
      const deadline = Date.now() + serviceTimeout;
      // Dispatch both requests without awaiting the first response. Startup
      // work inside one worker must not delay sending its partner's request.
      const starts = await Promise.allSettled(batch.map(async (type) => {
        const service = findService(services, type);
        if (service.status === 'inactive' || service.status === 'error') {
          console.log('  Sending start request: ' + type);
          await request(url + '/api/services/' + service.id, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'start' }),
          }, Math.min(60000, serviceTimeout));
        }
      }));
      const startErrors = starts.flatMap((result, position) => result.status === 'rejected'
        ? [batch[position] + ': ' + result.reason.message] : []);
      if (startErrors.length) throw new Error('Batch start request failed: ' + startErrors.join('; '));

      let ready = false;
      const lastStates = new Map();
      while (Date.now() < deadline) {
        assertRunning();
        try {
          services = await readServices(url, Math.min(10000, deadline - Date.now()));
          lastApiError = '';
        } catch (error) {
          assertRunning();
          lastApiError = error.message;
          await pause(Math.min(pollInterval, Math.max(1, deadline - Date.now())));
          continue;
        }
        const currentBatch = batch.map((type) => findService(services, type));
        for (const current of currentBatch) {
          const state = current.status + ' / healthy=' + healthLabel(current.isHealthy);
          if (state !== lastStates.get(current.type)) {
            console.log('  ' + current.type + ': ' + state +
              (current.statusMessage ? ' / ' + current.statusMessage : ''));
            lastStates.set(current.type, state);
          }
        }
        const failures = currentBatch.filter((service) => service.status === 'error');
        if (failures.length) throw new Error(failures.map((service) => service.type + ' failed: ' +
          (service.statusMessage || 'Check frontend/worker logs above.')).join('; '));
        if (currentBatch.every(healthy)) { ready = true; break; }
        await pause(Math.min(pollInterval, Math.max(1, deadline - Date.now())));
      }
      if (!ready) {
        const pending = batch.filter((type) => !healthy(findService(lastServices, type)));
        throw new Error(pending.join(', ') + ' timed out after ' + serviceTimeout / 1000 + 's.');
      }
      console.log('  BATCH READY: ' + batch.join(' + '));
    }

    services = await readServices(url);
    const unavailable = order.filter((type) => !healthy(findService(services, type)));
    if (unavailable.length) throw new Error('Services became unavailable: ' + unavailable.join(', '));
    const sttService = findService(services, 'speech-to-text');
    const opencc = await request('http://localhost:' + sttService.port + '/v1/opencc');
    if (opencc.ready !== true) throw new Error('OpenCC is not initialized. Restart the updated STT worker.');
    console.log('OpenCC ready: zh-TW + zh-CN; default Disable (Whisper text bypass).');
    showSummary();
    console.log('\n展示已就緒 / Exhibition ready: all ' + order.length + ' AI services are active and healthy.');
    console.log('Open ' + url + ' — press Ctrl+C to stop.');
  } catch (error) {
    if (!stopping) {
      exitStatus = 1;
      console.error('\nStartup failed: ' + error.message);
      showSummary();
      if (!frontendExited) {
        console.error('Further service startup stopped. Frontend remains at ' + url + ' for diagnosis.');
        console.error('Press Ctrl+C to stop. After fixing the issue, restart start.sh for the full sequence.');
      }
    }
  }
  const frontendCode = await closed;
  if (!exitStatus) exitStatus = frontendCode;
} catch (error) {
  if (!stopping) {
    console.error('Startup failed: ' + error.message);
    exitStatus = 1;
  }
} finally {
  if (temporaryConfigDir) fs.rmSync(temporaryConfigDir, { recursive: true, force: true });
}
process.exitCode = exitStatus;
NODE
