import os
import subprocess
import pymongo
from typing import List
from src.drivers.base import BaseBackupEngine
from src.core.security import SecurityManager

class MongoBackupEngine(BaseBackupEngine):
    def __init__(self, host: str, port: int, username: str, encrypted_password: str, database: str, timeout: int = 3600):
        self.host = host
        self.port = int(port) if port else 27017
        self.username = username
        self.encrypted_password = encrypted_password
        self.database = database
        self.timeout = timeout
        self.security = SecurityManager()
        self.client = None
        self.password = ""
        self.is_legacy_server = False

    def connect(self):
        if self.encrypted_password and not self.password:
            self.password = self.security.decrypt_data(self.encrypted_password)
            
        uri = f"mongodb://{self.host}:{self.port}/"
        if self.username and self.password:
            from urllib.parse import quote_plus
            user = quote_plus(self.username)
            pwd = quote_plus(self.password)
            uri = f"mongodb://{user}:{pwd}@{self.host}:{self.port}/"
            
        # Timeouts agressivos para handshake/discovery, sem socketTimeoutMS global
        # (socketTimeoutMS mata operações legítimas longas como validate em bancos grandes)
        self.client = pymongo.MongoClient(
            uri,
            serverSelectionTimeoutMS=10000,
            connectTimeoutMS=10000
        )
        # Forçar conexão para validar se está online e descobrir versão
        try:
            info = self.client.server_info()
        except Exception as conn_err:
            self.client.close()
            self.client = None
            raise Exception(
                f"MongoDB inacessível em {self.host}:{self.port}. "
                f"Tipo do erro: {type(conn_err).__name__}. "
                f"Detalhe: {str(conn_err)}"
            )
        version_str = info.get("version", "4.0")
        major_version = int(version_str.split(".")[0]) if "." in version_str else 4
        
        # MongoDB 3.6 ou inferior usa as ferramentas legacy
        if major_version <= 3:
            self.is_legacy_server = True
        else:
            self.is_legacy_server = False

    def check_integrity(self) -> bool:
        if not self.client:
            raise Exception("Motor MongoDB não conectado.")
            
        db = self.client[self.database]
        warnings = []
        try:
            # dbStats é leve e garante que o banco está respondendo
            stats = db.command("dbStats", maxTimeMS=30000)
            if stats.get("ok") != 1.0:
                raise Exception("A integridade do banco MongoDB relatou falha no dbStats.")
                
            # Validate por coleção com timeout individual e degradação graciosa
            collections = db.list_collection_names()
            for coll in collections:
                try:
                    res = db.command("validate", coll, maxTimeMS=60000)
                    if not res.get("valid"):
                        raise Exception(f"Coleção {coll} está corrompida no MongoDB!")
                except pymongo.errors.ExecutionTimeout:
                    warnings.append(coll)
                except pymongo.errors.NetworkTimeout:
                    warnings.append(coll)
                    
            if warnings:
                import logging
                logging.warning(f"[MongoDB] Validate excedeu timeout em {len(warnings)} coleção(ões): {', '.join(warnings)}. O backup prosseguirá normalmente.")
            return True
        except pymongo.errors.ExecutionTimeout as te:
            raise Exception(f"Validação de Integridade MongoDB excedeu o tempo limite no dbStats: {te}")
        except pymongo.errors.NetworkTimeout as nte:
            raise Exception(f"Validação de Integridade MongoDB perdeu conexão com o servidor: {nte}")
        except Exception as e:
            raise Exception(f"Validação de Integridade MongoDB Falhou: {e}")

    def _get_tool_path(self, tool_name: str) -> str:
        """Busca o executável embutido na pasta assets/tools ou cai para o PATH do sistema."""
        import sys
        import pathlib
        if getattr(sys, 'frozen', False):
            base_path = pathlib.Path(sys._MEIPASS) / "assets" / "tools"
        else:
            base_path = pathlib.Path(__file__).resolve().parent.parent / "assets" / "tools"
            
        # Se for servidor legado, tenta primeiro usar o sufixo _legacy
        if self.is_legacy_server:
            legacy_path = base_path / f"{tool_name}_legacy.exe"
            if legacy_path.exists():
                return str(legacy_path)
                
        exe_path = base_path / f"{tool_name}.exe"
        if exe_path.exists():
            return str(exe_path)
        return tool_name  # Fallback para resolver via variável de ambiente (PATH)

    def execute_backup(self, destination_path: str) -> str:
        # Usa mongodump embutido gerando um arquivo único (archive)
        mongodump_exe = self._get_tool_path("mongodump")
        cmd = [mongodump_exe, "--host", self.host, "--port", str(self.port), "--db", self.database, f"--archive={destination_path}"]
        if self.username and self.password:
            cmd.extend(["--username", self.username, "--password", self.password, "--authenticationDatabase", "admin"])
            
        # Oculta janela do cmd no Windows
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        
        result = subprocess.run(cmd, capture_output=True, text=True, startupinfo=startupinfo)
        
        if result.returncode != 0:
            raise Exception(f"Falha ao executar mongodump: {result.stderr}")
            
        if not os.path.exists(destination_path):
            raise Exception("mongodump executou com sucesso mas o arquivo de archive não foi gerado.")
            
        return destination_path
        
    def execute_restore(self, source_path: str):
        mongorestore_exe = self._get_tool_path("mongorestore")
        cmd = [mongorestore_exe, "--host", self.host, "--port", str(self.port), f"--archive={source_path}", "--drop"]
        if self.username and self.password:
            cmd.extend(["--username", self.username, "--password", self.password, "--authenticationDatabase", "admin"])
            
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        
        result = subprocess.run(cmd, capture_output=True, text=True, startupinfo=startupinfo)
        
        if result.returncode != 0:
            raise Exception(f"Falha ao executar mongorestore: {result.stderr}")

    def get_databases(self) -> List[str]:
        if not self.client:
            raise Exception("Motor MongoDB não conectado.")
        dbs = self.client.list_database_names()
        # Filtrar bancos nativos
        return [db for db in dbs if db not in ["admin", "config", "local"]]

    def disconnect(self):
        if self.client:
            self.client.close()
            self.client = None
