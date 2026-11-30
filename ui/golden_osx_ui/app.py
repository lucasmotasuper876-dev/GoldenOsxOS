"""Golden OSX OS v2 — OSX-REIMS inspired lightweight TUI manager."""

from __future__ import annotations

import os
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, ContentSwitcher, DataTable, Footer, Input, Static

from . import __version__
from .config import VMConfig, delete_vm, load_vms, slugify_id, upsert_vm
from .qemu_runner import (
    build_qemu_command,
    create_snapshot,
    delete_snapshot,
    format_qemu_command,
    list_snapshots,
    read_latest_log,
    restore_snapshot,
    write_session_handoff,
)
from .system import collect_host_snapshot, format_doctor_report, set_cpu_performance_mode


class GoldenOSXApp(App):
    """Lightweight keyboard + mouse TUI for Golden OSX OS v2."""

    CSS_PATH = "style.tcss"
    TITLE = f"Golden OSX OS v2 — Manager {__version__}"

    BINDINGS = [
        Binding("1", "switch_view('vms')", "1:VMs", show=True),
        Binding("2", "switch_view('create')", "2:Criar/Importar", show=True),
        Binding("3", "switch_view('snapshots')", "3:Snapshots", show=True),
        Binding("4", "switch_view('logs')", "4:Logs", show=True),
        Binding("5", "switch_view('doctor')", "5:Doctor", show=True),
        Binding("6", "switch_view('system')", "6:Sistema", show=True),
        Binding("r", "refresh_all", "Atualizar", show=True),
        Binding("q", "quit", "Sair", show=True),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.vms: list[VMConfig] = []
        self.selected_vm_id: str | None = None

    def compose(self) -> ComposeResult:
        with Horizontal(id="topbar"):
            yield Static(f"◆ GOLDEN OSX OS v2 ({__version__})", id="brand")
            yield Static("Carregando status do host...", id="host-status")

        with Horizontal(id="body"):
            with Vertical(id="sidebar"):
                yield Static("MENU PRINCIPAL", classes="nav-title")
                yield Button("1. VMs & Iniciar", id="nav-vms", classes="nav-btn active")
                yield Button("2. Criar / Importar VM", id="nav-create", classes="nav-btn")
                yield Button("3. Snapshots QCOW2", id="nav-snapshots", classes="nav-btn")
                yield Button("4. Logs do QEMU", id="nav-logs", classes="nav-btn")
                yield Button("5. Diagnóstico (Doctor)", id="nav-doctor", classes="nav-btn")
                yield Button("6. Sistema & Energia", id="nav-system", classes="nav-btn")

            with ContentSwitcher(initial="view-vms", id="main-pane"):
                # 1. VMs & Start
                with Vertical(id="view-vms"):
                    yield Static("1. Máquinas Virtuais (macOS 27 Golden Gate)", classes="section-title")
                    yield Static(
                        "Selecione uma VM com as setas ou mouse. Ao iniciar, a UI fecha (0 MB RAM) e o QEMU abre em tela cheia.",
                        classes="hint",
                    )
                    yield DataTable(id="vm-table")
                    with Horizontal(classes="action-row"):
                        yield Button("▶ Iniciar VM", id="btn-start-vm", variant="success")
                        yield Button("Ver comando QEMU", id="btn-preview-cmd", variant="primary")
                        yield Button("Editar", id="btn-edit-vm")
                        yield Button("Excluir", id="btn-delete-vm", variant="error")
                    yield Static(
                        "Nenhuma VM selecionada. Use [2. Criar / Importar VM] para cadastrar seu disco .qcow2.",
                        id="vm-preview-box",
                        classes="output-box",
                    )

                # 2. Create / Import VM
                with VerticalScroll(id="view-create"):
                    yield Static("2. Criar / Importar VM macOS 27", classes="section-title")
                    yield Static(
                        "Cadastre um disco .qcow2 gerado pelo reims-golden-gate + imagem OpenCore (.gg-oc).",
                        classes="hint",
                    )
                    yield Static("Nome da VM:", classes="field-label")
                    yield Input(placeholder="Ex: macOS 27 Golden Gate", id="in-name")
                    yield Static("vCPUs (Core i5 2c/4t → 2 ou 4):", classes="field-label")
                    yield Input(value="4", id="in-cpus")
                    yield Static("RAM em MB (ex: 4096 ou 6144):", classes="field-label")
                    yield Input(value="4096", id="in-ram")
                    yield Static("Caminho do disco .qcow2:", classes="field-label")
                    yield Input(value="/var/lib/golden-osx/disks/golden-gate.qcow2", id="in-disk")
                    yield Static("Caminho da imagem OpenCore (.img):", classes="field-label")
                    yield Input(
                        value="/var/lib/golden-osx/disks/golden-gate.gg-oc/OpenCore.img",
                        id="in-oc",
                    )
                    yield Static("Modo de GPU (reims-vgpu ou std-vga):", classes="field-label")
                    yield Input(value="reims-vgpu", id="in-gpu")
                    with Horizontal(classes="action-row"):
                        yield Button("Salvar VM", id="btn-save-vm", variant="success")
                        yield Button("Limpar formulário", id="btn-clear-form")

                # 3. Snapshots
                with Vertical(id="view-snapshots"):
                    yield Static("3. Snapshots QCOW2 (Rollback instantâneo)", classes="section-title")
                    yield Static(
                        "Usa a VM selecionada na aba [1]. Crie um snapshot antes de atualizar o Golden Gate!",
                        classes="hint",
                    )
                    yield Input(placeholder="Nome do snapshot (ex: gg-working-v1)", id="in-snap-tag")
                    with Horizontal(classes="action-row"):
                        yield Button("Listar", id="btn-snap-list", variant="primary")
                        yield Button("Criar Snapshot", id="btn-snap-create", variant="success")
                        yield Button("Restaurar", id="btn-snap-restore", variant="warning")
                        yield Button("Apagar", id="btn-snap-delete", variant="error")
                    yield Static("Selecione uma VM e clique em 'Listar'.", id="snap-output", classes="output-box")

                # 4. Logs
                with Vertical(id="view-logs"):
                    yield Static("4. Logs da Sessão e QEMU", classes="section-title")
                    with Horizontal(classes="action-row"):
                        yield Button("Recarregar logs", id="btn-refresh-logs", variant="primary")
                    yield Static("", id="logs-output", classes="output-box")

                # 5. Doctor / Diagnostics
                with Vertical(id="view-doctor"):
                    yield Static("5. Diagnóstico de Hardware (Doctor)", classes="section-title")
                    with Horizontal(classes="action-row"):
                        yield Button("Rodar Doctor novamente", id="btn-run-doctor", variant="primary")
                        yield Button("Ativar CPU Performance", id="btn-cpu-perf", variant="success")
                        yield Button("Configurar Wi-Fi (nmtui)", id="btn-nmtui")
                    yield Static("Coletando informações do host...", id="doctor-output", classes="output-box")

                # 6. System & Power
                with Vertical(id="view-system"):
                    yield Static("6. Sistema, Rede & Energia", classes="section-title")
                    yield Static(
                        "Controles rápidos do Golden OSX OS Live (Cage + Debian 13).",
                        classes="hint",
                    )
                    with Horizontal(classes="action-row"):
                        yield Button("Abrir Terminal (bash)", id="btn-shell", variant="primary")
                        yield Button("Configurar Rede (nmtui)", id="btn-sys-nmtui")
                        yield Button("Reiniciar", id="btn-reboot", variant="warning")
                        yield Button("Desligar", id="btn-poweroff", variant="error")
                    yield Static(
                        "Sessão controlada por golden-osx-session (modo Live).\n"
                        "Se você estiver rodando uma prévia no macOS, apenas os menus de preview ficam ativos.",
                        id="system-output",
                        classes="output-box",
                    )

        yield Static("Pronto.", id="status-banner")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#vm-table", DataTable)
        table.cursor_type = "row"
        table.add_columns("ID", "Nome", "vCPU", "RAM", "GPU", "Disco")
        self.action_refresh_all()

    def set_status(self, message: str) -> None:
        self.query_one("#status-banner", Static).update(message)

    def _get_selected_vm(self) -> VMConfig | None:
        if not self.vms:
            return None
        if self.selected_vm_id:
            for vm in self.vms:
                if vm.id == self.selected_vm_id:
                    return vm
        return self.vms[0]

    def _reload_vm_table(self) -> None:
        self.vms = load_vms()
        table = self.query_one("#vm-table", DataTable)
        table.clear()
        for vm in self.vms:
            table.add_row(
                vm.id,
                vm.name,
                str(vm.cpus),
                f"{vm.ram_mb} MB",
                vm.gpu_mode,
                vm.disk_path,
                key=vm.id,
            )
        if self.vms and not self._get_selected_vm():
            self.selected_vm_id = self.vms[0].id
        self._update_vm_preview()

    def _update_vm_preview(self) -> None:
        box = self.query_one("#vm-preview-box", Static)
        vm = self._get_selected_vm()
        if not vm:
            box.update(
                "Nenhuma VM cadastrada.\n\n"
                "Pressione [2] para criar ou importar sua VM macOS 27 Golden Gate."
            )
            return
        preview = (
            f"VM selecionada: {vm.name} ({vm.id})\n"
            f"Recursos: {vm.cpus} vCPUs | {vm.ram_mb} MB RAM | GPU: {vm.gpu_mode}\n"
            f"Disco: {vm.disk_path}\n"
            f"OpenCore: {vm.opencore_path}\n\n"
            f"Comando QEMU gerado:\n{format_qemu_command(vm)}"
        )
        box.update(preview)

    def _refresh_host_and_doctor(self) -> None:
        snap = collect_host_snapshot()
        kvm_txt = "KVM OK" if snap.kvm_available else "Sem KVM"
        ram_txt = (
            f"{snap.ram_free_mb}/{snap.ram_total_mb} MB"
            if snap.ram_free_mb
            else f"{snap.ram_total_mb} MB"
        )
        self.query_one("#host-status", Static).update(
            f"Kernel {snap.kernel_release}  |  {kvm_txt}  |  RAM: {ram_txt}  |  CPU: {snap.cpu_governor}"
        )
        self.query_one("#doctor-output", Static).update(format_doctor_report(snap))

    def action_refresh_all(self) -> None:
        self._reload_vm_table()
        self._refresh_host_and_doctor()
        self.query_one("#logs-output", Static).update(read_latest_log())
        self.set_status("Painel atualizado.")

    def action_switch_view(self, view: str) -> None:
        self.query_one("#main-pane", ContentSwitcher).current = f"view-{view}"
        for key in ("vms", "create", "snapshots", "logs", "doctor", "system"):
            btn = self.query_one(f"#nav-{key}", Button)
            if key == view:
                btn.add_class("active")
            else:
                btn.remove_class("active")
        if view == "logs":
            self.query_one("#logs-output", Static).update(read_latest_log())
        elif view == "doctor":
            self._refresh_host_and_doctor()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.row_key and event.row_key.value:
            self.selected_vm_id = str(event.row_key.value)
            self._update_vm_preview()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id or ""

        # Navigation buttons
        if bid.startswith("nav-"):
            self.action_switch_view(bid.removeprefix("nav-"))
            return

        # 1. VM actions
        if bid == "btn-start-vm":
            vm = self._get_selected_vm()
            if not vm:
                self.set_status("Crie ou importe uma VM primeiro na aba [2].")
                return
            cmd = build_qemu_command(vm)
            if write_session_handoff("run_vm", {"vm_id": vm.id, "vm_name": vm.name, "cmd": cmd}):
                self.exit(0)
            else:
                self.set_status(
                    "Modo preview (fora da sessão Cage Live). Comando QEMU exibido no painel."
                )
                self._update_vm_preview()
            return

        if bid == "btn-preview-cmd":
            self._update_vm_preview()
            self.set_status("Comando QEMU atualizado no painel.")
            return

        if bid == "btn-edit-vm":
            vm = self._get_selected_vm()
            if not vm:
                self.set_status("Nenhuma VM selecionada para editar.")
                return
            self.query_one("#in-name", Input).value = vm.name
            self.query_one("#in-cpus", Input).value = str(vm.cpus)
            self.query_one("#in-ram", Input).value = str(vm.ram_mb)
            self.query_one("#in-disk", Input).value = vm.disk_path
            self.query_one("#in-oc", Input).value = vm.opencore_path
            self.query_one("#in-gpu", Input).value = vm.gpu_mode
            self.action_switch_view("create")
            self.set_status(f"Editando VM '{vm.name}'.")
            return

        if bid == "btn-delete-vm":
            vm = self._get_selected_vm()
            if not vm:
                return
            delete_vm(vm.id)
            self.selected_vm_id = None
            self._reload_vm_table()
            self.set_status(f"VM '{vm.name}' removida da lista (arquivo .qcow2 mantido no disco).")
            return

        # 2. Save / Clear form
        if bid == "btn-save-vm":
            name = self.query_one("#in-name", Input).value.strip() or "macOS 27 Golden Gate"
            try:
                cpus = max(1, int(self.query_one("#in-cpus", Input).value.strip()))
                ram_mb = max(2048, int(self.query_one("#in-ram", Input).value.strip()))
            except ValueError:
                self.set_status("Erro: vCPUs e RAM precisam ser números inteiros.")
                return
            disk_path = self.query_one("#in-disk", Input).value.strip()
            oc_path = self.query_one("#in-oc", Input).value.strip()
            gpu_mode = self.query_one("#in-gpu", Input).value.strip() or "reims-vgpu"
            vm_id = slugify_id(name)
            vm = VMConfig(
                id=vm_id,
                name=name,
                cpus=cpus,
                ram_mb=ram_mb,
                disk_path=disk_path,
                opencore_path=oc_path,
                gpu_mode=gpu_mode,
            )
            upsert_vm(vm)
            self.selected_vm_id = vm.id
            self._reload_vm_table()
            self.action_switch_view("vms")
            self.set_status(f"VM '{vm.name}' salva com sucesso.")
            return

        if bid == "btn-clear-form":
            self.query_one("#in-name", Input).value = ""
            self.query_one("#in-cpus", Input).value = "4"
            self.query_one("#in-ram", Input).value = "4096"
            self.set_status("Formulário limpo.")
            return

        # 3. Snapshots
        if bid in ("btn-snap-list", "btn-snap-create", "btn-snap-restore", "btn-snap-delete"):
            vm = self._get_selected_vm()
            out = self.query_one("#snap-output", Static)
            if not vm:
                out.update("Nenhuma VM selecionada.")
                return
            tag = self.query_one("#in-snap-tag", Input).value.strip()
            if bid == "btn-snap-list":
                _, text = list_snapshots(vm.disk_path)
            elif not tag:
                text = "Informe um nome de snapshot no campo acima."
            elif bid == "btn-snap-create":
                _, text = create_snapshot(vm.disk_path, tag)
            elif bid == "btn-snap-restore":
                _, text = restore_snapshot(vm.disk_path, tag)
            else:
                _, text = delete_snapshot(vm.disk_path, tag)
            out.update(text)
            self.set_status("Operação de snapshot concluída.")
            return

        # 4. Logs
        if bid == "btn-refresh-logs":
            self.query_one("#logs-output", Static).update(read_latest_log())
            self.set_status("Logs recarregados.")
            return

        # 5. Doctor
        if bid == "btn-run-doctor":
            self._refresh_host_and_doctor()
            self.set_status("Diagnóstico atualizado.")
            return

        if bid == "btn-cpu-perf":
            _, msg = set_cpu_performance_mode()
            self._refresh_host_and_doctor()
            self.set_status(msg)
            return

        # 6. System & Handoff
        if bid in ("btn-nmtui", "btn-sys-nmtui"):
            if write_session_handoff("nmtui"):
                self.exit(0)
            else:
                self.set_status("nmtui só pode ser aberto dentro da sessão Live Linux.")
            return

        if bid == "btn-shell":
            if write_session_handoff("shell"):
                self.exit(0)
            else:
                self.set_status("Shell integrado disponível na sessão Live Linux.")
            return

        if bid == "btn-reboot":
            if write_session_handoff("reboot"):
                self.exit(0)
            else:
                self.set_status("Reinicialização desativada no modo preview.")
            return

        if bid == "btn-poweroff":
            if write_session_handoff("poweroff"):
                self.exit(0)
            else:
                self.set_status("Desligamento desativado no modo preview.")
            return


def main() -> None:
    # Ensure Textual gets crisp colors inside foot / Cage
    os.environ.setdefault("COLORTERM", "truecolor")
    GoldenOSXApp().run()


if __name__ == "__main__":
    main()
