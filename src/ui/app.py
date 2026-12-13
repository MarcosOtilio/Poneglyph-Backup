import logging
import os
import queue
import threading
from tkinter import messagebox

import customtkinter as ctk
from PIL import Image

from src.core.orchestrator import Orchestrator
from src.core.paths import assets_dir
from src.core.updater import Updater
from src.ui import theme as ui
from src.ui.help import HelpPage
from src.ui.history import HistoryPage
from src.ui.home import HomePage
from src.ui.profiles import ProfilesPage
from src.ui.restore import RestorePage
from src.ui.settings import SettingsPage
from src.ui.tray_manager import TrayManager, watch_show_requests

PAGES = [
    ("home", "Início", HomePage),
    ("profiles", "Perfis", ProfilesPage),
    ("restore", "Restaurar", RestorePage),
    ("history", "Histórico", HistoryPage),
    ("settings", "Ajustes", SettingsPage),
    ("help", "Ajuda", HelpPage),
]
STATE_LEVEL = {"STANDBY": "ok", "PROGRESS": "busy", "WARNING": "warn", "ERROR": "error"}


class App(ctk.CTk):
    """Janela principal. Só esta thread mexe na interface: as outras usam post()."""

    def __init__(self, config_mgr):
        super().__init__(fg_color=ui.BG)
        self.config_mgr = config_mgr
        self.orchestrator = Orchestrator(config_mgr)
        self.orchestrator.set_callback(lambda state, message: self.post(lambda: self._on_state(state, message)))
        self.updater = Updater(
            self.orchestrator, config_mgr, on_change=self._on_update_status, on_restart=lambda: self.post(self._quit)
        )
        self.update_status = ""
        self._calls = queue.Queue()
        self._told_about_tray = False

        ctk.set_appearance_mode(config_mgr.get("theme", "System"))
        self.title("Poneglyph Backup")
        self.geometry("1060x700")
        self.minsize(980, 620)
        self.iconbitmap(os.path.join(assets_dir(), "poneglyph-logo.ico"))
        self.protocol("WM_DELETE_WINDOW", self.hide)

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._build_sidebar()
        self.content = ui.plain(self)
        self.content.grid(row=0, column=1, sticky="nsew")
        self._build_status_bar()

        self.pages, self.current = {}, None
        self.tray = TrayManager(on_open=lambda: self.post(self.open), on_exit=lambda: self.post(self.ask_quit))
        self.tray.start()
        watch_show_requests(lambda: self.post(self.open))
        self.show("home")
        if not config_mgr.get("purge_confirmed"):
            self.run_async(self.orchestrator.first_purge_needs_review, self._on_purge_review)
        self._poll()
        self._tick()

    # ---------------------------------------------------------------- threads

    def post(self, func):
        """Agenda func para rodar na thread da interface. Pode ser chamado de qualquer thread."""
        self._calls.put(func)

    def _poll(self):
        while True:
            try:
                func = self._calls.get_nowait()
            except queue.Empty:
                break
            try:
                func()
            except Exception:
                logging.exception("Falha ao atualizar a interface")
        self.after(100, self._poll)

    def run_async(self, task, done):
        """Roda task fora da interface e chama done(resultado, erro) de volta nela."""
        def worker():
            try:
                result, error = task(), None
            except Exception as exc:
                logging.warning("Falha em segundo plano: %s", exc)
                result, error = None, exc
            self.post(lambda: done(result, error))
        threading.Thread(target=worker, daemon=True).start()

    def report_callback_exception(self, exc, value, trace):
        logging.error("Erro na interface", exc_info=(exc, value, trace))
        messagebox.showerror("Poneglyph Backup", f"Algo deu errado nesta tela: {value}", parent=self)

    # ---------------------------------------------------------------- navegação

    def _build_sidebar(self):
        sidebar = ctk.CTkFrame(self, width=196, corner_radius=0, fg_color=ui.SIDEBAR)
        sidebar.grid(row=0, column=0, rowspan=2, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.pack_propagate(False)
        logo = ctk.CTkImage(Image.open(os.path.join(assets_dir(), "logomarca.png")), size=(34, 34))
        ctk.CTkLabel(
            sidebar, text="  Poneglyph", image=logo, compound="left", font=ui.font(17, True), text_color="#FFFFFF"
        ).pack(anchor="w", padx=18, pady=(24, 24))
        self.nav = {}
        for page_id, name, _cls in PAGES:
            item = ctk.CTkButton(
                sidebar, text=name, anchor="w", height=38, corner_radius=6, font=ui.font(14), text_color="#E6EDF5",
                fg_color="transparent", hover_color=ui.SIDEBAR_ACTIVE, command=lambda p=page_id: self.show(p),
            )
            item.pack(fill="x", padx=12, pady=2)
            self.nav[page_id] = item

    def show(self, page_id, **kwargs):
        if self.current and not self.pages[self.current].can_leave():
            return
        if page_id not in self.pages:
            self.pages[page_id] = dict((p, cls) for p, _n, cls in PAGES)[page_id](self.content, self)
        if self.current:
            self.pages[self.current].pack_forget()
            self.nav[self.current].configure(fg_color="transparent")
        self.current = page_id
        self.nav[page_id].configure(fg_color=ui.SIDEBAR_ACTIVE)
        page = self.pages[page_id]
        page.pack(fill="both", expand=True)
        page.refresh(**kwargs)

    def set_theme(self, mode):
        ctk.set_appearance_mode(mode)
        ui.style_tables(self)

    # ---------------------------------------------------------------- situação

    def _build_status_bar(self):
        self.status_bar = ctk.CTkFrame(self, fg_color=ui.SURFACE, corner_radius=0, height=48)
        self.status_text = ui.label(self.status_bar, "")
        self.status_text.pack(side="left", padx=(32, 16), pady=10)
        self.progress = ctk.CTkProgressBar(
            self.status_bar, mode="indeterminate", width=160, height=6, progress_color=ui.ACCENT, fg_color=ui.BORDER
        )
        self.status_link = ui.button(self.status_bar, "Ver Histórico", lambda: self.show("history"), "link")
        self._hide_job = None

    def _on_state(self, state, message):
        busy = state == "PROGRESS"
        if self._hide_job:
            self.after_cancel(self._hide_job)
            self._hide_job = None
        self.status_bar.grid(row=1, column=1, sticky="ew")
        self.status_text.configure(text=message, text_color=ui.TEXT if busy else ui.LEVEL_COLORS[STATE_LEVEL[state]])
        self.progress.pack_forget()
        self.status_link.pack_forget()
        if busy:
            self.progress.pack(side="right", padx=32)
            self.progress.start()
        else:
            self.progress.stop()
            if state == "STANDBY":
                self._hide_job = self.after(8000, self.status_bar.grid_forget)
            else:
                self.status_link.pack(side="right", padx=24)
            self.pages[self.current].refresh_data()
        self.tray.update_state(state, message)

    def say(self, message):
        messagebox.showinfo("Poneglyph Backup", message, parent=self)

    def _on_update_status(self, text):
        def apply():
            self.update_status = text
            if "settings" in self.pages:
                self.pages["settings"].show_update_status()
        self.post(apply)

    def _on_purge_review(self, needed, error):
        if needed is False:
            # Nada acumulado da versão anterior: a limpeza automática já pode valer.
            self.save_config(dict(self.config_mgr.current_config, purge_confirmed=True))
        elif needed:
            self.tray.notify("Abra o Poneglyph para conferir os backups antigos e liberar a limpeza automática.")

    def _tick(self):
        """Mantém datas, situação e mudanças feitas pela linha de comando em dia."""
        if self.state() != "withdrawn":
            self.pages[self.current].refresh_data()
        self.after(60000, self._tick)

    def save_config(self, config) -> bool:
        if self.config_mgr.save_config(config):
            return True
        messagebox.showerror(
            "Poneglyph Backup", "Não foi possível gravar a configuração. Verifique o espaço em disco.", parent=self
        )
        return False

    # ---------------------------------------------------------------- janela

    def open(self):
        self.deiconify()
        self.lift()
        self.focus_force()
        self.pages[self.current].refresh_data()

    def hide(self):
        self.withdraw()
        if not self._told_about_tray:
            self._told_about_tray = True
            self.tray.notify("Os backups agendados continuam. Para abrir, use o ícone ao lado do relógio.")

    def ask_quit(self):
        self.open()
        text = "Com o Poneglyph fechado, os backups agendados não rodam."
        if self.orchestrator.busy:
            text = "Há uma operação em andamento e ela será interrompida.\n\n" + text
        if messagebox.askokcancel("Sair do Poneglyph?", text, icon="warning", parent=self):
            self._quit()

    def _quit(self):
        self.tray.stop()
        self.quit()
