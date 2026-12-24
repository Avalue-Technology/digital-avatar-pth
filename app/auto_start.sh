#!/bin/bash
# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0
# Exhibition startup v3: paired core services, then lipsync and wake word in sequence.
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
NODE_PATH="$SCRIPT_DIR/thirdparty/node/bin"
FRONTEND_DIR="$SCRIPT_DIR/frontend"
if [ ! -d "$NODE_PATH" ] || [ ! -d "$FRONTEND_DIR" ]; then
    echo "Error: bundled Node.js or frontend is missing. Run setup.sh first." >&2
    exit 1
fi
export PATH="$NODE_PATH:$PATH"
XPU_SMI_BIN_DIR="$SCRIPT_DIR/thirdparty/xpu-smi-1.3.6/usr/bin"
if [ -x "$XPU_SMI_BIN_DIR/xpu-smi" ]; then
    export PATH="$XPU_SMI_BIN_DIR:$PATH"
    printf 'XPU-SMI 1.3.6: %s/xpu-smi\n' "$XPU_SMI_BIN_DIR"
elif [ -f "$SCRIPT_DIR/../scripts/install-xpu-smi.sh" ]; then
    echo "Error: XPU-SMI 1.3.6 is missing. Run bash scripts/install-xpu-smi.sh from the repository root." >&2
    exit 1
fi
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
    echo "Error: node and npm must be available. Run setup.sh first." >&2
    exit 1
fi
export DEMO_STUDIO_ROOT="$SCRIPT_DIR"

usage() {
    cat <<'USAGE'
Usage:
  bash auto_start.sh
  bash auto_start.sh --scenario hospital|train-station|hotel \
    --system-prompt-file /absolute/path/prompt.txt --kb-id POSITIVE_INTEGER \
    [--kb-name "Expected knowledge base name"] \
    [--automatic-voice true|false] [--opencc off|zh-TW|zh-CN]

The --automatic-voice and --opencc options may also be used without a scenario.

No arguments opens and connects Digital Avatar without preloading a prompt or KB.
When any scenario option is used, --scenario, --system-prompt-file and --kb-id
must all be supplied. --kb-name is an optional safety check.
USAGE
}

unset DEMO_AVATAR_SCENARIO DEMO_AVATAR_SYSTEM_PROMPT_FILE \
    DEMO_AVATAR_KB_ID DEMO_AVATAR_KB_NAME \
    DEMO_AVATAR_AUTOMATIC_VOICE DEMO_AVATAR_OPENCC_MODE
SCENARIO=""
SYSTEM_PROMPT_FILE=""
KB_ID=""
KB_NAME=""
AUTOMATIC_VOICE="false"
OPENCC_MODE="off"
while [ "$#" -gt 0 ]; do
    case "$1" in
        --scenario)
            [ "$#" -ge 2 ] || { echo "Error: --scenario requires a value." >&2; usage >&2; exit 1; }
            SCENARIO="$2"
            shift 2
            ;;
        --system-prompt-file)
            [ "$#" -ge 2 ] || { echo "Error: --system-prompt-file requires a path." >&2; usage >&2; exit 1; }
            SYSTEM_PROMPT_FILE="$2"
            shift 2
            ;;
        --kb-id)
            [ "$#" -ge 2 ] || { echo "Error: --kb-id requires a value." >&2; usage >&2; exit 1; }
            KB_ID="$2"
            shift 2
            ;;
        --kb-name)
            [ "$#" -ge 2 ] || { echo "Error: --kb-name requires a value." >&2; usage >&2; exit 1; }
            KB_NAME="$2"
            shift 2
            ;;
        --automatic-voice)
            [ "$#" -ge 2 ] || { echo "Error: --automatic-voice requires true or false." >&2; usage >&2; exit 1; }
            AUTOMATIC_VOICE="$2"
            shift 2
            ;;
        --opencc)
            [ "$#" -ge 2 ] || { echo "Error: --opencc requires off, zh-TW or zh-CN." >&2; usage >&2; exit 1; }
            OPENCC_MODE="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Error: unknown argument: $1" >&2
            usage >&2
            exit 1
            ;;
    esac
done

if [ -n "$SCENARIO$SYSTEM_PROMPT_FILE$KB_ID$KB_NAME" ]; then
    if [ -z "$SCENARIO" ] || [ -z "$SYSTEM_PROMPT_FILE" ] || [ -z "$KB_ID" ]; then
        echo "Error: --scenario, --system-prompt-file and --kb-id must be used together." >&2
        usage >&2
        exit 1
    fi
    case "$SCENARIO" in
        hospital|train-station|hotel) ;;
        *)
            echo "Error: --scenario must be hospital, train-station or hotel." >&2
            exit 1
            ;;
    esac
    case "$KB_ID" in
        ''|*[!0-9]*)
            echo "Error: --kb-id must be a positive integer." >&2
            exit 1
            ;;
    esac
    if [ "$KB_ID" -le 0 ]; then
        echo "Error: --kb-id must be a positive integer." >&2
        exit 1
    fi
    if [ ! -f "$SYSTEM_PROMPT_FILE" ] || [ ! -r "$SYSTEM_PROMPT_FILE" ]; then
        echo "Error: system prompt file is missing or unreadable: $SYSTEM_PROMPT_FILE" >&2
        exit 1
    fi
    PROMPT_BYTES="$(wc -c < "$SYSTEM_PROMPT_FILE")"
    if [ "$PROMPT_BYTES" -le 0 ] || [ "$PROMPT_BYTES" -gt 65536 ]; then
        echo "Error: system prompt file must contain 1 to 65536 bytes." >&2
        exit 1
    fi
    SYSTEM_PROMPT_FILE="$(readlink -f -- "$SYSTEM_PROMPT_FILE")"
    export DEMO_AVATAR_SCENARIO="$SCENARIO"
    export DEMO_AVATAR_SYSTEM_PROMPT_FILE="$SYSTEM_PROMPT_FILE"
    export DEMO_AVATAR_KB_ID="$KB_ID"
    export DEMO_AVATAR_KB_NAME="$KB_NAME"
    echo "Digital Avatar scenario: $DEMO_AVATAR_SCENARIO"
    echo "System prompt file: $DEMO_AVATAR_SYSTEM_PROMPT_FILE ($PROMPT_BYTES bytes)"
    echo "Knowledge base ID: $DEMO_AVATAR_KB_ID"
    if [ -n "$DEMO_AVATAR_KB_NAME" ]; then
        echo "Expected knowledge base name: $DEMO_AVATAR_KB_NAME"
    fi
else
    echo "Digital Avatar scenario preset: none"
fi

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

# Select the default avatar before the browser connects. The four scenario
# launchers already set DEMO_STT_LANGUAGE to zh or en. Automatic language
# detection intentionally uses the original Chinese avatar as its safe default.
export DEMO_AVATAR_ZH_ID="${DEMO_AVATAR_ZH_ID:-wav2lip_avatar_sample_256}"
export DEMO_AVATAR_EN_ID="${DEMO_AVATAR_EN_ID:-wav2lip_avatar_2abd6627_256}"
case "$DEMO_STT_LANGUAGE" in
    en) DEMO_AVATAR_ID="$DEMO_AVATAR_EN_ID" ;;
    zh|auto) DEMO_AVATAR_ID="$DEMO_AVATAR_ZH_ID" ;;
esac
export DEMO_AVATAR_ID
echo "Default Avatar ID: $DEMO_AVATAR_ID"

case "$AUTOMATIC_VOICE" in
    true|false) ;;
    *)
        echo "Error: --automatic-voice must be true or false." >&2
        exit 1
        ;;
esac
case "$OPENCC_MODE" in
    off|zh-TW|zh-CN) ;;
    *)
        echo "Error: --opencc must be off, zh-TW or zh-CN." >&2
        exit 1
        ;;
esac
if [ "$OPENCC_MODE" != "off" ] && [ "$DEMO_STT_LANGUAGE" != "zh" ]; then
    echo "Error: --opencc $OPENCC_MODE requires DEMO_STT_LANGUAGE=zh." >&2
    exit 1
fi
export DEMO_AVATAR_AUTOMATIC_VOICE="$AUTOMATIC_VOICE"
export DEMO_AVATAR_OPENCC_MODE="$OPENCC_MODE"
echo "Automatic Voice Mode: $DEMO_AVATAR_AUTOMATIC_VOICE"
echo "OpenCC mode: $DEMO_AVATAR_OPENCC_MODE"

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

# Local exhibition convenience: after all required services are healthy, open
# the Digital Avatar demo in the current desktop session and connect once.
# Either behavior can be disabled for a single launch with a false value.
export DEMO_AUTO_OPEN_BROWSER="${DEMO_AUTO_OPEN_BROWSER:-true}"
export DEMO_AVATAR_AUTO_CONNECT="${DEMO_AVATAR_AUTO_CONNECT:-true}"
for variable in DEMO_AUTO_OPEN_BROWSER DEMO_AVATAR_AUTO_CONNECT; do
    value="${!variable}"
    case "$value" in
        true|false) ;;
        *)
            echo "Error: $variable must be true or false." >&2
            exit 1
            ;;
    esac
done
echo "Open Digital Avatar after startup: $DEMO_AUTO_OPEN_BROWSER"
echo "Connect Digital Avatar automatically: $DEMO_AVATAR_AUTO_CONNECT"

if [ "$DEMO_AUTO_OPEN_BROWSER" = true ]; then
    DEMO_CHROME_BIN="$(command -v google-chrome || command -v google-chrome-stable || true)"
    export DEMO_CHROME_BIN
fi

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
  ['wake-word-detection'],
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
  let response;
  try {
    response = await fetch(url, {
      ...options, redirect: 'error',
      signal: AbortSignal.any([
        controller.signal, AbortSignal.timeout(Math.max(1, Math.ceil(timeoutMs))),
      ]),
    });
  } catch (error) {
    const cause = error?.cause;
    const detail = [cause?.code, cause?.message ?? error?.message]
      .filter(Boolean).join(' / ');
    throw new Error('Fetch failed for ' + url + (detail ? ': ' + detail : ''), { cause: error });
  }
  const body = await response.text();
  if (!response.ok) {
    const error = new Error('HTTP ' + response.status + ' from ' + url + ': ' + body.slice(0, 500));
    error.httpStatus = response.status;
    throw error;
  }
  try {
    return JSON.parse(body);
  } catch (error) {
    throw new Error('Invalid JSON from ' + url + ': ' + error.message, { cause: error });
  }
}
function retryableRequestError(error) {
  return !Number.isInteger(error?.httpStatus) || error.httpStatus >= 500;
}
async function requestWithRetry(url, options = {}, timeoutMs = 10000, attempts = 5,
    intervalMs = 1000) {
  let lastError;
  let completedAttempts = 0;
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    completedAttempts = attempt;
    try {
      return await request(url, options, timeoutMs);
    } catch (error) {
      assertRunning();
      lastError = error;
      if (!retryableRequestError(error) || attempt === attempts) break;
      await pause(intervalMs);
    }
  }
  throw new Error('Request failed after ' + completedAttempts + ' attempt(s): ' + lastError.message,
    { cause: lastError });
}
async function readServices(url, timeoutMs) {
  const services = await request(url + '/api/services', {}, timeoutMs);
  if (!Array.isArray(services)) throw new Error('/api/services did not return an array.');
  lastServices = services;
  return services;
}
async function validateAvatarLaunchPreset(services) {
  const scenario = process.env.DEMO_AVATAR_SCENARIO;
  if (!scenario) return;
  const kbId = Number(process.env.DEMO_AVATAR_KB_ID);
  const expectedName = process.env.DEMO_AVATAR_KB_NAME ?? '';
  const service = findService(services, 'vectordb');
  const base = 'http://localhost:' + service.port + '/v1';
  const knowledgeBases = await requestWithRetry(base + '/kb');
  if (!Array.isArray(knowledgeBases)) throw new Error('VectorDB /kb did not return an array.');
  const selected = knowledgeBases.find((kb) => kb.id === kbId);
  if (!selected) throw new Error('Knowledge base ID ' + kbId + ' does not exist.');
  if (expectedName && selected.name !== expectedName) {
    throw new Error('Knowledge base ID ' + kbId + ' is named "' + selected.name +
      '", not expected "' + expectedName + '".');
  }
  const files = await requestWithRetry(base + '/kb/' + kbId + '/files');
  if (!Array.isArray(files) || files.length <= 0) {
    throw new Error('Knowledge base ID ' + kbId + ' has no uploaded source files.');
  }
  console.log('Avatar preset ready: scenario=' + scenario + ', KB=' + selected.name +
    ' (ID ' + kbId + '), source files=' + files.length +
    '. Indexed chunks will be verified after the UI configures the RAG engine.');
}
async function verifyOpenCCIfRequired(services, pollInterval) {
  const mode = process.env.DEMO_AVATAR_OPENCC_MODE ?? 'off';
  if (mode === 'off') {
    console.log('OpenCC readiness check skipped: mode is off.');
    return;
  }
  const sttService = findService(services, 'speech-to-text');
  const endpoint = 'http://127.0.0.1:' + sttService.port + '/v1/opencc';
  const timeout = seconds('OPENCC_READY_TIMEOUT', 60);
  const deadline = Date.now() + timeout;
  let lastError = new Error('OpenCC did not report ready=true.');
  while (Date.now() < deadline) {
    assertRunning();
    try {
      const opencc = await request(endpoint, {}, Math.min(10000, deadline - Date.now()));
      if (opencc.ready === true && Array.isArray(opencc.modes) && opencc.modes.includes(mode)) {
        console.log('OpenCC ready: requested mode ' + mode + '.');
        return;
      }
      lastError = new Error('OpenCC response does not include ready mode ' + mode + '.');
    } catch (error) {
      assertRunning();
      lastError = error;
    }
    await pause(Math.min(pollInterval, Math.max(1, deadline - Date.now())));
  }
  throw new Error('OpenCC endpoint was not ready after ' + timeout / 1000 +
    's: ' + lastError.message, { cause: lastError });
}
async function selectDefaultAvatar(services) {
  const avatarId = process.env.DEMO_AVATAR_ID;
  if (!avatarId) throw new Error('DEMO_AVATAR_ID is empty.');
  const lipsyncService = findService(services, 'lipsync');
  const base = 'http://127.0.0.1:' + lipsyncService.port + '/v1/avatar';
  const current = await requestWithRetry(base);
  if (!Array.isArray(current.items)) {
    throw new Error('Lipsync /v1/avatar did not return an items array.');
  }
  const available = current.items.some((item) => item?.skin_id === avatarId);
  if (!available) {
    const ids = current.items.map((item) => item?.skin_id).filter(Boolean);
    throw new Error('Requested Avatar ID does not exist: ' + avatarId +
      '. Available: ' + (ids.join(', ') || '(none)'));
  }
  if (current.default_skin !== avatarId) {
    await requestWithRetry(base + '/default', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ avatarId }),
    }, 60000);
  }
  const verified = await requestWithRetry(base);
  if (verified.default_skin !== avatarId) {
    throw new Error('Avatar selection was not retained; expected ' + avatarId +
      ', received ' + String(verified.default_skin));
  }
  console.log('Default Avatar ready: ' + avatarId +
    ' (STT language=' + process.env.DEMO_STT_LANGUAGE + ').');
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
// eight services during this launch. The original deployment.json is unchanged.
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
  const qwen = 'OpenVINO/Qwen3.5-4B-int4-ov';
  if (config.services['text-generation']?.models?.default?.name === qwen &&
      fs.existsSync(path.join(root, '..', 'scripts', 'install-qwen35-model.sh'))) {
    const modelPath = path.join(root, 'models', 'multiserve', 'text-generation', 'OV', 'text_generation', qwen);
    const required = ['.qwen35-verified', 'graph.pbtxt', 'openvino_language_model.xml', 'openvino_language_model.bin'];
    if (required.some((name) => !fs.existsSync(path.join(modelPath, name)))) {
      throw new Error('The verified Qwen3.5 model is missing. Run bash scripts/install-qwen35-model.sh from the repository root.');
    }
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
function openLocalBrowser(targetUrl) {
  if (!process.env.DISPLAY && !process.env.WAYLAND_DISPLAY) {
    console.warn('No local graphical desktop was detected. Open manually: ' + targetUrl);
    return;
  }
  const chrome = process.env.DEMO_CHROME_BIN;
  if (!chrome) {
    console.warn('Google Chrome was not found. Open manually: ' + targetUrl);
    return;
  }
  const opener = spawn(chrome, [targetUrl], {
    env: process.env, stdio: 'ignore', detached: true,
  });
  opener.once('spawn', () => {
    console.log('Opening Google Chrome: ' + targetUrl);
  });
  opener.once('error', (error) => {
    console.error('Could not start Google Chrome: ' + error.message);
    console.error('Open manually: ' + targetUrl);
  });
  opener.once('exit', (code, signal) => {
    if (code === 0) return;
    console.error('Google Chrome exited with ' + (signal ?? 'code ' + code));
    console.error('Open manually: ' + targetUrl);
  });
  opener.unref();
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
    // Validate all eight records before starting any of them.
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

    services = await requestWithRetry(url + '/api/services').then((result) => {
      if (!Array.isArray(result)) throw new Error('/api/services did not return an array.');
      lastServices = result;
      return result;
    });
    const unavailable = order.filter((type) => !healthy(findService(services, type)));
    if (unavailable.length) throw new Error('Services became unavailable: ' + unavailable.join(', '));
    await selectDefaultAvatar(services);
    await verifyOpenCCIfRequired(services, pollInterval);
    await validateAvatarLaunchPreset(services);
    showSummary();
    console.log('\n展示已就緒 / Exhibition ready: all ' + order.length + ' AI services are active and healthy.');
    const autoConnect = process.env.DEMO_AVATAR_AUTO_CONNECT === 'true';
    const demoUrl = url + '/samples/digital-avatar/demo' +
      (autoConnect ? '?autoconnect=1' : '');
    if (process.env.DEMO_AUTO_OPEN_BROWSER === 'true') openLocalBrowser(demoUrl);
    else console.log('Open ' + demoUrl);
    console.log('Press Ctrl+C to stop Demo Studio and its hosted services.');
  } catch (error) {
    if (!stopping) {
      exitStatus = 1;
      console.error('\nStartup failed: ' + error.message);
      showSummary();
      if (!frontendExited) {
        console.error('Further service startup stopped. Frontend remains at ' + url + ' for diagnosis.');
        console.error('Press Ctrl+C to stop. After fixing the issue, restart auto_start.sh for the full sequence.');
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
