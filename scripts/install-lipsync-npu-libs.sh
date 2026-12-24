#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
python="$root/app/workers/lipsync/.venv/bin/python"
if [[ ! -x $python ]]; then
    printf 'Lipsync Python environment is missing. Run bash scripts/install-app.sh.\n' >&2
    exit 1
fi

libs="$("$python" -I -c 'from pathlib import Path; import openvino; print(Path(openvino.__file__).resolve().parent / "libs")')"
if [[ ! -d $libs ]]; then
    printf 'OpenVINO library directory is missing: %s\n' "$libs" >&2
    exit 1
fi

missing=()
for name in libopenvino_intel_npu_compiler_loader.so libopenvino_intel_npu_compiler.so; do
    if [[ ! -f $libs/$name || ! -r $libs/$name || ! -s $libs/$name ]]; then
        missing+=("$name")
    fi
done
if (( ${#missing[@]} )); then
    if ! package_files=$(dpkg-query -L intel-driver-compiler-npu); then
        printf 'Install intel-driver-compiler-npu using scripts/install-system.sh first.\n' >&2
        exit 1
    fi

    stage="$(mktemp -d "$libs/.npu-compiler.XXXXXX")"
    trap 'rm -f -- "$stage"/*.so; rmdir -- "$stage"' EXIT
    for name in "${missing[@]}"; do
        source=$(awk -F/ -v name="$name" '$NF == name && /^\// {print; exit}' <<< "$package_files")
        if [[ ! -f $source || ! -r $source || ! -s $source ]]; then
            printf 'Intel NPU compiler library is missing from the installed package: %s\n' "$name" >&2
            exit 1
        fi
        install -m 644 -- "$source" "$stage/$name"
    done
    for name in "${missing[@]}"; do
        mv -fT -- "$stage/$name" "$libs/$name"
    done
fi

printf 'Lipsync NPU compiler libraries are ready at %s\n' "$libs"
