import os
import sys

import pytest
from cryptography.fernet import Fernet

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.config import ConfigManager
from src.core.database import DatabaseManager
from src.core.security import SecurityManager

_FERNET = Fernet(Fernet.generate_key())


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """Os testes nunca tocam no registro, nas permissões, no histórico ou na configuração reais."""
    monkeypatch.setattr(SecurityManager, "_initialize_key", lambda self: setattr(self, "_fernet", _FERNET))
    monkeypatch.setattr(SecurityManager, "apply_ntfs_protection", lambda self, path, allow_services=False: True)
    monkeypatch.setattr(ConfigManager, "_get_config_path", lambda self: str(tmp_path / "config.json"))
    monkeypatch.setattr(DatabaseManager, "_get_db_path", lambda self: str(tmp_path / "audit.db"))
    monkeypatch.setattr("src.storage.package.CONTINGENCY_DIR", str(tmp_path / "emergencia"))
