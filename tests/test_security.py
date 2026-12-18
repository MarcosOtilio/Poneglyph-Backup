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


def test_audit_log_keeps_duration_and_migrates_old_table():
    manager = DatabaseManager()
    conn = sqlite3.connect(manager.db_path)
    conn.execute("DROP TABLE audit_logs")
    conn.execute(
        "CREATE TABLE audit_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,"
        " database_name TEXT, status TEXT, file_size_bytes INTEGER, integrity_check TEXT, error_message TEXT)"
    )
    conn.execute("INSERT INTO audit_logs (database_name, status) VALUES ('antigo', 'SUCESSO')")
    conn.commit()
    conn.close()
    manager = DatabaseManager()
    manager.log_event("BancoX", "SUCESSO", 10, "Backup", "", duration_seconds=125)
    durations = sorted(l["duration_seconds"] or 0 for l in manager.get_logs())
    assert durations == [0, 125]



# Guardada antes do conftest trocá-la por uma chave de teste.
REAL_INITIALIZE_KEY = SecurityManager._initialize_key


def test_master_key_always_uses_32bit_registry_view(monkeypatch):
    """O build 64-bit precisa ler a mesma chave que o 32-bit gravou, senão senhas e histórico ficam ilegíveis."""
    import winreg
    from contextlib import contextmanager

    import src.core.security as security

    calls, stored = [], {}

    @contextmanager
    def open_key(_root, _path, _reserved, access):
        calls.append(access)
        yield None

    def query(_key, name):
        if name not in stored:
            raise FileNotFoundError
        return stored[name], winreg.REG_SZ

    class FakeWinreg:
        KEY_READ, KEY_WRITE, KEY_SET_VALUE = winreg.KEY_READ, winreg.KEY_WRITE, winreg.KEY_SET_VALUE
        HKEY_LOCAL_MACHINE, REG_SZ = winreg.HKEY_LOCAL_MACHINE, winreg.REG_SZ
        OpenKey = CreateKeyEx = staticmethod(open_key)
        QueryValueEx = staticmethod(query)
        SetValueEx = staticmethod(lambda _k, name, _r, _t, value: stored.__setitem__(name, value))

    monkeypatch.setattr(security, "winreg", FakeWinreg)
    monkeypatch.setattr(SecurityManager, "_restrict_registry_key", lambda self: None)
    monkeypatch.setattr(SecurityManager, "_initialize_key", REAL_INITIALIZE_KEY)
    first = SecurityManager().encrypt_data("segredo")
    assert SecurityManager().decrypt_data(first) == "segredo"  # a segunda leitura achou a chave gravada
    assert calls and all(access & winreg.KEY_WOW64_32KEY for access in calls)
