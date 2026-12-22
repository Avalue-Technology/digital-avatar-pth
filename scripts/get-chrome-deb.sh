#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
deb_dir="${1:-$root/debs}"
if [[ $# -gt 1 || $(dpkg --print-architecture) != amd64 ]]; then
    printf 'Usage on amd64 Ubuntu: bash scripts/get-chrome-deb.sh [download-directory]\n' >&2
    exit 2
fi
read -r version architecture < <(awk '$1 == "google-chrome-stable" { print $2, $3; exit }' "$root/packages.lock")
if [[ $architecture != amd64 || ! $version =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]]; then
    printf 'The Chrome version in packages.lock is invalid.\n' >&2
    exit 1
fi

filename="google-chrome-stable_${version}_amd64.deb"
matches_pin() {
    [[ -f $1 && ! -L $1 &&
        $(dpkg-deb -f "$1" Package 2>/dev/null) == google-chrome-stable &&
        $(dpkg-deb -f "$1" Version 2>/dev/null) == "$version" &&
        $(dpkg-deb -f "$1" Architecture 2>/dev/null) == amd64 ]]
}
mkdir -p -- "$deb_dir"
destination="$deb_dir/$filename"
if [[ -e $destination || -L $destination ]]; then
    matches_pin "$destination" || {
        printf 'Existing file does not match the Chrome pin: %s\n' "$destination" >&2
        exit 1
    }
    printf 'Chrome package ready: %s\n' "$destination"
    exit 0
fi

download="$(mktemp -- "$deb_dir/.chrome-download.XXXXXXXX")"
trap 'rm -f -- "$download"' EXIT
if ! curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --connect-timeout 15 --retry 2 \
    "https://dl.google.com/linux/chrome/deb/pool/main/g/google-chrome-stable/$filename" \
    --output "$download"; then
    printf 'Google could not supply Chrome %s. Obtain the exact amd64 .deb from a trusted archive and place it in %s.\n' \
        "$version" "$deb_dir" >&2
    exit 1
fi
matches_pin "$download" || {
    printf 'Downloaded file does not match the Chrome pin.\n' >&2
    exit 1
}
chmod 644 "$download"
if ! ln -- "$download" "$destination"; then
    printf 'Could not create %s. Check the destination and rerun.\n' "$destination" >&2
    exit 1
fi
printf 'Chrome package ready: %s\n' "$destination"
