#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
app="$root/app"
if [[ $# -ne 0 || $EUID -eq 0 ]]; then
    printf 'Run bash scripts/install-app.sh as the desktop user, with no arguments.\n' >&2
    exit 2
fi
if [[ ! -r $app/setup.sh || ! -r $app/frontend/package-lock.json || ! -s $app/deployment.json ]]; then
    printf 'The packaged application source and deployment presets must be assembled first.\n' >&2
    exit 1
fi
shopt -s nullglob
gpu=(/dev/dri/renderD*)
npu=(/dev/accel/accel*)
for class in gpu npu; do
    declare -n devices="$class"
    accessible=no
    for device in "${devices[@]}"; do
        if [[ -r $device && -w $device ]]; then
            accessible=yes
            break
        fi
    done
    if [[ $accessible != yes ]]; then
        printf 'The desktop user cannot access a %s device. Check drivers and group membership.\n' "$class" >&2
        exit 1
    fi
    unset -n devices
done
bash "$root/scripts/install-xpu-smi.sh"
cd "$app"
chmod +x ./auto_start.sh ./start.sh
bash ./setup.sh --verbose
test -r frontend/.next/BUILD_ID
bash "$root/scripts/install-qwen35-model.sh"
stt="$app/workers/speech-to-text"
uv="$app/workers/thirdparty/uv/uv"
(
    cd "$app/workers/lipsync"
    "$uv" sync --frozen
)
bash "$root/scripts/install-lipsync-npu-libs.sh"
(
    cd "$stt"
    "$uv" sync --frozen
)
opencc_target="$stt/thirdparty/opencc-python"
mkdir -p -- "$opencc_target"
opencc_requirements="$root/scripts/opencc-requirements.txt"
"$uv" pip install --python "$stt/.venv/bin/python" --target "$opencc_target" \
    --only-binary :all: --no-deps --require-hashes -r "$opencc_requirements"
(
    cd "$stt"
    "$stt/.venv/bin/python" -c 'from modules import stt_opencc; assert stt_opencc.initialize()["version"] == "1.4.2"'
)
printf 'Application built. Keep WAN connected for model download, KB indexing, skin creation and the online acceptance checks in the README.\n'
