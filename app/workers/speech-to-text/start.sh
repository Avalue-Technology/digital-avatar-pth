#!/bin/bash
# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UV_CMD="$SCRIPT_DIR/../thirdparty/uv/uv"
ROOT_THIRDPARTY_DIR="$SCRIPT_DIR/../../thirdparty"
FFMPEG_PATH="$ROOT_THIRDPARTY_DIR/ffmpeg/bin/ffmpeg"

WORKERS_DIR="$(dirname "$SCRIPT_DIR")"
WORKERS_THIRDPARTY_DIR="$WORKERS_DIR/thirdparty"
OVMS_DIR="$WORKERS_THIRDPARTY_DIR/ovms"
OVMS_PATH="$WORKERS_THIRDPARTY_DIR/ovms/bin/ovms"

check_uv() {
    if [ -x "$UV_CMD" ]; then
        return 0
    fi
    echo "ERROR: uv not found at $UV_CMD"
    echo "Please run the workers setup script first."
    exit 1
}

check_ffmpeg() {
    if [ -x "$FFMPEG_PATH" ]; then
        return 0
    fi
    echo "ERROR: FFmpeg not found at $FFMPEG_PATH"
    echo "Please run the main setup script first."
    exit 1
}

check_ovms() {
    if [ -x "$OVMS_PATH" ]; then
        return 0
    fi
    echo "ERROR: OVMS not found at $OVMS_PATH"
    echo "Please run the workers setup script first."
    exit 1
}

check_uv
check_ffmpeg
check_ovms

OVMS_VERSION="v2026.2"
OPTIMUM_VENV_DIR="$SCRIPT_DIR/thirdparty/.venv"
OPTIMUM_EXPORT_MODEL_URL="https://raw.githubusercontent.com/openvinotoolkit/model_server/refs/tags/${OVMS_VERSION}/demos/common/export_models"
OPTIMUM_EXPORT_MODEL_SCRIPT="export_model.py"
source "$WORKERS_DIR/setup-ovms-exporter.sh"

download_file() {
    local url="$1"
    local output="$2"
    local description="${3:-file}"

    echo "Downloading $description..."
    if ! curl -fL --progress-bar "$url" -o "$output.tmp"; then
        echo "Failed to download $description from $url"
        return 1
    fi
    mv -- "$output.tmp" "$output" || return 1
    echo "Downloaded $description."
    return 0
}

setup_ovms_jinja() {
    local OVMS_LIB_PYTHON_DIR="$OVMS_DIR/lib/python"
    if [[ -d "$OVMS_LIB_PYTHON_DIR/jinja2" ]]; then
        echo "Jinja2 already installed in OVMS lib/python. Skipping."
        return 0
    fi
    echo "Installing Jinja2 and MarkupSafe into OVMS lib/python..."
    if ! "$UV_CMD" pip install --target "$OVMS_LIB_PYTHON_DIR" "Jinja2==3.1.6" "MarkupSafe==3.0.2"; then
        echo "Failed to install Jinja2/MarkupSafe into OVMS lib/python."
        return 1
    fi
    echo "Jinja2/MarkupSafe installed into OVMS lib/python."
    return 0
}

setup_optimum_venv() {
    mkdir -p "$SCRIPT_DIR/thirdparty"
    if [[ -f "$SCRIPT_DIR/thirdparty/$OPTIMUM_EXPORT_MODEL_SCRIPT" ]]; then
        echo "Optimum export model script already downloaded. Skipping."
    else
        echo "Downloading Optimum export model script..."
        if ! download_file "$OPTIMUM_EXPORT_MODEL_URL/$OPTIMUM_EXPORT_MODEL_SCRIPT" \
            "$SCRIPT_DIR/thirdparty/$OPTIMUM_EXPORT_MODEL_SCRIPT" "Optimum Export Model script"; then
            return 1
        fi
    fi

    setup_ovms_exporter "$UV_CMD" "$OPTIMUM_VENV_DIR" 3.11 modelscope Jinja2==3.1.6 MarkupSafe==3.0.2
}

cd "$SCRIPT_DIR"
setup_ovms_jinja
setup_optimum_venv
exec "$UV_CMD" run main.py "$@"
