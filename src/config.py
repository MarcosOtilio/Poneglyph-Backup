import copy
import json
import logging
import os
import shutil
from datetime import datetime

from src.core.paths import base_dir, db_package_name, file_package_name
from src.core.scheduler import RETENTION_TYPES
from src.core.security import SecurityManager
from src.storage.package import PRESETS

DEFAULT_CONFIG = {
    "theme": "System",
    "start_with_windows": True,
    "start_minimized": True,
    "auto_update": True,
    # A limpeza automática só começa depois que o usuário vê a lista do que ela vai apagar.
    "purge_confirmed": False,
    "connections": [],
}

DEFAULT_PROFILE = {
    "name": "",
    "db_backup_enabled": False,
    "engine": "SQL Server",
    "host": "localhost",
    "port": 1433,
    "instance": "",
    "username": "",
    "password": "",
    "database": "",
    "require_dbcc": True,
    "destinations": [],
    "schedules": [],
    "retention_type": "Quantidade",
    "retention_quantity": 10,
    "retention_age_days": 15,
    "gfs_daily": 7,
    "gfs_weekly": 4,
    "gfs_monthly": 12,
    "compression": {"preset": "rapida", "threads": "auto"},
    "file_backup": {
        "enabled": False,
        "sources": [],
        "destinations": [],
        "incremental_schedules": [],
        "full_schedules": {},
        "retention_full_qty": 5,
    },
}


def same_package_name(a: str, b: str) -> bool:
    """Dois perfis não podem gerar arquivos com o mesmo nome: a limpeza de um apagaria os do outro."""
    return (
        db_package_name(a).lower() == db_package_name(b).lower()
        or file_package_name(a).lower() == file_package_name(b).lower()
    )


def unique_name(name: str, existing: list) -> str:
    candidate, n = name, 2
    while any(same_package_name(candidate, other) for other in existing):
        candidate, n = f"{name} {n}", n + 1
    return candidate


class ConfigManager:
    """Lê e grava o config.json."""

    def __init__(self):
        self.security = SecurityManager()
        self.config_path = self._get_config_path()
        self._startup_applied = None
        self._mtime = None
        self.current_config = self.load_config()

    def _get_config_path(self):
        return os.path.join(base_dir(), "config.json")

    def load_config(self) -> dict:
        if not os.path.exists(self.config_path):
            # Instalação nova não tem backups acumulados para conferir.
            data = dict(copy.deepcopy(DEFAULT_CONFIG), purge_confirmed=True)
            self.save_config(data)
            return data

        for path in (self.config_path, self.config_path + ".bak"):
            try:
                with open(path, encoding="utf-8") as fp:
                    data = json.load(fp)
                if not isinstance(data, dict):
                    raise ValueError("formato inesperado")
            except (OSError, ValueError) as exc:
                logging.error("Configuração ilegível em %s: %s", path, exc)
                continue
            self._mtime = os.path.getmtime(self.config_path)
            return self._migrate(data)

        broken = f"{self.config_path}.corrompido-{datetime.now():%Y%m%d_%H%M%S}"
        shutil.copyfile(self.config_path, broken)
        logging.error("Nenhuma configuração pôde ser lida. Cópia guardada em %s", broken)
        return copy.deepcopy(DEFAULT_CONFIG)

    @staticmethod
    def _migrate(data: dict) -> dict:
        """Completa configurações de versões antigas."""
        if "connections" not in data:  # versão 1: uma única conexão na raiz
            profile = {k: v for k, v in data.items() if k in DEFAULT_PROFILE}
            profile.setdefault("destinations", ["C:\\Backups\\Poneglyph"])
            data = {k: v for k, v in data.items() if k in DEFAULT_CONFIG}
            data["connections"] = [dict(profile, name="Conexão Migrada")]
        for key, value in DEFAULT_CONFIG.items():
            data.setdefault(key, copy.deepcopy(value))
        names = []
        for i, conn in enumerate(data["connections"]):
            conn["name"] = unique_name(conn.get("name") or f"Perfil {i + 1}", names)
            names.append(conn["name"])
            if "compression" not in conn:
                conn["compression"] = {"preset": ConfigManager._old_preset(conn), "threads": "auto"}
            if isinstance(conn.get("file_backup"), dict):
                conn["file_backup"].pop("compression_level", None)
            kind = conn.get("retention_type", "Quantidade")
            conn["retention_type"] = RETENTION_TYPES.get(kind, kind)
        return data

    @staticmethod
    def _old_preset(conn: dict) -> str:
        """Até a 3.0 os bancos usavam o nível 3 e as pastas o 15: mantém o de quem só copia pastas."""
        files = conn.get("file_backup") or {}
        only_files = not conn.get("db_backup_enabled", True) and files.get("enabled", True) and files.get("sources")
        if not only_files:
            return "rapida"
        level = files.get("compression_level", 15)
        return min(PRESETS, key=lambda name: abs(PRESETS[name] - level))

    def reload_if_changed(self) -> bool:
        """Aplica mudanças feitas pela linha de comando enquanto o app está aberto."""
        try:
            changed = os.path.getmtime(self.config_path) != self._mtime
        except OSError:
            return False
        if changed:
            self.current_config = self.load_config()
        return changed

    def save_config(self, config_data: dict) -> bool:
        """Grava por inteiro ou não grava: uma queda de energia não pode deixar o arquivo pela metade."""
        partial = self.config_path + ".tmp"
        try:
            with open(partial, "w", encoding="utf-8") as fp:
                json.dump(config_data, fp, indent=4, ensure_ascii=False)
                fp.flush()
                os.fsync(fp.fileno())
            if os.path.exists(self.config_path):
                shutil.copyfile(self.config_path, self.config_path + ".bak")
            os.replace(partial, self.config_path)
            self._mtime = os.path.getmtime(self.config_path)
        except OSError as exc:
            logging.error("Não foi possível gravar a configuração: %s", exc)
            return False
        self.current_config = config_data
        self._apply_windows_startup()
        return True

    def import_profiles(self, data) -> list:
        """Acrescenta perfis exportados (um perfil, uma lista ou um config.json). Retorna os nomes."""
        if isinstance(data, dict):
            profiles = data["connections"] if "connections" in data else [data]
        else:
            profiles = data
        if not isinstance(profiles, list) or not all(isinstance(p, dict) and p.get("name") for p in profiles):
            raise ValueError("O arquivo não contém perfis do Poneglyph.")

        config = copy.deepcopy(self.current_config)
        names = [c["name"] for c in config["connections"]]
        imported = []
        for source in profiles:
            profile = copy.deepcopy(source)
            plain = profile.pop("_plaintext_password", "")
            if plain:
                profile["password"] = self.security.encrypt_data(plain)
            elif profile.get("password"):
                try:
                    self.security.decrypt_data(profile["password"])
                except ValueError:
                    profile["password"] = ""  # cifrada em outro computador
            profile["name"] = unique_name(str(profile["name"]), names)
            profile.pop("previous_names", None)
            names.append(profile["name"])
            imported.append(profile["name"])
            config["connections"].append(profile)
        if not self.save_config(self._migrate(config)):
            raise OSError("Não foi possível gravar a configuração.")
        return imported

    def _apply_windows_startup(self):
        wanted = (self.get("start_with_windows", True), self.get("start_minimized", True))
        if wanted == self._startup_applied:
            return
        try:
            from src.core.startup import StartupManager

            StartupManager().sync_startup(enabled=wanted[0], start_minimized=wanted[1])
            self._startup_applied = wanted
        except Exception as exc:
            logging.error("Erro ao configurar o início com o Windows: %s", exc)

    def get(self, key, default=None):
        return self.current_config.get(key, default)
