"""QEMU command assembly, QCOW2 snapshot helpers, and zero-RAM-waste handoff."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess

from .config import VMConfig, get_engine_dir, get_logs_dir


def resolve_qemu_binary() -> str:
    engine_qemu = get_engine_dir() / "qemu-system-x86_64"
    if engine_qemu.is_file():
        return str(engine_qemu)
    return shutil.which("qemu-system-x86_64") or str(engine_qemu)


def build_qemu_command(vm: VMConfig) -> list[str]:
    """Build the QEMU KVM + reims-graphics-pci command for macOS 27 Golden Gate."""
    qemu_bin = resolve_qemu_binary()
    engine_dir = get_engine_dir()
    rom_path = engine_dir / "ReimsGraphics.rom"

    # Keep topology clean for dual-core/quad-thread Intel laptops and larger CPUs
    threads = 2 if vm.cpus >= 2 and vm.cpus % 2 == 0 else 1
    cores = max(1, vm.cpus // threads)

    cpu_model = (
        "Haswell-noTSX,kvm=on,vendor=GenuineIntel,"
        "+invtsc,vmware-cpuid-freq=on,+ssse3,+sse4.2,+popcnt,+avx,+aes,+xsave,+xsaveopt,check"
    )

    cmd = [
        qemu_bin,
        "-name",
        vm.name,
        "-enable-kvm",
        "-machine",
        "q35,accel=kvm",
        "-cpu",
        cpu_model,
        "-smp",
        f"{vm.cpus},sockets=1,cores={cores},threads={threads}",
        "-m",
        f"{vm.ram_mb}",
        "-device",
        "isa-applesmc,osk=ourhardworkbythesewordsguardedpleasedontsteal(c)AppleComputerInc",
        "-smbios",
        "type=2",
        "-drive",
        f"if=pflash,format=raw,readonly=on,file={vm.ovmf_code}",
        "-drive",
        f"if=pflash,format=raw,file={vm.ovmf_vars}",
        # OpenCore boot image
        "-device",
        "ich9-ahci,id=sata",
        "-drive",
        f"id=OpenCoreBoot,if=none,format=raw,file={vm.opencore_path}",
        "-device",
        "ide-hd,bus=sata.2,drive=OpenCoreBoot",
        # Main Golden Gate QCOW2 disk over NVMe for low-overhead I/O
        "-drive",
        f"id=MacHDD,if=none,format=qcow2,cache=writeback,aio=threads,file={vm.disk_path}",
        "-device",
        "nvme,serial=GOLDENGATE01,drive=MacHDD",
        # USB controller + keyboard/tablet
        "-device",
        "qemu-xhci,id=xhci",
        "-device",
        "usb-kbd,bus=xhci.0",
        "-device",
        "usb-tablet,bus=xhci.0",
        # Network
        "-netdev",
        "user,id=net0" if vm.network_mode == "user" else "bridge,id=net0,br=br0",
        "-device",
        "vmxnet3,netdev=net0,id=net0-nic",
    ]

    if vm.audio_enabled:
        cmd.extend(["-device", "ich9-intel-hda", "-device", "hda-duplex"])

    if vm.gpu_mode == "reims-vgpu":
        cmd.extend(["-vga", "none", "-display", "none"])
        gpu_arg = "reims-graphics-pci"
        if rom_path.is_file():
            gpu_arg += f",romfile={rom_path}"
        cmd.extend(["-device", gpu_arg])
    else:
        cmd.extend(["-vga", "std", "-display", "sdl,gl=on"])

    if vm.extra_args:
        cmd.extend(vm.extra_args)

    return cmd


def format_qemu_command(vm: VMConfig) -> str:
    return " \\\n  ".join(shlex.quote(arg) for arg in build_qemu_command(vm))


def write_session_handoff(action: str, payload: dict | None = None) -> bool:
    """Write a handoff JSON file for golden-osx-session so the TUI exits cleanly (0 MB RAM)."""
    handoff_path = os.environ.get("GOLDEN_OSX_HANDOFF")
    if not handoff_path:
        return False
    data = {"action": action, "payload": payload or {}}
    Path(handoff_path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return True


def list_snapshots(disk_path: str) -> tuple[bool, str]:
    qemu_img = shutil.which("qemu-img")
    if not qemu_img:
        return (False, "qemu-img não encontrado neste sistema.")
    if not Path(disk_path).is_file():
        return (False, f"Disco não encontrado: {disk_path}")
    proc = subprocess.run([qemu_img, "snapshot", "-l", disk_path], capture_output=True, text=True)
    if proc.returncode != 0:
        return (False, (proc.stderr or proc.stdout).strip())
    return (True, (proc.stdout or "Nenhum snapshot encontrado.").strip())


def create_snapshot(disk_path: str, tag: str) -> tuple[bool, str]:
    qemu_img = shutil.which("qemu-img")
    if not qemu_img:
        return (False, "qemu-img não encontrado neste sistema.")
    if not Path(disk_path).is_file():
        return (False, f"Disco não encontrado: {disk_path}")
    proc = subprocess.run([qemu_img, "snapshot", "-c", tag, disk_path], capture_output=True, text=True)
    if proc.returncode != 0:
        return (False, (proc.stderr or proc.stdout).strip())
    return (True, f"Snapshot '{tag}' criado em {disk_path}.")


def restore_snapshot(disk_path: str, tag: str) -> tuple[bool, str]:
    qemu_img = shutil.which("qemu-img")
    if not qemu_img:
        return (False, "qemu-img não encontrado neste sistema.")
    proc = subprocess.run([qemu_img, "snapshot", "-a", tag, disk_path], capture_output=True, text=True)
    if proc.returncode != 0:
        return (False, (proc.stderr or proc.stdout).strip())
    return (True, f"Snapshot '{tag}' restaurado em {disk_path}.")


def delete_snapshot(disk_path: str, tag: str) -> tuple[bool, str]:
    qemu_img = shutil.which("qemu-img")
    if not qemu_img:
        return (False, "qemu-img não encontrado neste sistema.")
    proc = subprocess.run([qemu_img, "snapshot", "-d", tag, disk_path], capture_output=True, text=True)
    if proc.returncode != 0:
        return (False, (proc.stderr or proc.stdout).strip())
    return (True, f"Snapshot '{tag}' removido de {disk_path}.")


def read_latest_log(max_lines: int = 120) -> str:
    logs_dir = get_logs_dir()
    log_files = sorted(logs_dir.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not log_files:
        return (
            "Nenhum log encontrado ainda.\n\n"
            f"Os logs de execução do QEMU e da sessão serão salvos em:\n{logs_dir}"
        )
    latest = log_files[0]
    lines = latest.read_text(encoding="utf-8", errors="ignore").splitlines()
    tail = "\n".join(lines[-max_lines:])
    return f"=== {latest.name} (últimas {min(len(lines), max_lines)} linhas) ===\n\n{tail}"
