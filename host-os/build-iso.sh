#!/usr/bin/env bash
# Golden OSX OS v2 — Reproducible Debian 13 (Trixie) + Cage Live ISO Builder
# Must run as root on an x86_64 Linux host (e.g., GitHub Actions ubuntu-latest).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

WORK_DIR="${WORK_DIR:-${REPO_ROOT}/build/live-iso}"
OUT_DIR="${OUT_DIR:-${REPO_ROOT}/dist}"
ISO_NAME="${ISO_NAME:-golden-osx-os-v2-live-amd64.iso}"
DEBIAN_MIRROR="${DEBIAN_MIRROR:-http://deb.debian.org/debian}"
# trixie-backports (default) or forky (testing, guarantees latest 7.x kernel for reims-vgpu)
KERNEL_SUITE="${KERNEL_SUITE:-trixie-backports}"
# Optional path containing prebuilt reims-vgpu engine (qemu-system-x86_64, reims-vgpu-compile, ReimsGraphics.rom)
ENGINE_BUNDLE_DIR="${ENGINE_BUNDLE_DIR:-}"

ROOTFS="${WORK_DIR}/rootfs"
ISO_STAGING="${WORK_DIR}/iso"

cleanup() {
    set +e
    for mp in dev/pts dev proc sys; do
        if mountpoint -q "${ROOTFS}/${mp}" 2>/dev/null; then
            umount -lf "${ROOTFS}/${mp}"
        fi
    done
}
trap cleanup EXIT

if [ "$(id -u)" -ne 0 ]; then
    echo "Error: build-iso.sh must run as root." >&2
    exit 1
fi

echo "==> [1/7] Preparing workspace in ${WORK_DIR}"
rm -rf "${WORK_DIR}"
mkdir -p "${ROOTFS}" "${ISO_STAGING}/live" "${ISO_STAGING}/boot/grub" "${OUT_DIR}"

echo "==> [2/7] Bootstrapping minimal Debian 13 (trixie) rootfs"
debootstrap --variant=minbase --arch=amd64 trixie "${ROOTFS}" "${DEBIAN_MIRROR}"

echo "==> [3/7] Configuring APT repositories (trixie + backports + optional forky kernel pin)"
cat > "${ROOTFS}/etc/apt/sources.list" <<EOF
deb ${DEBIAN_MIRROR} trixie main contrib non-free non-free-firmware
deb ${DEBIAN_MIRROR} trixie-updates main contrib non-free non-free-firmware
deb http://security.debian.org/debian-security trixie-security main contrib non-free non-free-firmware
deb ${DEBIAN_MIRROR} trixie-backports main contrib non-free non-free-firmware
EOF

if [ "${KERNEL_SUITE}" = "forky" ]; then
    cat >> "${ROOTFS}/etc/apt/sources.list" <<EOF
deb ${DEBIAN_MIRROR} forky main contrib non-free non-free-firmware
EOF
    cat > "${ROOTFS}/etc/apt/preferences.d/99-pin-trixie" <<'EOF'
Package: *
Pin: release n=trixie
Pin-Priority: 900

Package: *
Pin: release n=trixie-backports
Pin-Priority: 500

Package: *
Pin: release n=forky
Pin-Priority: 100
EOF
fi

echo "golden-osx-os" > "${ROOTFS}/etc/hostname"
cat > "${ROOTFS}/etc/hosts" <<'EOF'
127.0.0.1   localhost
127.0.1.1   golden-osx-os
EOF

echo "==> [4/7] Installing minimal OS, kernel (${KERNEL_SUITE}), Cage, Mesa Vulkan ANV, KVM & Python"
mount --bind /dev "${ROOTFS}/dev"
mount --bind /dev/pts "${ROOTFS}/dev/pts"
mount -t proc proc "${ROOTFS}/proc"
mount -t sysfs sysfs "${ROOTFS}/sys"

chroot "${ROOTFS}" /bin/bash -euo pipefail <<CHROOT_EOF
export DEBIAN_FRONTEND=noninteractive
apt-get update

# Core live boot + systemd + minimal Wayland kiosk (Cage + Foot) + Vulkan (Mesa ANV) + KVM tools
apt-get install -y --no-install-recommends \
    systemd-sysv live-boot live-boot-initramfs-tools \
    dbus libpam-systemd sudo locales ca-certificates curl \
    cage foot fonts-dejavu-core \
    mesa-vulkan-drivers libvulkan1 vulkan-tools \
    intel-media-va-driver firmware-misc-nonfree firmware-iwlwifi \
    network-manager iproute2 iputils-ping \
    qemu-utils ovmf \
    linux-cpupower pciutils usbutils \
    pipewire wireplumber pipewire-pulse pipewire-alsa alsa-utils \
    python3 python3-venv python3-pip \
    libglib2.0-0 libpixman-1-0 libslirp0 libusb-1.0-0 libzstd1 libva2 \
    libfdt1 libspice-server1 libgnutls30t64 libdecor-0-0 libgbm1 libdrm2 \
    libxkbcommon0 libwayland-client0 libwayland-egl1 libwayland-cursor0 \
    libegl1 libgl1 libgtk-3-0t64 libpulse0

# Install newest available Linux kernel from selected suite (reims-vgpu requires Linux >= 7.2)
if ! apt-get install -y --no-install-recommends -t "${KERNEL_SUITE}" linux-image-amd64; then
    echo "Warning: failed to install kernel from ${KERNEL_SUITE}, falling back to trixie default"
    apt-get install -y --no-install-recommends linux-image-amd64
fi

# Upgrade Mesa Vulkan drivers from backports if newer is available
apt-get install -y --no-install-recommends -t trixie-backports mesa-vulkan-drivers || true

# Create unprivileged 'golden' user with KVM/GPU/audio/sudo access
useradd -m -s /bin/bash -G video,render,kvm,input,audio,netdev,sudo golden
echo "golden:golden" | chpasswd
echo "golden ALL=(ALL) NOPASSWD: ALL" > /etc/sudoers.d/golden
chmod 0440 /etc/sudoers.d/golden

# Prepare persistent/runtime directories
mkdir -p /opt/golden-osx/engine /var/lib/golden-osx/disks /var/lib/golden-osx/logs
chown -R golden:golden /var/lib/golden-osx /opt/golden-osx
CHROOT_EOF

echo "==> [5/7] Installing rootfs overlay, Golden OSX UI, and optional reims-vgpu engine"
cp -a "${SCRIPT_DIR}/rootfs-overlay/." "${ROOTFS}/"
chmod +x "${ROOTFS}/usr/local/bin/golden-osx-session"
chmod +x "${ROOTFS}/etc/profile.d/golden-osx-cage.sh"

cp -a "${REPO_ROOT}/ui" "${ROOTFS}/opt/golden-osx/ui"

if [ -n "${ENGINE_BUNDLE_DIR}" ] && [ -d "${ENGINE_BUNDLE_DIR}" ]; then
    echo "    Bundling reims-vgpu engine from ${ENGINE_BUNDLE_DIR}"
    cp -a "${ENGINE_BUNDLE_DIR}/." "${ROOTFS}/opt/golden-osx/engine/"
    chmod +x "${ROOTFS}/opt/golden-osx/engine/qemu-system-x86_64" || true
    chmod +x "${ROOTFS}/opt/golden-osx/engine/reims-vgpu-compile" || true
fi

chroot "${ROOTFS}" /bin/bash -euo pipefail <<'CHROOT_UI'
python3 -m venv /opt/golden-osx/venv
/opt/golden-osx/venv/bin/pip install --no-cache-dir --upgrade pip
/opt/golden-osx/venv/bin/pip install --no-cache-dir /opt/golden-osx/ui
chown -R golden:golden /opt/golden-osx

systemctl enable NetworkManager.service
systemctl enable golden-osx-perf.service

# Report installed kernel version for CI visibility
echo "Installed kernel(s):"
ls -la /boot/vmlinuz-*

# Strip caches to keep ISO and RAM footprint minimal
apt-get autoremove -y
apt-get clean
rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/* /usr/share/doc/* /usr/share/man/*
CHROOT_UI

cleanup

echo "==> [6/7] Building compressed SquashFS (zstd) and copying kernel/initrd"
VMLINUZ="$(ls -1 "${ROOTFS}"/boot/vmlinuz-* | sort -V | tail -n 1)"
INITRD="$(ls -1 "${ROOTFS}"/boot/initrd.img-* | sort -V | tail -n 1)"
cp "${VMLINUZ}" "${ISO_STAGING}/live/vmlinuz"
cp "${INITRD}" "${ISO_STAGING}/live/initrd"

mksquashfs "${ROOTFS}" "${ISO_STAGING}/live/filesystem.squashfs" \
    -comp zstd -Xcompression-level 15 -noappend -e boot

echo "==> [7/7] Creating hybrid UEFI + BIOS bootable ISO: ${OUT_DIR}/${ISO_NAME}"
cat > "${ISO_STAGING}/boot/grub/grub.cfg" <<'EOF'
set default="0"
set timeout=4

menuentry "Golden OSX OS v2 (Live — Cage + KVM + Vulkan)" {
    linux /live/vmlinuz boot=live components quiet
    initrd /live/initrd
}

menuentry "Golden OSX OS v2 (Live — Verbose / Debug Boot)" {
    linux /live/vmlinuz boot=live components
    initrd /live/initrd
}
EOF

grub-mkrescue -o "${OUT_DIR}/${ISO_NAME}" "${ISO_STAGING}" -- -volid "GOLDEN_OSX_V2"

ls -lh "${OUT_DIR}/${ISO_NAME}"
echo "==> Done! ISO ready at ${OUT_DIR}/${ISO_NAME}"
