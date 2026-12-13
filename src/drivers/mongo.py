import logging
import os
import re
import subprocess

import pymongo

from typing import List
from src.drivers.base import BaseBackupEngine
from src.core.paths import assets_dir
from src.core.security import SecurityManager

# shortcut: limite fixo para uma ferramenta travada não bloquear a fila; aumentar se um banco levar mais que isso.
TOOL_TIMEOUT = 12 * 3600


class MongoBackupEngine(BaseBackupEngine):
    def __init__(self, host: str, port: int, username: str, encrypted_password: str, database: str):
        self.host = host
        self.port = int(port) if port else 27017
        self.username = username
        self.encrypted_password = encrypted_password
        self.database = database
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
        # O mongodump atual exige MongoDB 4.2; os anteriores usam a versão legada.
        self.is_legacy_server = tuple(info.get("versionArray", [4, 2])[:2]) < (4, 2)

    def connect_for_restore(self):
        self.connect()

    def database_exists(self) -> bool:
        return self.database in self.client.list_database_names()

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
                logging.warning(f"[MongoDB] Validate excedeu timeout em {len(warnings)} coleção(ões): {', '.join(warnings)}. O backup prosseguirá normalmente.")
            return True
        except pymongo.errors.ExecutionTimeout as te:
            raise Exception(f"Validação de Integridade MongoDB excedeu o tempo limite no dbStats: {te}")
        except pymongo.errors.NetworkTimeout as nte:
            raise Exception(f"Validação de Integridade MongoDB perdeu conexão com o servidor: {nte}")
        except Exception as e:
            raise Exception(f"Validação de Integridade MongoDB Falhou: {e}")

    def _get_tool_path(self, tool_name: str) -> str:
        """Ferramenta embutida no app ou, na falta dela, a do PATH."""
        for suffix in ["_legacy", ""] if self.is_legacy_server else [""]:
            path = os.path.join(assets_dir(), "tools", f"{tool_name}{suffix}.exe")
            if os.path.exists(path):
                return path
        return tool_name

    def _run_tool(self, tool_name: str, *args) -> str:
        cmd = [self._get_tool_path(tool_name), "--host", self.host, "--port", str(self.port), *args]
        password = ""
        if self.username and self.password:
            # A senha vai pela entrada padrão: na linha de comando ela ficaria visível na lista de processos.
            cmd += ["--username", self.username, "--authenticationDatabase", "admin"]
            password = self.password + "\n"
        result = subprocess.run(
            cmd, input=password, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
            timeout=TOOL_TIMEOUT, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode != 0:
            raise Exception(f"{tool_name} falhou: {result.stderr.strip()[-2000:]}")
        return result.stderr

    def execute_backup(self, destination_path: str) -> str:
        self._run_tool("mongodump", "--db", self.database, f"--archive={destination_path}")
        if not os.path.exists(destination_path) or not os.path.getsize(destination_path):
            raise Exception("O mongodump terminou sem gerar o arquivo de backup.")
        return destination_path

    def execute_restore(self, source_path: str):
        # --nsInclude impede que o dump grave em outro banco além do escolhido.
        output = self._run_tool("mongorestore", f"--nsInclude={self.database}.*", f"--archive={source_path}", "--drop")
        # O mongorestore termina com código 0 mesmo quando nada foi restaurado ou parte dos documentos falhou.
        if "finished restoring" not in output:
            raise Exception(f"Nenhum dado foi restaurado: o backup não contém o banco '{self.database}'.")
        failed = re.search(r"\b([1-9]\d*) document\(s\) failed to restore", output)
        if failed:
            raise Exception(f"{failed.group(1)} documento(s) não foram restaurados. {output.strip()[-1500:]}")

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
