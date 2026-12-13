import os
from datetime import datetime
from tkinter import filedialog, messagebox

from src.core.orchestrator import database_list
from src.core.paths import db_package_name
from src.drivers.file_backup import FileBackupEngine
from src.storage.local import LocalStorageEngine
from src.ui import theme as ui
from src.ui.status import friendly_date, has_files

DATABASES, FILES = "Bancos de dados", "Pastas e arquivos"
SYSTEM_DATABASES = ("master", "model", "msdb", "tempdb", "admin", "local", "config")


def find_packages(conn: dict, kind: str) -> list:
    """Backups do perfil em todos os destinos, do mais novo ao mais antigo: [(data, tipo, tamanho, caminho)]."""
    names = [conn["name"]] + conn.get("previous_names", [])
    source = conn["file_backup"] if kind == FILES else conn
    prefixes = {f"poneglyph_{db_package_name(n)}_" for n in names}
    found = []
    for folder in dict.fromkeys(source.get("destinations", [])):
        if not os.path.isdir(folder):
            continue
        if kind == FILES:
            for chain in FileBackupEngine.discover_restore_points(folder, names).values():
                for package in chain:
                    label = "Completo" if package["backup_type"] == "full" else "Incremental"
                    found.append((datetime.fromtimestamp(package["timestamp"]), label, package["package_path"]))
            continue
        for name in os.listdir(folder):
            if name.endswith(".pgb") and name[:-19] in prefixes:  # prefixo + AAAAMMDD_HHMMSS + .pgb
                try:
                    when = datetime.strptime(name[-19:-4], "%Y%m%d_%H%M%S")
                except ValueError:
                    continue
                found.append((when, "Completo", os.path.join(folder, name)))
    return [(when, label, os.path.getsize(path), path) for when, label, path in sorted(found, reverse=True)]


class RestorePage(ui.Page):
    title = "Restaurar"
    help_topic = "Restaurar"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.conn, self.kind, self.package, self.request = None, DATABASES, None, 0
        top = ui.plain(self)
        top.pack(fill="x", padx=32, pady=(0, 12))
        ui.label(top, "Perfil").pack(side="left", padx=(0, 10))
        self.profile_menu = ui.menu(top, [""], self._set_profile, width=230)
        self.profile_menu.pack(side="left")
        self.kind_box = ui.plain(top, width=1, height=1)
        self.kind_box.pack(side="left", padx=14)
        ui.button(top, "Abrir outro arquivo", self._browse).pack(side="right")

        self.panel = ui.scroll(self, height=230)
        self.panel.pack(side="bottom", fill="x", padx=(26, 12), pady=(10, 16))
        self.table = ui.Table(self, [("Data", 170), ("Tipo", 110), ("Tamanho", 100), ("Pasta", 320)], self._select, 5)
        self.table.pack(fill="both", expand=True, padx=32)

    def refresh(self, **kwargs):
        names = [c["name"] for c in self.app.config_mgr.current_config["connections"]]
        self.profile_menu.configure(values=names or [""])
        if not names:
            self.conn = None
            self.table.fill([])
            self.profile_menu.set("")
            self._message("Crie um perfil com os dados do servidor antes de restaurar.")
            return
        self._set_profile(self.conn["name"] if self.conn and self.conn["name"] in names else names[0])

    def refresh_data(self):
        if self.conn:
            self._load()

    def _set_profile(self, name):
        self.conn = next(c for c in self.app.config_mgr.current_config["connections"] if c["name"] == name)
        self.profile_menu.set(name)
        kinds = [DATABASES] if self.conn.get("db_backup_enabled", True) else []
        if has_files(self.conn):
            kinds.append(FILES)
        if self.kind not in kinds:
            self.kind = kinds[0] if kinds else DATABASES
        ui.clear(self.kind_box)
        if len(kinds) > 1:
            self.kind_control = ui.segmented(self.kind_box, kinds, self._set_kind, self.kind)
            self.kind_control.pack()
        self._reset()

    def _set_kind(self, kind):
        self.kind = kind
        ui.highlight_segment(self.kind_control, kind)
        self._reset()

    def _reset(self):
        self.package = None
        self.table.fill([])
        self._message("Procurando backups...")
        self._load()

    def _load(self):
        """Pastas de rede podem demorar: a busca roda fora da interface e só a última conta."""
        self.request += 1
        request, conn, kind = self.request, self.conn, self.kind

        def done(packages, error):
            if request != self.request:
                return
            self.table.fill([
                (path, (friendly_date(when), label, ui.format_size(size), os.path.dirname(path)), "ok")
                for when, label, size, path in packages or []
            ])
            if error:
                self._message(f"Não foi possível ler as pastas de destino: {error}")
            elif not self.package:
                self._message("Escolha um backup na lista." if packages
                              else "Nenhum backup deste perfil foi encontrado nas pastas de destino.")

        self.app.run_async(lambda: find_packages(conn, kind), done)

    def _browse(self):
        if not self.conn:
            return
        types = [("Backup de arquivos", "*.pgb-files")] if self.kind == FILES else [("Backup de bancos", "*.pgb *.bak")]
        path = filedialog.askopenfilename(parent=self.app, title="Escolha o backup", filetypes=types)
        if path:
            self.table.tree.selection_set(())
            self._open(os.path.normpath(path))

    def _select(self, path):
        if path and path != self.package:
            self._open(path)

    def _message(self, text):
        ui.clear(self.panel)
        ui.label(self.panel, text, color=ui.MUTED, wrap=640).pack(fill="x", padx=6, pady=6)

    def _card(self, path):
        ui.clear(self.panel)
        box = ui.card(self.panel)
        box.pack(fill="x", padx=6)
        inner = ui.plain(box)
        inner.pack(fill="x", padx=20, pady=16)
        ui.label(inner, os.path.basename(path), 14, bold=True, wrap=620).pack(fill="x")
        return inner

    def _open(self, path):
        self.package = path
        if self.kind == FILES:
            self._show_files(path)
            return
        self._message("Lendo o backup...")

        def task():
            if path.lower().endswith(".bak"):
                return [{"filename": "", "database": "", "engine": ""}]
            return LocalStorageEngine().list_payloads(path)

        def done(payloads, error):
            if path != self.package:
                return
            if error or not payloads:
                self._message(f"Este arquivo não pôde ser lido. {error or 'Ele não contém bancos.'}")
            else:
                self._show_databases(path, payloads)
        self.app.run_async(task, done)

    # ---------------------------------------------------------------- bancos

    def _show_databases(self, path, payloads):
        box = self._card(path)
        ui.label(box, "Escolha o que restaurar e em qual banco. O banco de destino é substituído.", color=ui.MUTED).pack(
            fill="x", pady=(2, 8))
        own = database_list(self.conn)
        rows = []
        for payload in payloads:
            row = ui.plain(box)
            row.pack(fill="x", pady=3)
            # Um backup que não diz de qual banco é só vem preenchido se não houver dúvida.
            target = payload["database"] or (own[0] if len(own) == 1 and len(payloads) == 1 else "")
            check = ui.checkbox(
                row, payload["database"] or payload["filename"] or "Banco do arquivo", len(payloads) == 1, width=240)
            check.pack(side="left")
            ui.label(row, "restaurar em").pack(side="left", padx=10)
            field = ui.entry(row, width=230, placeholder_text="Nome do banco")
            if target:
                field.insert(0, target)
            field.pack(side="left")
            rows.append((payload["filename"], check, field))
        ui.button(box, "Restaurar", lambda: self._confirm_databases(path, rows), "primary").pack(anchor="w", pady=(12, 0))

    def _confirm_databases(self, path, rows):
        targets = {filename: field.get().strip() for filename, check, field in rows if check.get()}
        names = list(targets.values())
        if not targets:
            return self._warn("Marque pelo menos um banco.")
        if not all(names):
            return self._warn("Diga em qual banco restaurar cada item marcado.")
        if len({n.lower() for n in names}) != len(names):
            return self._warn("Cada item precisa de um banco de destino diferente.")
        if any(n.lower() in SYSTEM_DATABASES for n in names):
            return self._warn("Bancos do próprio servidor não podem ser substituídos por aqui.")
        if self.app.orchestrator.busy:
            return self._warn("Aguarde a operação atual terminar.")
        conn = self.conn
        ui.Dialog(
            self.app, "Substituir os bancos?",
            f"No servidor {conn['host']}, o conteúdo atual destes bancos será trocado pelo do backup e quem estiver "
            "conectado será desconectado. Antes, o Poneglyph guarda uma cópia de cada banco.",
            names, "Restaurar", lambda: self.app.orchestrator.execute_restore_batch(conn, path, targets), word="RESTAURAR",
        )

    # ---------------------------------------------------------------- arquivos

    def _show_files(self, path):
        box = self._card(path)
        ui.label(
            box, "As pastas voltam como estavam nesse momento. Uma pasta vazia permite conferir antes de substituir.",
            color=ui.MUTED, wrap=620).pack(fill="x", pady=(2, 8))
        row = ui.plain(box)
        row.pack(fill="x")
        field = ui.entry(row, width=420, placeholder_text="Pasta de destino")
        field.pack(side="left")

        def browse():
            folder = filedialog.askdirectory(parent=self.app, title="Escolha a pasta de destino")
            if folder:
                field.delete(0, "end")
                field.insert(0, os.path.normpath(folder))
        ui.button(row, "Escolher pasta", browse).pack(side="left", padx=8)
        ui.button(box, "Restaurar", lambda: self._confirm_files(path, field.get().strip()), "primary").pack(
            anchor="w", pady=(12, 0))

    def _confirm_files(self, path, folder):
        if not os.path.isabs(folder):
            return self._warn("Escolha a pasta de destino.")
        if self.app.orchestrator.busy:
            return self._warn("Aguarde a operação atual terminar.")
        ui.Dialog(
            self.app, "Restaurar as pastas?",
            "Arquivos com o mesmo nome nesta pasta serão substituídos. Os demais continuam onde estão.", [folder],
            "Restaurar", lambda: self.app.orchestrator.execute_file_restore(path, os.path.dirname(path), folder),
        )

    def _warn(self, text):
        messagebox.showwarning("Restaurar", text, parent=self.app)
