# Golden OSX OS v2

Minimalist **Debian 13 (Trixie) + Cage (Wayland)** appliance OS built to run **macOS 27 (Golden Gate)** VMs on x86_64 PCs using **KVM + `reims-vgpu` (native Vulkan)** and **`hao-runtime` + patched Tahoe x86_64 kernel** (no Stela full-system emulation).

## Architecture

```text
golden-osx-os/
├── ui/                # Golden OSX Manager — ultra-lightweight TUI (inspired by OSX-REIMS)
├── host-os/           # Reproducible Debian 13 Live ISO builder (Cage + Foot + Mesa ANV + KVM)
├── engine/            # Linux x86_64 build script for tqmane/reims-vgpu + qemu-reims-vgpu
└── .github/workflows/ # Cloud builds for Live ISO (v0.1 test) and Full ISO (with reims-vgpu)
```

### Zero-RAM-Waste Session Design
1. Boot autologins on `tty1` and launches **Cage** (minimal Wayland kiosk compositor).
2. Cage opens `foot` running **`golden-osx-ui`** (~25 MB RAM, keyboard + mouse TUI).
3. When you start a VM, `golden-osx-ui` hands off the launch config and **exits completely (0 MB RAM)** while `golden-osx-session` switches the CPU governor to `performance` and launches `qemu-system-x86_64` directly fullscreen in Cage.
4. When the macOS VM shuts down, the session returns straight back to `golden-osx-ui`.

## Quick Start

### 1. Preview the UI locally (macOS or Linux)
```bash
cd ui
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
golden-osx-ui
```

### 2. Build the Live ISO in the cloud (GitHub Actions)
1. Push this repo to GitHub.
2. Go to **Actions → Build Live ISO (v0.1 Test)** and click **Run workflow**.
   - Pick `trixie-backports` (default) or `forky` for the Linux kernel (Linux 7.2+ is required by `reims-vgpu`).
3. Download the `.iso` artifact when finished (~10–15 min).

### 3. Flash to USB & Test on your laptop
* **macOS:** use **BalenaEtcher** or `dd`:
  ```bash
  diskutil list
  diskutil unmountDisk /dev/diskN
  sudo dd if=golden-osx-os-v2.iso of=/dev/rdiskN bs=4m status=progress
  ```
* Boot from USB → open **5. Diagnóstico / Doctor** in the TUI to verify:
  - Kernel version (`>= 7.2`)
  - KVM (`/dev/kvm`)
  - Vulkan driver (`Mesa ANV` on Intel Iris 550)
  - CPU governor (`performance`)
  - Free RAM

### 4. Build Full ISO with `reims-vgpu` + QEMU
Run **Actions → Build Full ISO (with reims-vgpu)** once your USB hardware test passes.
