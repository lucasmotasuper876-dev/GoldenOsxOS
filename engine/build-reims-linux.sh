#!/usr/bin/env bash
# Build tqmane/reims-vgpu + qemu-reims-vgpu for Linux x86_64 and package into ENGINE_OUT_DIR.
# Intended to run in GitHub Actions (ubuntu-latest) or a fast x86_64 Linux build machine.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

REIMS_REPO="${REIMS_REPO:-https://github.com/tqmane/reims-vgpu.git}"
REIMS_BRANCH="${REIMS_BRANCH:-windows-native-tahoe}"
SRC_DIR="${SRC_DIR:-${REPO_ROOT}/build/reims-vgpu-src}"
ENGINE_OUT_DIR="${ENGINE_OUT_DIR:-${REPO_ROOT}/build/engine-linux-x64}"

echo "==> [1/4] Cloning ${REIMS_REPO} (${REIMS_BRANCH})"
if [ ! -d "${SRC_DIR}/.git" ]; then
    git clone --branch "${REIMS_BRANCH}" --depth 1 "${REIMS_REPO}" "${SRC_DIR}"
else
    git -C "${SRC_DIR}" fetch --depth 1 origin "${REIMS_BRANCH}"
    git -C "${SRC_DIR}" reset --hard FETCH_HEAD
fi

echo "==> [2/4] Initializing vendor/qemu submodule"
git -C "${SRC_DIR}" submodule update --init --depth 1 vendor/qemu

echo "==> [3/4] Building reims-vgpu Vulkan library + qemu-system-x86_64"
pushd "${SRC_DIR}" >/dev/null
make qemu -j"$(nproc)"
popd >/dev/null

echo "==> [4/4] Packaging engine artifacts into ${ENGINE_OUT_DIR}"
rm -rf "${ENGINE_OUT_DIR}"
mkdir -p "${ENGINE_OUT_DIR}"

cp -p "${SRC_DIR}/build/qemu/qemu-system-x86_64" "${ENGINE_OUT_DIR}/qemu-system-x86_64"
cp -p "${SRC_DIR}/build/qemu/reims-vgpu-compile" "${ENGINE_OUT_DIR}/reims-vgpu-compile"

if [ -f "${SRC_DIR}/firmware/prebuilt/ReimsGraphics.rom" ]; then
    cp -p "${SRC_DIR}/firmware/prebuilt/ReimsGraphics.rom" "${ENGINE_OUT_DIR}/ReimsGraphics.rom"
fi

if [ -d "${SRC_DIR}/build/qemu/pc-bios" ]; then
    cp -a "${SRC_DIR}/build/qemu/pc-bios" "${ENGINE_OUT_DIR}/pc-bios"
fi

ls -lh "${ENGINE_OUT_DIR}"
echo "==> Engine build complete!"
