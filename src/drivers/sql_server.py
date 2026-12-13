import logging
import ntpath
import os

import pyodbc

from src.core.paths import db_package_name
from src.drivers.base import BaseBackupEngine
from src.core.security import SecurityManager


def quote_name(name: str) -> str:
    return "[" + name.replace("]", "]]") + "]"


def quote_text(text: str) -> str:
    return "N'" + text.replace("'", "''") + "'"


def _odbc_value(value: str) -> str:
    return "{" + str(value).replace("}", "}}") + "}"


class SQLServerBackupEngine(BaseBackupEngine):
    """Backup e restauração nativos do SQL Server via ODBC."""

    def __init__(self, host, port, instance, username, encrypted_password, database):
        self.host = host
        self.port = port
        self.instance = instance
        self.username = username
        self.database = database
        
        # Desofusca a senha atrelada apenas em Runtime
        self.security = SecurityManager()
        self.password = self.security.decrypt_data(encrypted_password)
        
        self.connection = None

    def connect(self):
        self._connect(self.database)

    def connect_for_restore(self):
        self._connect("master")

    def database_exists(self) -> bool:
        cursor = self.connection.cursor()
        try:
            return cursor.execute("SELECT DB_ID(?)", self.database).fetchone()[0] is not None
        finally:
            cursor.close()

    def _connect(self, database: str):
        """Conecta com o melhor driver ODBC instalado."""
        # 1. Pre-flight rápido via Socket TCP (evita loops longos de timeouts cumulativos de ODBC)
        if not self.instance:
            import socket
            try:
                s = socket.create_connection((self.host, int(self.port or 1433)), timeout=2.0)
                s.close()
            except Exception as e:
                logging.error(f"SQLServerBackupEngine: Socket pre-flight falhou para {self.host}:{self.port} - {e}")
                raise ConnectionError(
                    f"Não foi possível estabelecer contato com o SQL Server em '{self.host}:{self.port or 1433}'.\n"
                    "Causa comum: O SQL Server não está aceitando conexões TCP/IP nesta porta.\n\n"
                    "Por favor, verifique:\n"
                    "1. Se o serviço do SQL Server está rodando.\n"
                    "2. Se o protocolo TCP/IP está HABILITADO no SQL Server Configuration Manager.\n"
                    "3. Se a porta TCP 1433 está liberada no Firewall do Windows.\n"
                    f"Detalhe técnico: {e}"
                )

        server_str = f"{self.host},{self.port}"
        servers = [server_str]
        if self.instance:
            servers = [f"{self.host}\\{self.instance},{self.port}"]
            if int(self.port or 1433) == 1433:
                # Com porta, o driver ignora o nome da instância, que normalmente usa outra porta.
                servers.insert(0, f"{self.host}\\{self.instance}")
        login = "Trusted_Connection=yes"
        if self.username:
            login = f"UID={_odbc_value(self.username)};PWD={_odbc_value(self.password)}"
        
        # Ordem de preferência: moderno → legado
        driver_candidates = [
            "ODBC Driver 18 for SQL Server",
            "ODBC Driver 17 for SQL Server",
            "ODBC Driver 13 for SQL Server",
            "SQL Server Native Client 11.0",
            "SQL Server",
        ]
        
        # Filtra apenas os drivers realmente instalados no sistema
        installed_drivers = pyodbc.drivers()
        available = [d for d in driver_candidates if d in installed_drivers]
        
        if not available:
            raise ConnectionError(
                "Nenhum driver ODBC do SQL Server encontrado nesta máquina.\n"
                f"Drivers instalados: {installed_drivers}\n"
                "Instale o 'ODBC Driver 17 for SQL Server' (32-bits) em:\n"
                "https://learn.microsoft.com/pt-br/sql/connect/odbc/download-odbc-driver-for-sql-server"
            )
        
        first_error = None
        for server_str, driver_name in [(s, d) for s in servers for d in available]:
            connection_string = (
                f"DRIVER={{{driver_name}}};"
                f"SERVER={server_str};"
                f"DATABASE={_odbc_value(database)};"
                f"{login}"
            )
            # Drivers 18+ exigem TrustServerCertificate para conexões sem certificado
            if "18" in driver_name:
                connection_string += ";TrustServerCertificate=yes"
            
            try:
                self.connection = pyodbc.connect(connection_string, autocommit=True, timeout=10)
                logging.info(f"Conexão ODBC estabelecida via '{driver_name}' em: {server_str}")
                return
            except pyodbc.Error as e:
                first_error = first_error or e  # o driver mais novo dá o motivo mais claro
                logging.warning(f"Driver '{driver_name}' falhou: {e}. Tentando próximo...")
                continue
        
        logging.error(f"Todos os drivers ODBC falharam para {server_str}. Motivo: {first_error}")
        raise ConnectionError(
            f"Falha de autenticação ODBC ou servidor Offline.\n"
            f"Driver(s) testado(s): {', '.join(available)}\n"
            f"Detalhe: {first_error}"
        )

    def check_integrity(self) -> bool:
        """Gatilho primário para proteger contra o Backup de Bancos Corrompidos."""
        if not self.connection:
            raise ConnectionError("Falha: Sessão SQL não ativa.")
            
        logging.info(f"Acionando DBCC CHECKDB p/ {self.database}. Aguarde a validação de páginas...")
        cursor = self.connection.cursor()
        
        try:
            # Cláusulas restritivas: Só deve devolver logs se houver falhas de integridade
            query = f"DBCC CHECKDB ({quote_text(self.database)}) WITH NO_INFOMSGS, ALL_ERRORMSGS"
            cursor.execute(query)
            
            try:
                rows = cursor.fetchall()
            except Exception:
                rows = []
                
            if rows:
                errors = str(rows)
                logging.error(f"CORRUPÇÃO FÍSICA/LÓGICA DETECTADA! Dump Abortado. Detalhes: {errors}")
                raise Exception(f"DBCC relatou falhas: {errors}")

            # Erros relatados depois do primeiro resultado só aparecem ao percorrer os demais.
            while cursor.nextset():
                pass
                
            logging.info("Tabelas Íntegras: Certificação DBCC CHECKDB concluída sem falhas.")
            return True
            
        except pyodbc.Error as e:
            logging.error(f"Exception crítica em ambiente relacional: {e}")
            raise Exception(f"Erro ODBC durante DBCC CHECKDB: {e}")
        finally:
            cursor.close()

    def get_databases(self) -> list:
        """Busca a lista de bancos de dados do servidor, ignorando os nativos do sistema (master, tempdb, etc)."""
        if not self.connection:
            raise ConnectionError("Falha: Sessão SQL não ativa.")
            
        logging.info("Auto-Discovery: Escaneando bases de dados de usuário disponíveis...")
        cursor = self.connection.cursor()
        try:
            # database_id > 4 garante exclusão segura de master, tempdb, model, msdb
            cursor.execute("SELECT name FROM sys.databases WHERE database_id > 4 ORDER BY name")
            rows = cursor.fetchall()
            return [row[0] for row in rows]
        except pyodbc.Error as e:
            logging.error(f"Falha de listagem de metadados sys.databases: {e}")
            raise Exception(f"Permissão negada ou banco master inacessível. Erro: {e}")
        finally:
            cursor.close()

    @staticmethod
    def _run(cursor, query: str):
        """O BACKUP/RESTORE só termina, e só relata erros, depois de percorrer todos os resultados."""
        cursor.execute(query)
        while cursor.nextset():
            pass

    def execute_backup(self, destination_path: str) -> str:
        if not self.connection:
            raise ConnectionError("Falha: Sessão SQL não ativa.")

        disk = quote_text(destination_path)
        cursor = self.connection.cursor()
        try:
            self._run(
                cursor,
                f"BACKUP DATABASE {quote_name(self.database)} TO DISK = {disk} "
                "WITH FORMAT, CHECKSUM, MEDIANAME = 'PoneglyphSQLBackup', NAME = 'Full Backup'",
            )
            try:
                self._run(cursor, f"RESTORE VERIFYONLY FROM DISK = {disk} WITH CHECKSUM")
            except pyodbc.Error as e:
                # Erro 262: a conta só tem permissão de backup. O dump já foi gravado com CHECKSUM.
                if "(262)" not in str(e):
                    raise
                logging.warning("A conta do SQL Server não tem permissão para conferir o dump: %s", e)
        except pyodbc.Error as e:
            raise Exception(
                f"O SQL Server não conseguiu gravar o backup de '{self.database}'. Se o erro for de acesso negado, "
                f"dê permissão de gravação à conta do serviço do SQL Server em {os.path.dirname(destination_path)}. "
                f"Detalhe: {e}"
            )
        finally:
            cursor.close()
        if not os.path.exists(destination_path):
            raise Exception(
                "O SQL Server gravou o dump em outro computador. "
                "O Poneglyph precisa rodar na mesma máquina do SQL Server."
            )
        return destination_path

    def _move_clauses(self, cursor, disk: str) -> str:
        """Banco novo no servidor: coloca os arquivos nas pastas padrão desta instância."""
        cursor.execute(
            "SELECT CAST(SERVERPROPERTY('InstanceDefaultDataPath') AS nvarchar(512)), "
            "CAST(SERVERPROPERTY('InstanceDefaultLogPath') AS nvarchar(512))"
        )
        data_dir, log_dir = cursor.fetchone()
        if not data_dir:  # SQL Server 2008 R2 ou anterior: usa os caminhos originais
            return ""
        cursor.execute(f"RESTORE FILELISTONLY FROM DISK = {disk}")
        clauses = ""
        for i, row in enumerate(cursor.fetchall()):
            logical, physical, kind = row[0], row[1], row[2]
            # Nome próprio: os arquivos do banco original podem estar na mesma pasta.
            filename = f"{db_package_name(self.database)}_{i}{ntpath.splitext(physical)[1]}"
            clauses += f", MOVE {quote_text(logical)} TO {quote_text(ntpath.join(log_dir if kind == 'L' else data_dir, filename))}"
        return clauses

    def execute_restore(self, source_path: str):
        """Substitui o banco pelo dump. Se o banco não existir no servidor, ele é criado."""
        if not self.connection:
            raise ConnectionError("Falha: Sessão SQL não ativa.")

        name, disk = quote_name(self.database), quote_text(source_path)
        cursor = self.connection.cursor()
        try:
            # Confere o dump antes de derrubar as conexões do banco em uso.
            self._run(cursor, f"RESTORE VERIFYONLY FROM DISK = {disk}")
            if not self.database_exists():
                # Sem REPLACE: se os arquivos já forem de outro banco, o SQL Server recusa.
                move = self._move_clauses(cursor, disk)
                self._run(cursor, f"RESTORE DATABASE {name} FROM DISK = {disk} WITH RECOVERY{move}")
                return
            self._run(cursor, f"ALTER DATABASE {name} SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
            try:
                self._run(cursor, f"RESTORE DATABASE {name} FROM DISK = {disk} WITH REPLACE")
            finally:
                try:
                    self._run(cursor, f"ALTER DATABASE {name} SET MULTI_USER")
                except pyodbc.Error as e:
                    logging.error("Não foi possível liberar o acesso ao banco %s: %s", self.database, e)
        except pyodbc.Error as e:
            raise Exception(f"O SQL Server não conseguiu restaurar '{self.database}'. Detalhe: {e}")
        finally:
            cursor.close()

    def disconnect(self):
        """Purga pools e ponteiros ODBC ativos da sessão."""
        if self.connection:
            self.connection.close()
            self.connection = None
            logging.info("Sessão SQL purgada e finalizada.")
