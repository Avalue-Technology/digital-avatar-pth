#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
deb_dir="${1:-$root/debs}"
if [[ $# -gt 1 || $(dpkg --print-architecture) != amd64 ]]; then
    printf 'Usage on amd64 Ubuntu: bash scripts/get-npu-debs.sh [download-directory]\n' >&2
    exit 2
fi
mkdir -p -- "$deb_dir"
stage="$(mktemp -d)"
trap 'rm -f -- "$stage/intel-npu.tar.gz" "$stage/package.deb" "$stage/members"; rmdir -- "$stage"' EXIT
curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --connect-timeout 15 --retry 2 \
    https://github.com/intel/linux-npu-driver/releases/download/v1.33.0/linux-npu-driver-v1.33.0.20260529-26625960453-ubuntu2404.tar.gz \
    --output "$stage/intel-npu.tar.gz"
tar -tzf "$stage/intel-npu.tar.gz" > "$stage/members"

while read -r pkg version architecture; do
    [[ $pkg == intel-*-npu ]] || continue
    filename="${pkg}_${version}_${architecture}.deb"
    member="$(awk -F/ -v file="$filename" '$NF == file { print }' "$stage/members")"
    [[ -n $member ]] || { printf 'Package missing from Intel release: %s\n' "$filename" >&2; exit 1; }
    tar -xOzf "$stage/intel-npu.tar.gz" -- "$member" > "$stage/package.deb"
    if [[ $(dpkg-deb -f "$stage/package.deb" Package) != "$pkg" ||
          $(dpkg-deb -f "$stage/package.deb" Version) != "$version" ||
          $(dpkg-deb -f "$stage/package.deb" Architecture) != "$architecture" ]]; then
        printf 'Intel package metadata mismatch: %s\n' "$filename" >&2
        exit 1
    fi
    target="$deb_dir/$filename"
    if [[ -e $target || -L $target ]]; then
        cmp -- "$stage/package.deb" "$target"
    else
        install -m 644 -- "$stage/package.deb" "$target"
    fi
    printf 'Intel NPU package ready: %s\n' "$target"
done < "$root/packages.lock"
