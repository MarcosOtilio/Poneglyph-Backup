import os
import sqlite3

from src.core.paths import base_dir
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
        return os.path.join(base_dir(), "poneglyph_audit.db")

    def _initialize_db(self):
        """Provisiona a tabela estrutural de metadados do Painel."""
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
        # Instalações 3.0 não têm a coluna de duração.
        if "duration_seconds" not in [c[1] for c in cursor.execute("PRAGMA table_info(audit_logs)")]:
            cursor.execute("ALTER TABLE audit_logs ADD COLUMN duration_seconds INTEGER")
        conn.commit()
        conn.close()

    def log_event(self, database_name: str, status: str, file_size_bytes: int, integrity_check: str, error_message: str = "",
                  duration_seconds: int = None):
        """
        Gatilho transacional: Dados sensíveis (nomes e logs de erro interno do ODBC)
        são OBRIGATORIAMENTE blindados via Fernet antes do INSERT em disco.
        """
        enc_db_name = self.security.encrypt_data(database_name)
        enc_error_msg = self.security.encrypt_data(error_message)

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO audit_logs (database_name, status, file_size_bytes, integrity_check, error_message, duration_seconds)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (enc_db_name, status, file_size_bytes, integrity_check, enc_error_msg, duration_seconds))
        conn.commit()
        conn.close()

    def get_logs(self, limit: int = 1000):
        """
        Recupera os registros passados para consumo da UI (CustomTkinter).
        O processo de decifra on-the-fly garante que a visualização seja fluída e protegida.
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, datetime(timestamp, 'localtime'), database_name, status, file_size_bytes, integrity_check, error_message, duration_seconds
            FROM audit_logs ORDER BY timestamp DESC, id DESC LIMIT ?
        ''', (limit,))
        rows = cursor.fetchall()
        conn.close()

        def decrypt(value):
            # Um registro ilegível não pode esconder o histórico inteiro.
            try:
                return self.security.decrypt_data(value) if value else ""
            except ValueError:
                return "(registro de outra instalação)"

        decrypted_logs = []
        for row in rows:
            decrypted_logs.append({
                "id": row[0],
                "timestamp": row[1],
                "database_name": decrypt(row[2]),
                "status": row[3],
                "file_size_bytes": row[4],
                "integrity_check": row[5],
                "error_message": decrypt(row[6]),
                "duration_seconds": row[7],
            })
            
        return decrypted_logs
