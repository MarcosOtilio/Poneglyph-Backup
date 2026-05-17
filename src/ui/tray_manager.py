import pystray
from PIL import Image
import threading
import sys
import pathlib
import logging
import os

class TrayManager:
    """
    Gerenciador nativo da bandeja do sistema (System Tray).
    Mantém-se vivo monitorando o orquestrador para exibir alertas balão (Windows 10/11) nativos.
    """
    def __init__(self, root_app):
        self.root_app = root_app
        self.icon = None
        self._load_dynamic_assets()

    def _get_asset_path(self, filename):
        """Resolve o asset físico dentro do ambiente explodido do PyInstaller (_MEIPASS)."""
        if getattr(sys, 'frozen', False):
            base_path = pathlib.Path(sys._MEIPASS) / "assets"
        else:
            base_path = pathlib.Path(__file__).resolve().parent.parent.parent / "src" / "assets"
        return str(base_path / filename)

    def _create_state_icon(self, base_img, color):
        """Gera um badge colorido na logomarca customizada para refletir o estado na System Tray."""
        try:
            img = base_img.copy().convert("RGBA")
            from PIL import ImageDraw
            draw = ImageDraw.Draw(img)
            w, h = img.size
            r = int(w * 0.3)
            # Desenha um círculo no canto inferior direito
            draw.ellipse((w - r, h - r, w, h), fill=color, outline="white")
            return img
        except Exception:
            return base_img

    def _load_dynamic_assets(self):
        try:
            # Tenta primeiramente carregar a logomarca nativa injetada na raiz
            logo_path = os.path.normpath(os.path.join(self._get_asset_path(""), "..", "..", "poneglyph-logo.ico"))
            if os.path.exists(logo_path):
                logo_img = Image.open(logo_path)
                self.img_standby = self._create_state_icon(logo_img, "#2ECC71")   # Verde
                self.img_progress = self._create_state_icon(logo_img, "#3B82F6")  # Azul
                self.img_alert = self._create_state_icon(logo_img, "#E74C3C")     # Vermelho
            else:
                self.img_standby = Image.open(self._get_asset_path("standby.ico"))
                self.img_progress = Image.open(self._get_asset_path("progress.ico"))
                self.img_alert = Image.open(self._get_asset_path("alert.ico"))
        except Exception:
            logging.warning("Assets físicos .ico nativos não injetados! Simulando imagens em RAM para evitar quebra.")
            self.img_standby = Image.new('RGB', (64, 64), color='green')
            self.img_progress = Image.new('RGB', (64, 64), color='blue')
            self.img_alert = Image.new('RGB', (64, 64), color='red')

    def setup_tray(self):
        """Injeta a entidade de background."""
        menu = pystray.Menu(
            pystray.MenuItem("Abrir Painel do Capitão", self.show_window, default=True),
            pystray.MenuItem("Desativar Proteção (Sair)", self.exit_app)
        )
        self.icon = pystray.Icon("Poneglyph", self.img_standby, "Poneglyph Backup (Aguardando Comando)", menu=menu)
        threading.Thread(target=self.icon.run, daemon=True, name="TrayDaemon").start()

    def update_state(self, state: str, message: str):
        """Callback acionado pelo Orchestrator. Dispara APIs Win32 via pystray notify."""
        if not self.icon:
            return

        if state == "STANDBY":
            self.icon.icon = self.img_standby
            self.icon.title = "Poneglyph Backup: Em repouso"
            if message:
                self.icon.notify(message, "Processamento Finalizado")
                
        elif state == "PROGRESS":
            self.icon.icon = self.img_progress
            self.icon.title = f"Poneglyph Backup: {message}"
            
        elif state == "ERROR":
            self.icon.icon = self.img_alert
            self.icon.title = "Poneglyph Backup: ATENÇÃO REQUERIDA"
            self.icon.notify(message, "FALHA ESTRUTURAL CRÍTICA!")

    def show_window(self, icon, item):
        """Restaura a UI principal da janela CustomTkinter."""
        self.root_app.deiconify()
        self.root_app.lift()

    def exit_app(self, icon, item):
        """Assassina a thread do ícone com segurança e mata a aplicação."""
        self.icon.stop()
        self.root_app.quit()
