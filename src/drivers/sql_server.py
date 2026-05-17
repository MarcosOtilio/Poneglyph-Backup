import pyodbc
import logging
from src.drivers.base import BaseBackupEngine
from src.core.security import SecurityManager

class SQLServerBackupEngine(BaseBackupEngine):
    """
    Driver Concreto em pyodbc (32-bits) especializado no ecossistema MS SQL Server.
    Suporta strings nativas T-SQL, validação de transações lógicas e DBCC CHECKDB.
    """
    def __init__(self, host, port, instance, username, encrypted_password, database, timeout=3600):
        self.host = host
        self.port = port
        self.instance = instance
        self.username = username
        self.database = database
        self.timeout = timeout
        
        # Desofusca a senha atrelada apenas em Runtime
        self.security = SecurityManager()
        self.password = self.security.decrypt_data(encrypted_password)
        
        self.connection = None

    def connect(self):
        """Consome o melhor driver ODBC disponível no Windows (auto-detecção)."""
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
        if self.instance:
            server_str = f"{self.host}\\{self.instance},{self.port}"
        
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
        
        last_error = None
        for driver_name in available:
            connection_string = (
                f"DRIVER={{{driver_name}}};"
                f"SERVER={server_str};"
                f"DATABASE={self.database};"
                f"UID={self.username};"
                f"PWD={self.password}"
            )
            # Drivers 18+ exigem TrustServerCertificate para conexões sem certificado
            if "18" in driver_name:
                connection_string += ";TrustServerCertificate=yes"
            
            try:
                self.connection = pyodbc.connect(connection_string, autocommit=True, timeout=10)
                logging.info(f"Conexão ODBC estabelecida via '{driver_name}' em: {server_str}")
                return
            except pyodbc.Error as e:
                last_error = e
                logging.warning(f"Driver '{driver_name}' falhou: {e}. Tentando próximo...")
                continue
        
        logging.error(f"Todos os drivers ODBC falharam para {server_str}. Último erro: {last_error}")
        raise ConnectionError(
            f"Falha de autenticação ODBC ou servidor Offline.\n"
            f"Driver(s) testado(s): {', '.join(available)}\n"
            f"Detalhe: {last_error}"
        )

    def check_integrity(self) -> bool:
        """Gatilho primário para proteger contra o Backup de Bancos Corrompidos."""
        if not self.connection:
            raise ConnectionError("Falha: Sessão SQL não ativa.")
            
        logging.info(f"Acionando DBCC CHECKDB p/ {self.database}. Aguarde a validação de páginas...")
        cursor = self.connection.cursor()
        
        try:
            # Cláusulas restritivas: Só deve devolver logs se houver falhas de integridade
            query = f"DBCC CHECKDB ('{self.database}') WITH NO_INFOMSGS, ALL_ERRORMSGS"
            cursor.execute(query)
            
            try:
                rows = cursor.fetchall()
            except Exception:
                rows = []
                
            if rows:
                errors = str(rows)
                logging.error(f"CORRUPÇÃO FÍSICA/LÓGICA DETECTADA! Dump Abortado. Detalhes: {errors}")
                raise Exception(f"DBCC relatou falhas: {errors}")
                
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

    def execute_backup(self, destination_path: str) -> str:
        """Geração final do Data Dump."""
        if not self.connection:
            raise ConnectionError("Falha: Sessão SQL não ativa.")
            
        logging.info(f"Gravando dump no disco rígido: '{destination_path}'")
        cursor = self.connection.cursor()
        
        try:
            query = f"BACKUP DATABASE [{self.database}] TO DISK = '{destination_path}' WITH FORMAT, MEDIANAME = 'PoneglyphSQLBackup', NAME = 'Full Backup'"
            cursor.execute(query)
            
            # Trava síncrona obrigatória no driver pyodbc para garantir o fim do progresso físico
            while cursor.nextset():
                pass
                
            logging.info("Transação Transact-SQL concluída e dump encerrado com Sucesso.")
            return destination_path
        except pyodbc.Error as e:
            logging.error(f"Erro fatal na extração do `.bak`: {e}")
            raise Exception(f"Falha T-SQL de dump bloqueada por I/O: {e}")
        finally:
            cursor.close()

    def execute_restore(self, source_path: str):
        """Restauração Física (Replace) do Banco a partir de um Dump .bak."""
        if not self.connection:
            raise ConnectionError("Falha: Sessão SQL não ativa.")
            
        logging.info(f"Iniciando injeção T-SQL a partir de: '{source_path}' para sobrescrever '{self.database}'")
        
        # O banco precisa ser desconectado de outros usuários antes do restore
        cursor = self.connection.cursor()
        try:
            # Alterna pro master para evitar locks e fecha as conexões ativas
            self.connection.autocommit = True
            cursor.execute("USE master")
            cursor.execute(f"ALTER DATABASE [{self.database}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
            
            # Restaura por cima usando REPLACE
            query = f"RESTORE DATABASE [{self.database}] FROM DISK = '{source_path}' WITH REPLACE"
            cursor.execute(query)
            
            while cursor.nextset(): pass
            
            # Retorna pra MULTI_USER
            cursor.execute(f"ALTER DATABASE [{self.database}] SET MULTI_USER")
            logging.info("Transação T-SQL concluída e banco restaurado com sucesso.")
        except pyodbc.Error as e:
            logging.error(f"Erro fatal durante a injeção do Restore: {e}")
            try: cursor.execute(f"ALTER DATABASE [{self.database}] SET MULTI_USER")
            except: pass
            raise Exception(f"Falha ao Restaurar (T-SQL / I-O): {e}")
        finally:
            self.connection.autocommit = False
            cursor.close()

    def disconnect(self):
        """Purga pools e ponteiros ODBC ativos da sessão."""
        if self.connection:
            self.connection.close()
            self.connection = None
            logging.info("Sessão SQL purgada e finalizada.")
