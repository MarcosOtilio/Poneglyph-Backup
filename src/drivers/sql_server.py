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
        """Consome o driver ativo ODBC do Windows."""
        server_str = f"{self.host},{self.port}"
        if self.instance:
            server_str = f"{self.host}\\{self.instance},{self.port}"
            
        connection_string = (
            "DRIVER={SQL Server};"
            f"SERVER={server_str};"
            f"DATABASE={self.database};"
            f"UID={self.username};"
            f"PWD={self.password}"
        )
        
        try:
            # Autocommit obrigatório para emitir dumps físicos / DBCC diretos
            # Timeout estendido (Padrão 3600s) previne timeout de query em DBCC CHECKDB pesado
            self.connection = pyodbc.connect(connection_string, autocommit=True, timeout=self.timeout)
            logging.info(f"Conexão ODBC estabelecida em: {server_str} com Timeout de {self.timeout}s.")
        except pyodbc.Error as e:
            logging.error(f"Bloqueio na autenticação T-SQL: {e}")
            raise ConnectionError("Falha de autenticação ODBC com o SQL Server alvo.")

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
            raise Exception("Falha T-SQL de dump bloqueada por I/O.")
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
