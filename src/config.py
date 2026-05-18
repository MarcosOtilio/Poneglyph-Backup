import json
import os
import pathlib
import sys
import logging
from src.core.security import SecurityManager

class ConfigManager:
    """Controlador de I/O das configurações do usuário."""
    def __init__(self):
        self.security = SecurityManager()
        self.config_path = self._get_config_path()
        
        # Padrão base da V2 com suporte a Múltiplas Conexões independentes
        self.default_config = {
            "theme": "Light",
            "start_with_windows": True,
            "start_minimized": False,
            "destinations": ["C:\\Backups\\Poneglyph"],
            "connections": [
                {
                    "name": "Banco_Producao_Local",
                    "host": "localhost",
                    "port": 1433,
                    "instance": "",
                    "username": "sa",
                    "password": "",
                    "database": "MasterDB",
                    "timeout": 3600,
                    "require_dbcc": True,
                    "retention_type": "QUANTITY",
                    "gfs_daily": 7,
                    "gfs_weekly": 4,
                    "gfs_monthly": 12,
                    "retention_age_days": 15,
                    "retention_quantity": 10,
                    "schedules": ["23:00"]
                }
            ]
        }
        self.current_config = self.load_config()

    def _get_config_path(self):
        if getattr(sys, 'frozen', False):
            base_path = pathlib.Path(sys.executable).parent
        else:
            base_path = pathlib.Path(__file__).resolve().parent.parent.parent
        return str(base_path / "config.json")

    def load_config(self) -> dict:
        if not os.path.exists(self.config_path):
            self.save_config(self.default_config)
            return self.default_config.copy()
            
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                
                # Auto-Migration da V1 (Global) para V2 (Multi-Connections)
                if "connections" not in data:
                    conn_data = {
                        "name": "Conexão Migrada",
                        "host": data.get("host", "localhost"),
                        "port": data.get("port", 1433),
                        "instance": data.get("instance", ""),
                        "username": data.get("username", "sa"),
                        "password": data.get("password", ""),
                        "database": data.get("database", "MasterDB"),
                        "timeout": data.get("timeout", 3600),
                        "require_dbcc": data.get("require_dbcc", True),
                        "retention_type": data.get("retention_type", "QUANTITY"),
                        "gfs_daily": data.get("gfs_daily", 7),
                        "gfs_weekly": data.get("gfs_weekly", 4),
                        "gfs_monthly": data.get("gfs_monthly", 12),
                        "retention_age_days": data.get("retention_age_days", 15),
                        "retention_quantity": data.get("retention_quantity", 10),
                        "schedules": data.get("schedules", ["23:00"])
                    }
                    data = {"theme": data.get("theme", "Light"), "connections": [conn_data]}
                    self.save_config(data)
                    
                if "destinations" not in data:
                    first_conn = data.get("connections", [{}])[0]
                    data["destinations"] = first_conn.get("destinations", ["C:\\Backups\\Poneglyph"])
                    self.save_config(data)

                return data
        except Exception as e:
            logging.error(f"Arquivo config.json ilegível ou corrompido: {e}")
            return self.default_config.copy()

    def save_config(self, config_data: dict):
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(config_data, f, indent=4)
            self.current_config = config_data
            logging.info("Configurações Json salvas no disco com sucesso.")
            self._apply_windows_startup()
        except Exception as e:
            logging.error(f"Falha destrutiva ao gravar configurações: {e}")

    def _apply_windows_startup(self):
        try:
            import winreg
            key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
            app_name = "PoneglyphBackup"
            
            # Quando estiver rodando como .exe
            if getattr(sys, 'frozen', False):
                exe_path = sys.executable
            else:
                # No ambiente de desenvolvimento, evitamos registrar o python script
                return

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_ALL_ACCESS) as key:
                if self.current_config.get("start_with_windows", False):
                    winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, f'"{exe_path}"')
                else:
                    try:
                        winreg.DeleteValue(key, app_name)
                    except FileNotFoundError:
                        pass
        except Exception as e:
            logging.error(f"Erro ao configurar Iniciar com o Windows: {e}")

    def get(self, key, default=None):
        return self.current_config.get(key, default)
