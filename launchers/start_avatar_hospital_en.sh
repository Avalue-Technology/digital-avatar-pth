#!/usr/bin/env bash
# Non-interactive launcher for Ubuntu desktop autostart.
set -Eeuo pipefail

APP="${AVATAR_APP:-$HOME/edge-developer-kit-reference-scripts-main/samples/ai/edge-ai-demo-studio}"
PROMPT_FILE="${AVATAR_PROMPT_FILE:-$HOME/Documents/mssh-hospital-en-v1/System_Prompt_en.txt}"
KB_ID="${AVATAR_KB_ID:-7}"
KB_NAME="${AVATAR_KB_NAME:-Hospital-en-v1}"
AUTOMATIC_VOICE="${AVATAR_AUTOMATIC_VOICE:-true}"
AVATAR_SKIN_ID="${AVATAR_SKIN_ID:-wav2lip_avatar_be35e75b_256}"

case "$KB_ID" in ''|*[!0-9]*) echo "Error: AVATAR_KB_ID must be a positive integer." >&2; exit 2;; esac
[ "$KB_ID" -gt 0 ] || { echo "Error: AVATAR_KB_ID must be a positive integer." >&2; exit 2; }
case "$AUTOMATIC_VOICE" in true|false) ;; *) echo "Error: AVATAR_AUTOMATIC_VOICE must be true or false." >&2; exit 2;; esac
case "$AVATAR_SKIN_ID" in wav2lip_avatar_*_256) ;; *) echo "Error: invalid AVATAR_SKIN_ID: $AVATAR_SKIN_ID" >&2; exit 2;; esac
[ -r "$APP/auto_start.sh" ] || { echo "Error: startup script not found or unreadable: $APP/auto_start.sh" >&2; exit 2; }
[ -r "$PROMPT_FILE" ] || { echo "Error: prompt file not found or unreadable: $PROMPT_FILE" >&2; exit 2; }

echo "Launching hospital en: Avatar $AVATAR_SKIN_ID, KB $KB_ID ($KB_NAME), OpenCC off, Automatic Voice $AUTOMATIC_VOICE"
cd "$APP"
exec env \
  DEMO_STT_LANGUAGE=en \
  DEMO_AVATAR_EN_ID="$AVATAR_SKIN_ID" \
  bash "$APP/auto_start.sh" \
  --scenario hospital \
  --system-prompt-file "$PROMPT_FILE" \
  --kb-id "$KB_ID" \
  --kb-name "$KB_NAME" \
  --automatic-voice "$AUTOMATIC_VOICE" \
  --opencc off
