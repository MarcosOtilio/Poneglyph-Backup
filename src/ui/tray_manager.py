import ctypes
import logging
import os
import threading

import pystray
from PIL import Image, ImageDraw

from src.core.paths import assets_dir

SHOW_EVENT = "Local\\PoneglyphBackupShowWindow"
INFINITE = 0xFFFFFFFF

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateEventW.restype = ctypes.c_void_p
_kernel32.SetEvent.argtypes = [ctypes.c_void_p]
_kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]


def request_show_window():
    """Pede à instância já aberta que mostre a janela."""
    _kernel32.SetEvent(_kernel32.CreateEventW(None, False, False, SHOW_EVENT))


def watch_show_requests(callback):
    event = _kernel32.CreateEventW(None, False, False, SHOW_EVENT)

    def wait():
        while _kernel32.WaitForSingleObject(event, INFINITE) == 0:
            callback()

    threading.Thread(target=wait, daemon=True, name="ShowWindowWatcher").start()


class TrayManager:
    """Ícone ao lado do relógio: mostra a situação e avisa quando algo termina."""
    COLORS = {"STANDBY": "#2E9E63", "PROGRESS": "#3B82F6", "WARNING": "#D9930D", "ERROR": "#D0392E"}
    # Sucesso não gera aviso: com backups de hora em hora, os avisos importantes passariam despercebidos.
    TITLES = {"WARNING": "Terminou com ressalvas", "ERROR": "Algo precisa de atenção"}

    def __init__(self, on_open, on_exit):
        logo = Image.open(os.path.join(assets_dir(), "poneglyph-logo.ico")).convert("RGBA").resize((64, 64))
        self.images = {state: self._badge(logo, color) for state, color in self.COLORS.items()}
        self.icon = pystray.Icon(
            "Poneglyph", self.images["STANDBY"], "Poneglyph Backup",
            menu=pystray.Menu(
                pystray.MenuItem("Abrir", lambda: on_open(), default=True),
                pystray.MenuItem("Sair (para os backups agendados)", lambda: on_exit()),
            ),
        )

    @staticmethod
    def _badge(logo, color):
        image = logo.copy()
        ImageDraw.Draw(image).ellipse((40, 40, 63, 63), fill=color, outline="white", width=2)
        return image

    def start(self):
        threading.Thread(target=self.icon.run, daemon=True, name="TrayDaemon").start()

    def notify(self, message: str, title: str = "Poneglyph Backup"):
        try:
            self.icon.notify(message[:250], title)
        except Exception as exc:
            logging.warning("Aviso do Windows não exibido: %s", exc)

    def update_state(self, state: str, message: str):
        self.icon.icon = self.images[state]
        self.icon.title = f"Poneglyph Backup: {message}"[:120]
        if state in self.TITLES:
            self.notify(message, self.TITLES[state])

    def stop(self):
        self.icon.stop()
