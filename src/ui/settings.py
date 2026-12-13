import logging
import os
import threading
import webbrowser

from src.core.paths import is_packaged
from src.ui import theme as ui
from src.version import APP_VERSION, GITHUB_REPOSITORY_URL

THEMES = {"Igual ao Windows": "System", "Claro": "Light", "Escuro": "Dark"}


class SettingsPage(ui.Page):
    title = "Ajustes"
    help_topic = "Atualizações"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        config = app.config_mgr
        body = ui.scroll(self)
        body.pack(fill="both", expand=True, padx=(26, 12), pady=(0, 16))

        box = self._section(body, "Aparência")
        self.theme = ui.menu(box, list(THEMES), self._set_theme, width=200)
        self.theme.set(next((k for k, v in THEMES.items() if v == config.get("theme")), "Igual ao Windows"))
        self.theme.pack(anchor="w", padx=20, pady=(0, 18))

        box = self._section(body, "Início com o Windows")
        self._option(box, "Abrir quando o Windows iniciar", "start_with_windows",
                     "Sem isto, os backups agendados só rodam depois que alguém abrir o Poneglyph.")
        self._option(box, "Começar minimizado, ao lado do relógio", "start_minimized")

        box = self._section(body, "Atualizações")
        self._option(box, "Instalar atualizações automaticamente", "auto_update",
                     "A instalação espera o backup em andamento terminar e reabre o Poneglyph sozinha.")
        row = ui.plain(box)
        row.pack(fill="x", padx=20, pady=(0, 18))
        self.update_button = ui.button(row, "Procurar agora", self._update)
        self.update_button.pack(side="left")
        self.update_text = ui.label(row, "", color=ui.MUTED, wrap=460)
        self.update_text.pack(side="left", padx=14)

        box = self._section(body, "Sobre")
        ui.label(box, f"Poneglyph Backup {APP_VERSION}. Código aberto, licença MIT.").pack(fill="x", padx=20)
        row = ui.plain(box)
        row.pack(fill="x", padx=12, pady=(6, 14))
        ui.button(row, "Abrir no GitHub", lambda: webbrowser.open(GITHUB_REPOSITORY_URL), "link").pack(side="left")
        ui.button(row, "Abrir a pasta de registros", self._open_logs, "link").pack(side="left")

    def _section(self, parent, title):
        box = ui.card(parent)
        box.pack(fill="x", padx=6, pady=5)
        ui.label(box, title, 15, bold=True).pack(fill="x", padx=20, pady=(16, 10))
        return box

    def _option(self, parent, text, key, hint=""):
        widget = ui.checkbox(parent, text, self.app.config_mgr.get(key, True), lambda: self._save(key, bool(widget.get())))
        widget.pack(anchor="w", padx=20, pady=(0, 2 if hint else 14))
        if hint:
            ui.label(parent, hint, 12, color=ui.MUTED, wrap=600).pack(fill="x", padx=(48, 20), pady=(0, 14))

    def _save(self, key, value):
        self.app.save_config(dict(self.app.config_mgr.current_config, **{key: value}))

    def _set_theme(self, choice):
        self._save("theme", THEMES[choice])
        self.app.set_theme(THEMES[choice])

    def _update(self):
        install = self.app.updater.available is not None
        threading.Thread(target=self.app.updater.run, kwargs=dict(install=install, manual=True), daemon=True).start()

    def refresh(self, **kwargs):
        self.show_update_status()

    def show_update_status(self):
        available = self.app.updater.available
        text = self.app.update_status
        if available and not is_packaged():
            text += " A instalação só funciona no aplicativo instalado."
        self.update_text.configure(text=text)
        self.update_button.configure(text="Instalar agora" if available else "Procurar agora")

    def _open_logs(self):
        for handler in logging.getLogger().handlers:
            if isinstance(handler, logging.FileHandler):
                os.startfile(os.path.dirname(handler.baseFilename))
                return
