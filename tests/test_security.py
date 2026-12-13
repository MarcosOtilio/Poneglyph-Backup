import sqlite3

import pytest

from src.core.database import DatabaseManager
from src.core.security import SecurityManager


def test_encryption_round_trip():
    security = SecurityManager()
    encrypted = security.encrypt_data("SenhaDeTeste")
    assert "SenhaDeTeste" not in encrypted
    assert security.decrypt_data(encrypted) == "SenhaDeTeste"
    with pytest.raises(ValueError):
        security.decrypt_data("lixo")


def test_audit_log_is_encrypted_and_survives_unreadable_rows():
    manager = DatabaseManager()
    manager.log_event("BancoX", "FALHA", 0, "Backup", "detalhe sensível")
    conn = sqlite3.connect(manager.db_path)
    raw = conn.execute("SELECT database_name, error_message FROM audit_logs").fetchone()
    assert "BancoX" not in raw[0] and "sensível" not in raw[1]
    conn.execute("INSERT INTO audit_logs (database_name, status) VALUES ('outra chave', 'SUCESSO')")
    conn.commit()
    conn.close()
    logs = manager.get_logs()
    assert len(logs) == 2
    assert any(l["database_name"] == "BancoX" and l["error_message"] == "detalhe sensível" for l in logs)
