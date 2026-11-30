"""Host diagnostics and hardware checks (Linux Live OS + macOS preview safe)."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess

from .config import get_engine_dir


@dataclass
class HostSnapshot:
    os_name: str
    kernel_release: str
    kernel_ok_reims: bool
    cpu_count: int
    ram_total_mb: int
    ram_free_mb: int
    kvm_available: bool
    cpu_governor: str
    vulkan_summary: str
    engine_qemu_present: bool
    engine_rom_present: bool
    engine_compiler_present: bool


def _parse_kernel_tuple(release: str) -> tuple[int, int]:
    match = re.match(r"^(\d+)\.(\d+)", release.strip())
    if not match:
        return (0, 0)
    return (int(match.group(1)), int(match.group(2)))


def _read_ram_mb() -> tuple[int, int]:
    system = platform.system()
    if system == "Linux":
        meminfo = Path("/proc/meminfo")
        if meminfo.is_file():
            total_kb = 0
            avail_kb = 0
            for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("MemTotal:"):
                    total_kb = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    avail_kb = int(line.split()[1])
            return (total_kb // 1024, avail_kb // 1024)
    elif system == "Darwin":
        try:
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True, timeout=2)
            total_mb = int(out.strip()) // (1024 * 1024)
            return (total_mb, 0)
        except Exception:
            pass
    return (0, 0)


def _read_cpu_governor() -> str:
    gov_path = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
    if gov_path.is_file():
        try:
            return gov_path.read_text(encoding="utf-8").strip()
        except Exception:
            return "unknown"
    return "n/a"


def _probe_vulkan() -> str:
    vk = shutil.which("vulkaninfo")
    if not vk:
        return "vulkaninfo não instalado"
    try:
        proc = subprocess.run(
            [vk, "--summary"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        output = (proc.stdout or "") + "\n" + (proc.stderr or "")
        devices = []
        api_ver = ""
        driver_info = ""
        for line in output.splitlines():
            stripped = line.strip()
            if stripped.startswith("deviceName"):
                devices.append(stripped.split("=", 1)[-1].strip())
            elif stripped.startswith("apiVersion") and not api_ver:
                api_ver = stripped.split("=", 1)[-1].strip()
            elif stripped.startswith("driverInfo") and not driver_info:
                driver_info = stripped.split("=", 1)[-1].strip()
        if devices:
            parts = [", ".join(devices)]
            if api_ver:
                parts.append(f"Vulkan {api_ver}")
            if driver_info:
                parts.append(driver_info)
            return " | ".join(parts)
        return "Nenhum dispositivo Vulkan detectado"
    except Exception as exc:
        return f"Erro ao consultar Vulkan: {exc}"


def collect_host_snapshot() -> HostSnapshot:
    system = platform.system()
    release = platform.release()
    kernel_tuple = _parse_kernel_tuple(release)
    kernel_ok = (system == "Linux") and (kernel_tuple >= (7, 2))
    ram_total, ram_free = _read_ram_mb()
    kvm_ok = Path("/dev/kvm").exists() and os.access("/dev/kvm", os.R_OK | os.W_OK)

    engine = get_engine_dir()
    qemu_bin = engine / "qemu-system-x86_64"
    rom_file = engine / "ReimsGraphics.rom"
    compiler_bin = engine / "reims-vgpu-compile"

    return HostSnapshot(
        os_name=f"{system} {platform.machine()}",
        kernel_release=release,
        kernel_ok_reims=kernel_ok,
        cpu_count=os.cpu_count() or 1,
        ram_total_mb=ram_total,
        ram_free_mb=ram_free,
        kvm_available=kvm_ok,
        cpu_governor=_read_cpu_governor(),
        vulkan_summary=_probe_vulkan(),
        engine_qemu_present=qemu_bin.is_file(),
        engine_rom_present=rom_file.is_file(),
        engine_compiler_present=compiler_bin.is_file(),
    )


def format_doctor_report(snap: HostSnapshot) -> str:
    def badge(ok: bool) -> str:
        return "[bold green]OK[/bold green]" if ok else "[bold yellow]PENDENTE[/bold yellow]"

    lines = [
        "[bold #f0b429]=== Golden OSX OS v2 — Diagnóstico do Host (Doctor) ===[/bold #f0b429]",
        "",
        f"Sistema:        {snap.os_name}",
        f"Kernel:         {snap.kernel_release}  {badge(snap.kernel_ok_reims)} (reims-vgpu no Linux exige >= 7.2)",
        f"CPU:            {snap.cpu_count} threads  |  Governador: {snap.cpu_governor}",
        f"Memória RAM:    {snap.ram_free_mb} MB livres / {snap.ram_total_mb} MB totais",
        f"KVM (/dev/kvm): {badge(snap.kvm_available)}",
        f"Vulkan:         {snap.vulkan_summary}",
        "",
        "[bold #f0b429]--- Engine reims-vgpu (/opt/golden-osx/engine) ---[/bold #f0b429]",
        f"qemu-system-x86_64: {badge(snap.engine_qemu_present)}",
        f"reims-vgpu-compile: {badge(snap.engine_compiler_present)}",
        f"ReimsGraphics.rom:  {badge(snap.engine_rom_present)}",
        "",
        "Dicas rápidas:",
        "• Em iGPU Intel (Iris 550 / UHD), mantenha o governador em 'performance'",
        "  para evitar queda de clock (~1.3 GHz) durante animações do macOS.",
        "• Se o kernel for < 7.2, rebuilde a ISO selecionando 'forky' no GitHub Actions.",
    ]
    return "\n".join(lines)


def set_cpu_performance_mode() -> tuple[bool, str]:
    if platform.system() != "Linux":
        return (False, "Disponível apenas no Linux (Golden OSX OS Live).")
    cpupower = shutil.which("cpupower")
    if cpupower:
        proc = subprocess.run(
            ["sudo", "-n", cpupower, "frequency-set", "-g", "performance"],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            return (True, "Governador de CPU alterado para 'performance'.")
        return (False, (proc.stderr or proc.stdout or "Falha ao executar cpupower").strip())
    return (False, "Ferramenta 'cpupower' não encontrada.")
