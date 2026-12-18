import json

import src.storage.package as package
from src.config import ConfigManager
from src.storage.local import LocalStorageEngine
from src.storage.package import compression_settings


def test_compression_settings_defaults_and_limits(monkeypatch):
    monkeypatch.setattr(package, "AUTO_THREADS", 4)
    monkeypatch.setattr(package, "THREAD_LIMIT", 6)
    assert compression_settings(None) == (3, 4)
    assert compression_settings({"preset": "maxima", "threads": "auto"}) == (15, 4)
    assert compression_settings({"preset": "equilibrada", "threads": 2}) == (9, 2)
    # Perfil vindo de um computador com mais núcleos, ou valor digitado errado na linha de comando.
    assert compression_settings({"preset": "x", "threads": 32}) == (3, 6)
    assert compression_settings({"threads": "muitos"}) == (3, 4)
    assert compression_settings({"threads": 0}) == (3, 1)


def test_old_profiles_get_compression_block():
    files_only = {"name": "A", "db_backup_enabled": False,
                  "file_backup": {"enabled": True, "sources": ["C:\\x"], "compression_level": 15}}
    db_and_files = {"name": "B", "file_backup": {"enabled": True, "sources": ["C:\\x"], "compression_level": 15}}
    db_only = {"name": "C"}
    data = ConfigManager._migrate({"connections": [files_only, db_and_files, db_only]})
    presets = [c["compression"]["preset"] for c in data["connections"]]
    assert presets == ["maxima", "rapida", "rapida"]
    assert all(c["compression"]["threads"] == "auto" for c in data["connections"])
    assert "compression_level" not in data["connections"][0]["file_backup"]


def test_export_import_keeps_compression(tmp_path):
    mgr = ConfigManager()
    exported = {"name": "Loja", "compression": {"preset": "equilibrada", "threads": 8}}
    path = tmp_path / "perfil.json"
    path.write_text(json.dumps(exported), encoding="utf-8")
    mgr.import_profiles(json.loads(path.read_text(encoding="utf-8")))
    assert ConfigManager().current_config["connections"][0]["compression"] == exported["compression"]


def test_multithreaded_package_restores(tmp_path):
    dump = tmp_path / "0_banco.bak"
    data = b"pagina de banco " * 200000
    dump.write_bytes(data)
    storage = LocalStorageEngine()
    [path] = storage.save_backup([str(dump)], "Loja", [str(tmp_path / "dest")], level=9, threads=4)
    out = tmp_path / "out"
    out.mkdir()
    extracted = storage.extract_payloads(path, str(out), ["0_banco.bak"])
    assert open(extracted["0_banco.bak"], "rb").read() == data
