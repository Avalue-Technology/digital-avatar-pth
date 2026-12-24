#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
thirdparty="$root/app/thirdparty"
target="$thirdparty/xpu-smi-1.3.6"
package='xpu-smi_1.3.6_20260206.143628.1004f6cb.u24.04_amd64.deb'
sha256='f60e802b6f41350393e34b24793db888a8be514054769bd17e7a6e9c0c058b87'

if [[ $# -ne 0 || $(dpkg --print-architecture) != amd64 ]]; then
    printf 'Run bash scripts/install-xpu-smi.sh on amd64 Ubuntu.\n' >&2
    exit 2
fi
if [[ ! -x $target/usr/bin/xpu-smi ]]; then
    mkdir -p -- "$thirdparty"
    stage="$(mktemp -d "$thirdparty/.xpu-smi.XXXXXX")"
    trap 'rm -rf -- "$stage"' EXIT

    curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
        --connect-timeout 15 --retry 2 \
        "https://github.com/intel/xpumanager/releases/download/v1.3.6/$package" \
        --output "$stage/$package"
    printf '%s  %s\n' "$sha256" "$stage/$package" | sha256sum --check
    dpkg-deb -x "$stage/$package" "$stage/payload"
    test -x "$stage/payload/usr/bin/xpu-smi"

    # Publish the extracted directory in one move. Another installer may finish first.
    mv -nT -- "$stage/payload" "$target"
    test -x "$target/usr/bin/xpu-smi"
fi

printf 'XPU-SMI 1.3.6 is ready at %s/usr/bin/xpu-smi\n' "$target"
