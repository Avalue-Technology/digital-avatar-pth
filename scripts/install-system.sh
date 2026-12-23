#!/usr/bin/env bash
set -euo pipefail
shopt -s nullglob

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
mode="${1:---check}"
if (( $# )); then
    shift
fi
keep_running_kernel=false
use_apt_candidates=false
while [[ ${1:-} == --keep-running-kernel || ${1:-} == --use-apt-candidates ]]; do
    case "$1" in
        --keep-running-kernel) keep_running_kernel=true ;;
        --use-apt-candidates) use_apt_candidates=true ;;
    esac
    shift
done
deb_dir="${1:-$root/debs}"
if [[ $# -gt 1 || $deb_dir == --* || ( $mode != --check && $mode != --apply ) ]]; then
    printf 'Usage: bash scripts/install-system.sh [--check|--apply] [--keep-running-kernel] [--use-apt-candidates] [trusted-deb-directory]\n' >&2
    exit 2
fi
if [[ $EUID -eq 0 ]]; then
    printf 'Run as the desktop user. The install step invokes sudo when needed.\n' >&2
    exit 2
fi
. /etc/os-release
if [[ $ID != ubuntu || $VERSION_ID != 24.04 || $(dpkg --print-architecture) != amd64 ]]; then
    printf 'This installer targets amd64 Ubuntu 24.04.\n' >&2
    exit 2
fi

use_locked_package() {
    [[ -n $1 && $1 != \#* ]] &&
        [[ $keep_running_kernel == false || $1 != linux-*-6.17.0-29-generic ]]
}

use_pinned_version() {
    [[ $use_apt_candidates == false || $1 == google-chrome-stable ||
       $1 == intel-*-npu || $1 == linux-*-6.17.0-29-generic ]]
}

if [[ $mode == --apply ]]; then
    sudo apt-get update
    if ! command -v curl >/dev/null; then
        sudo apt-get install -y ca-certificates curl
    fi
fi
packages=(build-essential ca-certificates curl git jq libxml2 pkg-config unzip wget xdg-utils xz-utils)
missing=()
candidate_missing=()
while read -r package version architecture; do
    use_locked_package "$package" || continue
    if ! use_pinned_version "$package"; then
        candidate_version="$(LC_ALL=C apt-cache policy "$package" | awk '$1 == "Candidate:" { print $2 }')"
        if [[ -n $candidate_version && $candidate_version != '(none)' ]]; then
            packages+=("$package")
        else
            candidate_missing+=("$package")
        fi
        continue
    fi
    installed="$(dpkg-query -W -f='${db:Status-Status} ${Version}' "$package" 2>/dev/null || true)"
    [[ $installed != "installed $version" ]] || continue
    exact="$package=$version"
    if apt-cache show "$exact" 2>/dev/null | grep -Fx "Version: $version" >/dev/null; then
        packages+=("$exact")
        continue
    fi
    found=''
    for candidate in "$deb_dir"/"${package%%:*}"_*.deb; do
        if [[ -f $candidate && ! -L $candidate &&
            $(dpkg-deb -f "$candidate" Package 2>/dev/null) == "${package%%:*}" &&
            $(dpkg-deb -f "$candidate" Version 2>/dev/null) == "$version" &&
            $(dpkg-deb -f "$candidate" Architecture 2>/dev/null) == "$architecture" ]]; then
            found="$(realpath -- "$candidate")"
            break
        fi
    done
    if [[ -z $found && $package == google-chrome-stable && $mode == --apply ]]; then
        if bash "$root/scripts/get-chrome-deb.sh" "$deb_dir"; then
            found="$(realpath -- "$deb_dir/google-chrome-stable_${version}_amd64.deb")"
        fi
    fi
    if [[ -n $found ]]; then
        packages+=("$found")
    else
        missing+=("$exact")
    fi
done < "$root/packages.lock"

if (( ${#missing[@]} )); then
    printf 'Exact versions unavailable in APT and the supplied directory:\n' >&2
    printf '  %s\n' "${missing[@]}" >&2
fi
if (( ${#candidate_missing[@]} )); then
    printf 'Packages without an APT candidate in the configured repositories:\n' >&2
    printf '  %s\n' "${candidate_missing[@]}" >&2
fi
if (( ${#missing[@]} || ${#candidate_missing[@]} )); then
    exit 1
fi

apt-get -s --no-remove --no-install-recommends install "${packages[@]}"
if [[ $mode == --check ]]; then
    printf 'APT simulation passed. Use --apply to install these packages.\n'
    exit 0
fi

sudo apt-get --no-remove --no-install-recommends install "${packages[@]}"
printf 'Installed package versions:\n'
while read -r package version architecture; do
    use_locked_package "$package" || continue
    installed="$(dpkg-query -W -f='${db:Status-Status} ${Version}' "$package")"
    [[ $installed == installed\ * ]] &&
        { ! use_pinned_version "$package" || [[ $installed == "installed $version" ]]; } || {
        printf 'Installed version mismatch: %s\n' "$package" >&2
        exit 1
    }
    printf '  %s %s\n' "$package" "${installed#installed }"
done < "$root/packages.lock"
for group in render video; do
    getent group "$group" >/dev/null
done
sudo usermod -aG render,video "$(id -un)"
if [[ $keep_running_kernel == true ]]; then
    printf 'System packages installed. After rebooting, select %s in GRUB if needed before running the application stage.\n' "$(uname -r)"
else
    printf 'System packages installed. Reboot into Linux 6.17.0-29-generic, then run the application stage.\n'
fi
