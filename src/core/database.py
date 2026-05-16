import sqlite3
import pathlib
import sys
from src.core.security import SecurityManager

class DatabaseManager:
    """
    Gerenciador do banco SQLite Local. Responsável por persistir o histórico
    de auditoria cifrando os dados sensíveis antes de efetuar o salvamento.
    """
    def __init__(self):
        self.security = SecurityManager()
        self.db_path = self._get_db_path()
        self._initialize_db()

    def _get_db_path(self) -> str:
        """
        Retorna o caminho dinâmico para o SQLite respeitando o PyInstaller.
        Blinda o sistema contra Hardcoding de caminhos físicos.
        """
        if getattr(sys, 'frozen', False):
            # Quando empacotado, cria o SQLite do lado de fora do executável (diretório pai)
            # como _MEIPASS é destruído no fim, os logs devem sobreviver fora da bolha.
            base_path = pathlib.Path(sys.executable).parent
        else:
            base_path = pathlib.Path(__file__).resolve().parent.parent.parent
            
        return str(base_path / "poneglyph_audit.db")

    def _initialize_db(self):
        """Provisiona a tabela estrutural de metadados do Painel do Capitão."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                database_name TEXT,
                status TEXT,
                file_size_bytes INTEGER,
                integrity_check TEXT,
                error_message TEXT
            )
        ''')
        conn.commit()
        conn.close()

    def log_event(self, database_name: str, status: str, file_size_bytes: int, integrity_check: str, error_message: str = ""):
        """
        Gatilho transacional: Dados sensíveis (nomes e logs de erro interno do ODBC)
        são OBRIGATORIAMENTE blindados via Fernet antes do INSERT em disco.
        """
        enc_db_name = self.security.encrypt_data(database_name)
        enc_error_msg = self.security.encrypt_data(error_message)

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO audit_logs (database_name, status, file_size_bytes, integrity_check, error_message)
            VALUES (?, ?, ?, ?, ?)
        ''', (enc_db_name, status, file_size_bytes, integrity_check, enc_error_msg))
        conn.commit()
        conn.close()

    def get_logs(self):
        """
        Recupera os registros passados para consumo da UI (CustomTkinter).
        O processo de decifra on-the-fly garante que a visualização seja fluída e protegida.
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, datetime(timestamp, 'localtime'), database_name, status, file_size_bytes, integrity_check, error_message 
            FROM audit_logs ORDER BY timestamp DESC
        ''')
        rows = cursor.fetchall()
        conn.close()

        decrypted_logs = []
        for row in rows:
            decrypted_logs.append({
                "id": row[0],
                "timestamp": row[1],
                "database_name": self.security.decrypt_data(row[2]) if row[2] else "",
                "status": row[3],
                "file_size_bytes": row[4],
                "integrity_check": row[5],
                "error_message": self.security.decrypt_data(row[6]) if row[6] else ""
            })
            
        return decrypted_logs
