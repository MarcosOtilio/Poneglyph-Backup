import os
import sqlite3
import pytest
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from src.core.security import SecurityManager
from src.core.database import DatabaseManager

def test_fernet_encryption_cycle():
    """Teste Isolado: Prova matemática que a cifra HKLM é determinística na decriptação."""
    security = SecurityManager()
    plain_text = "SenhaUltraSecretaSQL123"
    
    encrypted = security.encrypt_data(plain_text)
    assert encrypted != plain_text
    assert "SenhaUltraSecreta" not in encrypted
    
    decrypted = security.decrypt_data(encrypted)
    assert decrypted == plain_text

def test_sqlite_lgpd_compliance():
    """Teste de Integração: Prova que o DatabaseManager impede dump de texto limpo no disco."""
    db_manager = DatabaseManager()
    security = SecurityManager()
    
    # Inserimos um log de erro contendo dados extremamente sensíveis
    banco_alvo = "Financeiro_Producao_XYZ"
    erro_critico = "Login falhou para o usuario 'sa'. IP 192.168.0.10. Vazamento evitado."
    
    db_manager.log_event(
        database_name=banco_alvo,
        status="FALHA",
        file_size_bytes=0,
        integrity_check="FAILED",
        error_message=erro_critico
    )
    
    # Bypass da nossa aplicação: Simulamos um hacker lendo o arquivo SQLite cru no disco
    conn = sqlite3.connect(db_manager.db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT database_name, error_message FROM audit_logs ORDER BY id DESC LIMIT 1")
    row = cursor.fetchone()
    conn.close()
    
    db_name_hack, error_msg_hack = row
    
    # Prova de Conformidade Legal (LGPD): O hacker NÃO vê o banco nem o erro
    assert db_name_hack != banco_alvo
    assert error_msg_hack != erro_critico
    assert "Financeiro" not in db_name_hack
    
    # Prova de Retenção de Estado: A aplicação legítima (Dashboard) CONSEGUE decifrar
    assert security.decrypt_data(db_name_hack) == banco_alvo
    assert security.decrypt_data(error_msg_hack) == erro_critico
