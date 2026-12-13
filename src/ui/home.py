import os

from src.core.scheduler import next_run
from src.ui import theme as ui
from src.ui.status import describe_profile, friendly_date, profile_status


class HomePage(ui.Page):
    title = "Início"
    help_topic = "Primeiros passos"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.body = ui.scroll(self)
        self.body.pack(fill="both", expand=True, padx=(26, 12), pady=(0, 16))
        self._shown = None
        self._expired = []

    def refresh(self, **kwargs):
        self._shown = None
        self.refresh_data()

    def refresh_data(self):
        config = self.app.config_mgr.current_config
        logs = self.app.orchestrator.db_manager.get_logs()
        rows = []
        for conn in config["connections"]:
            status, upcoming = profile_status(conn, logs), next_run(conn)
            rows.append((
                conn["name"], describe_profile(conn), status.level, status.text, friendly_date(status.last_success),
                friendly_date(upcoming) if upcoming else "só manual",
            ))
        self._render(rows)
        if not config.get("purge_confirmed"):
            # Pastas de rede lentas não podem travar a janela.
            self.app.run_async(self.app.orchestrator.all_expired, lambda paths, error: self._set_expired(paths or []))
        else:
            self._set_expired([])

    def _set_expired(self, paths):
        if paths != self._expired:
            self._expired = paths
            self._render(self._shown, force=True)

    def _render(self, rows, force=False):
        if rows is None or (rows == self._shown and not force):
            return
        self._shown = rows
        ui.clear(self.body)
        if not rows:
            self.title_label.configure(text="Vamos proteger seus dados")
            self._render_welcome()
            return

        problems = [r for r in rows if r[2] in ("warn", "error")]
        self.title_label.configure(
            text="Tudo em dia" if not problems
            else f"{len(problems)} perfil precisa de atenção" if len(problems) == 1
            else f"{len(problems)} perfis precisam de atenção"
        )
        if self._expired:
            self._render_purge_notice()
        for row in rows:
            self._render_profile(*row)

    def _render_welcome(self):
        box = ui.card(self.body)
        box.pack(fill="x", padx=6, pady=4)
        ui.label(box, "Crie um perfil de backup", 17, bold=True).pack(fill="x", padx=24, pady=(24, 4))
        ui.label(
            box, "Um perfil diz o que copiar, para onde, em quais horários e por quanto tempo guardar. "
            "Leva uns dois minutos.", color=ui.MUTED, wrap=560,
        ).pack(fill="x", padx=24)
        row = ui.plain(box)
        row.pack(fill="x", padx=24, pady=(16, 24))
        ui.button(row, "Criar perfil", lambda: self.app.show("profiles", new=True), "primary").pack(side="left")
        ui.button(row, "Importar de um arquivo", lambda: self.app.show("profiles", import_file=True)).pack(
            side="left", padx=8)

    def _render_profile(self, name, description, level, status, last, upcoming):
        box = ui.card(self.body)
        box.pack(fill="x", padx=6, pady=5)
        box.grid_columnconfigure(0, weight=1)
        text = ui.plain(box)
        text.grid(row=0, column=0, sticky="ew", padx=(20, 12), pady=16)
        head = ui.plain(text)
        head.pack(fill="x")
        ui.label(head, name, 16, bold=True).pack(side="left")
        ui.label(head, status, color=ui.LEVEL_COLORS[level]).pack(side="left", padx=12)
        ui.label(text, description, color=ui.MUTED).pack(fill="x", pady=(2, 6))
        ui.label(text, f"Último backup: {last}     Próximo: {upcoming}").pack(fill="x")
        actions = ui.plain(box)
        actions.grid(row=0, column=1, padx=(0, 20))
        if level in ("warn", "error"):
            ui.button(actions, "Ver detalhes", lambda: self.app.show("history"), "link").pack(side="left", padx=(0, 6))
        ui.button(actions, "Fazer backup agora", lambda: self._backup(name)).pack(side="left")

    def _backup(self, name):
        if self.app.orchestrator.busy:
            self.app.say("Aguarde a operação atual terminar.")
            return
        conn = next(c for c in self.app.config_mgr.current_config["connections"] if c["name"] == name)
        self.app.orchestrator.execute_profile_backup(conn)

    # ---------------------------------------------------------------- primeira limpeza

    def _render_purge_notice(self):
        count = len(self._expired)
        box = ui.card(self.body)
        box.pack(fill="x", padx=6, pady=(4, 10))
        ui.label(
            box, f"{count} backup{'s' if count > 1 else ''} já passou do prazo" if count == 1
            else f"{count} backups já passaram do prazo", 15, bold=True, color=ui.WARN,
        ).pack(fill="x", padx=20, pady=(16, 2))
        ui.label(
            box, "As versões anteriores deixavam backups antigos para trás. Confira a lista e confirme uma única vez: "
            "depois disso, a limpeza passa a ser automática após cada backup.", color=ui.MUTED, wrap=640,
        ).pack(fill="x", padx=20)
        ui.button(box, "Conferir a lista", self._confirm_purge).pack(anchor="w", padx=20, pady=(12, 16))

    def _confirm_purge(self):
        paths = list(self._expired)

        def size_of(path):
            try:
                return os.path.getsize(path)
            except OSError:
                return 0

        def confirm():
            if self.app.save_config(dict(self.app.config_mgr.current_config, purge_confirmed=True)):
                self.app.orchestrator.execute_purge(paths)

        ui.Dialog(
            self.app, "Apagar backups fora do prazo",
            f"{len(paths)} arquivo(s), {ui.format_size(sum(map(size_of, paths)))}. O backup mais recente de cada perfil "
            "nunca é apagado. Os arquivos não vão para a Lixeira.",
            [f"{os.path.basename(p)}   ({os.path.dirname(p)})" for p in paths], "Apagar", confirm,
        )
