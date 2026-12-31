#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Compila in una cartella separata. Non scrive sul sistema o sul boot.
# Build into a separate directory. Never install on the host or edit its boot.
set -euo pipefail

case ${1:-build} in
    --help|-h)
        echo "bash build.sh [--check | --prepare | build]"
        echo "Linux ARM64 or cross compiler. JOBS=2 by default. See README.md."
        exit 0 ;;
    --check|--prepare|build) ;;
    *) exit 2 ;;
esac
[[ $# -le 1 ]] || exit 2
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
release='6.18.68wifi-rt2'
archive="linux-$release.tar.gz"
source_dir="linux-$release"
work="out-$release"
jobs=${JOBS:-2}
[[ $jobs =~ ^[1-9][0-9]*$ ]] || exit 2
export PATH="$PATH:/usr/sbin:/sbin"

# Verifica la ricetta e i sorgenti prima di estrarli.
# In a repository checkout, fetch only the archive member from the matching release.
verify() {
    printf '%s  %s\n' "$1" "$2" | sha256sum --check -
}
verify 85596c2a3620aa4ac15baf460ddf12a7a386f6d8aa4f8371dcab045a9ea805e1 config-rt
verify c0baae15f328c9fd598bb7a12a4a6ca416de8bc74654d84cb7ca3cf466f60b35 owner-rt.patch
if [[ ! -f $archive ]]; then
    tmp=$(mktemp "./$archive.XXXXXX")
    trap 'unlink "$tmp" 2>/dev/null || true' EXIT
    curl -fL --proto '=https' --proto-redir '=https' \
        'https://github.com/citroale90/pi-dock-wifi/releases/download/kernel-6.18.68wifi-rt2/pi-dock-wifi-6.18.68wifi-rt2-source.tar' |
        tar -xOf - "pi-dock-wifi-6.18.68wifi-rt2-source/$archive" > "$tmp"
    verify 0bf79e01dc21af72396d1c7b50ff4ce4808c564d01cc710d20bc79ecd99cceeb "$tmp"
    mv "$tmp" "$archive"
    trap - EXIT
fi
verify 0bf79e01dc21af72396d1c7b50ff4ce4808c564d01cc710d20bc79ecd99cceeb "$archive"
[[ ${1:-build} != --check ]] || exit 0

# Una nuova directory per ogni build. WORKDIR può essere un disco dedicato.
# Start with a new directory. No source patches are needed after extraction.
[[ $(uname -s) == Linux && $EUID -ne 0 ]] || { echo "Use an unprivileged Linux account." >&2; exit 1; }
root=$PWD
work=${WORKDIR:-$PWD/$work}
[[ $work == /* && $work != *[[:space:]]* ]] || { echo "Use an absolute WORKDIR without spaces." >&2; exit 1; }
mkdir -- "$work"
tar --no-same-owner -xzf "$archive" -C "$work"
cd "$work"
verify c2382232da843d3a2acbfb73f8de9e5b7d965f7b1ff10b4002f8c0150931306b "$source_dir/net/core/dev.c"
out="$work/build"
stage="$work/stage"
mkdir "$out" "$stage"
cp "$root/config-rt" "$out/.config"

# Come nella build di riferimento. Reference compiler and build metadata.
export ARCH=arm64 CROSS_COMPILE=${CROSS_COMPILE-aarch64-linux-gnu-}
export KCFLAGS=-mtune=cortex-a76 LOCALVERSION='' LC_ALL=C TZ=UTC
export KBUILD_BUILD_USER=pi KBUILD_BUILD_HOST=pi-lab KBUILD_BUILD_VERSION=1
export KBUILD_BUILD_TIMESTAMP='Sun Dec 27 15:11:22 UTC 2026'
unset KERNELRELEASE KBUILD_OUTPUT
kernel_make() {
    # Deactivate optional pahole detection as in the original non-BTF build.
    make --no-print-directory -C "$source_dir" O="$out" PAHOLE=/dev/null "$@"
}
kernel_make olddefconfig
actual=$(kernel_make -s kernelrelease)
[[ $actual == "$release" ]] || { echo "Unexpected release $actual" >&2; exit 1; }
grep -qx 'CONFIG_PREEMPT_RT=y' "$out/.config"
grep -qx 'CONFIG_ARM64_16K_PAGES=y' "$out/.config"
if ! cmp -s "$root/config-rt" "$out/.config"; then
    "$source_dir/scripts/diffconfig" "$root/config-rt" "$out/.config"
    echo "Configuration drift. Use the reference compiler or review a separate build." >&2
    exit 1
fi
echo "OK $actual"
[[ ${1:-build} != --prepare ]] || exit 0

kernel_make -j"$jobs" Image.gz modules dtbs
kernel_make -j"$jobs" INSTALL_MOD_PATH="$stage" INSTALL_MOD_STRIP=1 modules_install
mod="$stage/lib/modules/$release"
[[ ! -L "$mod/build" ]] || unlink "$mod/build"
[[ ! -L "$mod/source" ]] || unlink "$mod/source"
depmod -b "$stage" -e -F "$out/System.map" "$release" 2>"$work/depmod.log"
depmod -b "$stage" -e -E "$out/Module.symvers" "$release" 2>>"$work/depmod.log"
[[ ! -s $work/depmod.log ]] || { cat "$work/depmod.log" >&2; exit 1; }
count=$(find "$mod/kernel" -type f -name '*.ko.xz' | wc -l)
[[ $count -eq 1878 ]] || { echo "Unexpected module count $count" >&2; exit 1; }
mkdir "$stage/boot"
cp "$out/arch/arm64/boot/Image.gz" "$stage/boot/kernel_2712_rt2.img"
printf 'OK %s modules, files in %s\n' "$count" "$stage"
