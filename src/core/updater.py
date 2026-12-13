import contextlib
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from typing import NamedTuple, Optional

from src.core.paths import base_dir, is_packaged
from src.core.security import SecurityManager
from src.version import APP_VERSION, GITHUB_RELEASES_URL, GITHUB_REPOSITORY

LATEST_RELEASE_URL = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest"
INSTALLER_NAME = "PoneglyphBackup_Setup.exe"
MAX_INSTALLER_BYTES = 500 * 1024 * 1024
CHECK_INTERVAL = 6 * 3600
RETRY_SAME_VERSION = 24 * 3600


class Release(NamedTuple):
    version: str
    page_url: str
    download_url: str
    sha256: str


def parse_version(text: str) -> Optional[tuple]:
    match = re.match(r"^v?(\d+)\.(\d+)(?:\.(\d+))?$", str(text).strip())
    return tuple(int(n or 0) for n in match.groups()) if match else None


def parse_release(data: dict, current: str = APP_VERSION) -> Optional[Release]:
    """Retorna a versão publicada se for mais nova e tiver um instalador que possa ser conferido."""
    version = parse_version(data.get("tag_name", ""))
    if not version or version <= parse_version(current):
        return None
    asset = next((a for a in data.get("assets", []) if a.get("name") == INSTALLER_NAME), None)
    digest = re.match(r"^sha256:([0-9a-f]{64})$", (asset or {}).get("digest") or "")
    url = (asset or {}).get("browser_download_url", "")
    if not digest or not url.startswith(f"{GITHUB_RELEASES_URL}/download/"):
        logging.warning("A versão %s não tem um instalador que possa ser conferido.", data.get("tag_name"))
        return None
    return Release(".".join(map(str, version)), data.get("html_url") or GITHUB_RELEASES_URL, url, digest.group(1))


class Updater:
    """
    Procura, baixa, confere e instala novas versões.

    shortcut: confia na conta do GitHub do projeto (HTTPS + SHA-256 publicado por ela). Assinar o instalador
    com um certificado quando o projeto tiver um.
    """

    def __init__(self, orchestrator, config_mgr, on_change, on_restart, folder: str = None):
        self.orchestrator = orchestrator
        self.config_mgr = config_mgr
        self.on_change = on_change    # recebe um texto com a situação, para a tela de Ajustes
        self.on_restart = on_restart  # encerra o app para o instalador trocar os arquivos
        self.folder = folder or os.path.join(base_dir(), "updates")
        self.available: Optional[Release] = None
        self._lock = threading.Lock()

    def start_loop(self):
        threading.Thread(target=self._loop, daemon=True, name="UpdateDaemon").start()

    def _loop(self):
        time.sleep(60)
        while True:
            self.run(install=self.config_mgr.get("auto_update", True))
            # Com um backup em andamento, a instalação fica para a próxima volta.
            time.sleep(300 if self.available and self.orchestrator.busy else CHECK_INTERVAL)

    def run(self, install: bool, manual: bool = False):
        """Verifica e, se pedido, instala. Nunca roda duas vezes ao mesmo tempo."""
        if not self._lock.acquire(blocking=False):
            return
        try:
            self.on_change("Procurando atualizações...")
            self.available = self.check()
            if not self.available:
                self.on_change("Você está usando a versão mais recente.")
                return
            self.on_change(f"Versão {self.available.version} disponível.")
            if not install or not is_packaged() or (not manual and self._tried_recently(self.available.version)):
                return
            if self.orchestrator.busy:
                self.on_change(f"A versão {self.available.version} será instalada quando o backup terminar.")
                return
            self.on_change(f"Baixando a versão {self.available.version}...")
            installer = self.download(self.available)
            if not self.orchestrator.run_mutex.acquire(blocking=False):
                self.on_change(f"A versão {self.available.version} será instalada quando o backup terminar.")
                return
            # A trava não é devolvida: nenhum backup pode começar enquanto o app se encerra.
            try:
                self._record_attempt(self.available.version)
                self._launch(installer)
            except BaseException:
                self.orchestrator.run_mutex.release()
                raise
            self.on_restart()
        except Exception as exc:
            logging.exception("Falha na atualização")
            self.on_change(f"Não foi possível atualizar: {exc}")
        finally:
            self._lock.release()

    @staticmethod
    def _open(url: str):
        request = urllib.request.Request(url, headers={"User-Agent": "PoneglyphBackup-Updater"})
        return urllib.request.urlopen(request, timeout=30)

    def check(self) -> Optional[Release]:
        with self._open(LATEST_RELEASE_URL) as response:
            return parse_release(json.loads(response.read(2 * 1024 * 1024).decode("utf-8")))

    def download(self, release: Release) -> str:
        """Baixa para uma pasta só de administradores, para o arquivo não ser trocado depois de conferido."""
        os.makedirs(self.folder, exist_ok=True)
        SecurityManager().apply_ntfs_protection(self.folder)
        path = os.path.join(self.folder, INSTALLER_NAME)
        digest, size = hashlib.sha256(), 0
        try:
            with self._open(release.download_url) as response, open(path, "wb") as out:
                for chunk in iter(lambda: response.read(1024 * 1024), b""):
                    size += len(chunk)
                    if size > MAX_INSTALLER_BYTES:
                        raise ValueError("o instalador é maior que o permitido")
                    digest.update(chunk)
                    out.write(chunk)
            if digest.hexdigest() != release.sha256:
                raise ValueError("o instalador baixado não confere com o publicado e foi descartado")
        except BaseException:
            with contextlib.suppress(OSError):
                os.remove(path)
            raise
        return path

    def _launch(self, installer: str):
        """Instala sem perguntas e reabre o app, mesmo que a instalação falhe: os backups não podem parar."""
        logging.info("Instalando %s", installer)
        command = (
            f'cmd.exe /d /s /c ""{installer}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG="{installer}.log"'
            f' & start "" "{sys.executable}" --minimized"'
        )
        # Sem isto, o app reaberto herdaria o ambiente do PyInstaller deste processo.
        env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
        subprocess.Popen(command, env=env, cwd=os.environ.get("SystemRoot"), creationflags=subprocess.CREATE_NO_WINDOW)

    def _attempt_path(self) -> str:
        return os.path.join(self.folder, "tentativa.json")

    def _record_attempt(self, version: str):
        with open(self._attempt_path(), "w", encoding="utf-8") as fp:
            json.dump({"version": version, "at": time.time()}, fp)

    def _tried_recently(self, version: str) -> bool:
        """Uma instalação que falha não pode reiniciar o app sem parar."""
        try:
            with open(self._attempt_path(), encoding="utf-8") as fp:
                last = json.load(fp)
            return last["version"] == version and time.time() - last["at"] < RETRY_SAME_VERSION
        except (OSError, ValueError, KeyError):
            return False
