#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
model_id='OpenVINO/Qwen3.5-4B-int4-ov'
model_root="${1:-$root/app/models/multiserve/text-generation/OV/text_generation}"
manifest="$root/scripts/qwen35-4b-int4.sha256"
ovms_dir="$root/app/workers/thirdparty/ovms"
sources=(
    'OpenVINO/Qwen3.5-4B-int4-ov/resolve/d481b7fd22e6d2cfedef12e534973dbb3f32c690'
    'OpenVINO/Qwen3.5-4B-int8-ov/resolve/afd35214d0423cfe4292136c5d81bcf909bb0e16'
    'jermalk/qwen3.5-4b-int4-ov/resolve/4bec6444e890870fc7e8acacd7e0214c9b237a1a'
)

if [[ $# -gt 1 || $model_root == -* ]]; then
    printf 'Usage: bash scripts/install-qwen35-model.sh [model-root]\n' >&2
    exit 2
fi
mkdir -p -- "$model_root/OpenVINO"
model_root="$(cd -- "$model_root" && pwd -P)"
target="$model_root/$model_id"
exec {lock_fd}>"$model_root/.qwen35-install.lock"
flock "$lock_fd"

prepare_graph() {
    if [[ ! -x $ovms_dir/bin/ovms ]]; then
        printf 'OVMS is missing. Run bash scripts/install-app.sh first.\n' >&2
        return 1
    fi
    LD_LIBRARY_PATH="$ovms_dir/lib" PYTHONPATH="$ovms_dir/lib/python" \
        "$ovms_dir/bin/ovms" --pull --model_repository_path "$1" \
        --source_model "$model_id" --task text_generation --target_device GPU \
        --tool_parser hermes3
    test -s "$1/$model_id/graph.pbtxt"
}

if [[ -e $target || -L $target ]]; then
    printf 'Checking existing Qwen3.5 files in %s\n' "$target"
    if [[ -e $target/openvino_mtp_model.bin || -e $target/openvino_mtp_model.xml ]] ||
        ! (cd -- "$target" && sha256sum --check --strict --quiet "$manifest"); then
        printf 'Existing Qwen3.5 files differ from the verified model. Stop Demo Studio and move %s outside the OV model directory before retrying.\n' "$target" >&2
        exit 1
    fi
    if [[ ! -s $target/graph.pbtxt ]]; then
        prepare_graph "$model_root"
    fi
    touch -- "$target/.qwen35-verified"
else
    stage="$(mktemp -d "$model_root/.qwen35-install.XXXXXX")"
    trap 'rm -rf -- "$stage"' EXIT
    mkdir -p -- "$stage/$model_id"
    while read -r expected name; do
        downloaded=false
        for source in "${sources[@]}"; do
            printf 'Downloading %s from %s\n' "$name" "$source"
            if curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
                --connect-timeout 15 --retry 2 --output "$stage/$model_id/$name" \
                "https://huggingface.co/$source/$name" &&
                printf '%s  %s\n' "$expected" "$stage/$model_id/$name" | sha256sum --check --strict --quiet; then
                downloaded=true
                break
            fi
        done
        if [[ $downloaded != true ]]; then
            printf 'Could not download and verify %s from any pinned source.\n' "$name" >&2
            exit 1
        fi
    done < "$manifest"
    prepare_graph "$stage"
    touch -- "$stage/$model_id/.qwen35-verified"
    mv -nT -- "$stage/$model_id" "$target"
    test ! -e "$stage/$model_id"
fi

printf 'Qwen3.5 4B INT4 is verified and ready at %s\n' "$target"
