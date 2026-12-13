import os
import json
import pytest
import sys
from unittest.mock import MagicMock

from src.main import parse_value, set_nested_value, process_cli_config_changes
from src.config import ConfigManager

def test_parse_value():
    # Booleans
    assert parse_value("true") is True
    assert parse_value("False") is False
    # Numbers
    assert parse_value("123") == 123
    assert parse_value("45.6") == 45.6
    # JSON Lists
    assert parse_value('["c:\\\\temp", "d:\\\\backup"]') == ["c:\\temp", "d:\\backup"]
    # Fallback to string
    assert parse_value("Dark") == "Dark"
    assert parse_value("C:\\Backups") == "C:\\Backups"

def test_set_nested_value(tmp_path):
    cfg = {
        "theme": "Light",
        "connections": [
            {
                "name": "Local",
                "host": "localhost",
                "file_backup": {
                    "enabled": True,
                    "sources": []
                }
            }
        ]
    }
    
    # 1. Global / Top Level Key
    set_nested_value(cfg, "theme", "Dark")
    assert cfg["theme"] == "Dark"
    
    # 2. Nested Key
    conn = cfg["connections"][0]
    set_nested_value(conn, "file_backup.enabled", False)
    assert conn["file_backup"]["enabled"] is False
    
    # 3. Create nested structure if doesn't exist
    set_nested_value(conn, "new_nested.sub_key", "valor")
    assert conn["new_nested"]["sub_key"] == "valor"

def test_set_nested_value_password_encryption():
    from src.core.security import SecurityManager
    sec = SecurityManager()
    
    conn = {"name": "Local", "password": ""}
    set_nested_value(conn, "password", "SuperSenha123", sec)
    
    # Assert that password is encrypted (not plaintext anymore)
    assert conn["password"] != "SuperSenha123"
    
    # Decrypt and verify
    assert sec.decrypt_data(conn["password"]) == "SuperSenha123"

def test_process_cli_config_changes(tmp_path, monkeypatch):
    # Setup a mock config manager that writes to a temporary file
    temp_config_file = tmp_path / "temp_config.json"
    
    initial_config = {
        "theme": "Light",
        "start_with_windows": True,
        "connections": [
            {
                "name": "ConexaoTest",
                "host": "127.0.0.1",
                "port": 1433,
                "password": "",
                "file_backup": {
                    "enabled": True,
                    "sources": []
                }
            }
        ]
    }
    
    with open(temp_config_file, "w", encoding="utf-8") as f:
        json.dump(initial_config, f)
        
    # Instantiate ConfigManager and point it to the temp file
    cfg_mgr = ConfigManager()
    cfg_mgr.config_path = str(temp_config_file)
    cfg_mgr.current_config = initial_config.copy()
    
    # Mock sys.exit to prevent the test suite from terminating
    exit_calls = []
    monkeypatch.setattr(sys, "exit", lambda code: exit_calls.append(code))
    
    # Create mock args
    args = MagicMock()
    args.import_file = None
    args.set_global = ["theme=Dark", "start_with_windows=false"]
    args.set_conn = [
        ("ConexaoTest", "host=192.168.0.5"),
        ("ConexaoTest", "file_backup.enabled=false"),
        ("ConexaoTest", "password=MinhaSenha")
    ]
    
    process_cli_config_changes(args, cfg_mgr)
    
    # Verify sys.exit(0) was called (success exit)
    assert 0 in exit_calls
    
    # Load written config to check details
    with open(temp_config_file, "r", encoding="utf-8") as f:
        saved_cfg = json.load(f)
        
    assert saved_cfg["theme"] == "Dark"
    assert saved_cfg["start_with_windows"] is False
    
    conn = saved_cfg["connections"][0]
    assert conn["host"] == "192.168.0.5"
    assert conn["file_backup"]["enabled"] is False
    assert conn["password"] != ""
    assert conn["password"] != "MinhaSenha"
    
    # Decrypt and check
    from src.core.security import SecurityManager
    sec = SecurityManager()
    assert sec.decrypt_data(conn["password"]) == "MinhaSenha"


def test_numeric_password_stays_text():
    cfg = ConfigManager()
    cfg.current_config["connections"] = [{"name": "Loja"}]
    args = MagicMock(import_file=None, set_global=None, set_conn=[["Loja", "password=00123"], ["Loja", "port=1444"]])
    with pytest.raises(SystemExit) as done:
        process_cli_config_changes(args, cfg)
    assert done.value.code == 0
    conn = ConfigManager().current_config["connections"][0]
    assert cfg.security.decrypt_data(conn["password"]) == "00123" and conn["port"] == 1444
