"""VM configuration and persistent storage for Golden OSX OS v2."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re


def get_data_dir() -> Path:
    """Return the persistent directory for VM configs and logs."""
    env_dir = os.environ.get("GOLDEN_OSX_DATA_DIR")
    if env_dir:
        return Path(env_dir)
    system_dir = Path("/var/lib/golden-osx")
    if system_dir.exists() and os.access(system_dir, os.W_OK):
        return system_dir
    return Path.home() / ".local" / "share" / "golden-osx"


def get_engine_dir() -> Path:
    """Return the directory containing reims-vgpu QEMU binaries and ROMs."""
    env_dir = os.environ.get("GOLDEN_OSX_ENGINE_DIR")
    if env_dir:
        return Path(env_dir)
    return Path("/opt/golden-osx/engine")


def get_vms_file() -> Path:
    data_dir = get_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "vms.json"


def get_logs_dir() -> Path:
    logs_dir = get_data_dir() / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    return logs_dir


def slugify_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "macos-vm"


@dataclass
class VMConfig:
    id: str
    name: str
    macos_version: str = "macOS 27 Golden Gate (26B131)"
    cpus: int = 4
    ram_mb: int = 4096
    disk_path: str = "/var/lib/golden-osx/disks/golden-gate.qcow2"
    opencore_path: str = "/var/lib/golden-osx/disks/golden-gate.gg-oc/OpenCore.img"
    ovmf_code: str = "/usr/share/OVMF/OVMF_CODE_4M.fd"
    ovmf_vars: str = "/var/lib/golden-osx/disks/golden-gate-ovmf-vars.fd"
    gpu_mode: str = "reims-vgpu"  # reims-vgpu | std-vga
    resolution: str = "1920x1080"
    network_mode: str = "user"  # user | bridge
    audio_enabled: bool = True
    extra_args: list[str] = field(default_factory=list)


def load_vms() -> list[VMConfig]:
    vms_file = get_vms_file()
    if not vms_file.is_file():
        return []
    try:
        raw = json.loads(vms_file.read_text(encoding="utf-8"))
        return [VMConfig(**item) for item in raw]
    except Exception:
        return []


def save_vms(vms: list[VMConfig]) -> None:
    vms_file = get_vms_file()
    payload = [asdict(vm) for vm in vms]
    vms_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def upsert_vm(vm: VMConfig) -> list[VMConfig]:
    vms = load_vms()
    for idx, existing in enumerate(vms):
        if existing.id == vm.id:
            vms[idx] = vm
            save_vms(vms)
            return vms
    vms.append(vm)
    save_vms(vms)
    return vms


def delete_vm(vm_id: str) -> list[VMConfig]:
    vms = [vm for vm in load_vms() if vm.id != vm_id]
    save_vms(vms)
    return vms
