#!/usr/bin/env bash
# Install the model exporter separately from the OVMS runtime.

setup_ovms_exporter() {
    local uv="$1" venv="$2" python_version="$3"
    shift 3
    local workers_dir marker
    workers_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)" || return 1
    marker="$venv/.openvino-2026.2-exporter-ready"

    if [[ -f $marker && -x $venv/bin/python && -x $venv/bin/optimum-cli ]]; then
        printf 'OpenVINO exporter already ready at %s\n' "$venv"
        return 0
    fi
    if [[ ! -x $venv/bin/python ]]; then
        "$uv" venv --python "$python_version" --allow-existing "$venv" || return 1
    fi
    "$uv" pip install --python "$venv/bin/python" \
        --prerelease allow --index-strategy unsafe-best-match \
        --requirements "$workers_dir/ovms-export-requirements.txt" "$@" || return 1
    "$uv" pip check --python "$venv/bin/python" || return 1
    "$venv/bin/python" -c 'import openvino, openvino_tokenizers' || return 1
    test -x "$venv/bin/optimum-cli" || return 1
    touch "$marker" || return 1
    printf 'OpenVINO exporter ready at %s\n' "$venv"
}
