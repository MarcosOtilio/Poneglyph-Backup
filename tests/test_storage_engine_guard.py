import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.core.security import SecurityManager
from src.storage.local import LocalStorageEngine


def test_pgb_manifest_records_source_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(SecurityManager, "apply_ntfs_protection", lambda self, path: None)
    
    source = tmp_path / "poneglyph_App_0_0_temp.bak"
    source.write_bytes(b"fake mongo archive payload")
    destination = tmp_path / "dest"
    
    storage = LocalStorageEngine()
    paths = storage.save_backup(
        [str(source)],
        "PerfilMongo",
        [str(destination)],
        engine_type="MongoDB",
        database_names=["App"]
    )
    
    manifest = storage.read_manifest(paths[0])
    
    assert manifest["engine"] == "MongoDB"
    assert manifest["databases"] == ["App"]
    assert manifest["payloads"][0]["filename"] == "poneglyph_App_0_0_temp.bak"
    assert manifest["payloads"][0]["engine"] == "MongoDB"


def test_detect_payload_engine_identifies_mongodump_archive(tmp_path):
    payload = tmp_path / "mongo_archive.bak"
    payload.write_bytes(b"\x6d\xe2\x99\x81restante-do-archive")
    
    assert LocalStorageEngine.detect_payload_engine(str(payload)) == "MongoDB"


def test_detect_payload_engine_allows_unknown_legacy_payloads(tmp_path):
    payload = tmp_path / "legacy_sql_backup.bak"
    payload.write_bytes(b"SQLSERVERBACKUP")
    
    assert LocalStorageEngine.detect_payload_engine(str(payload)) == "Unknown"
