"""Regressões das falhas que podiam perder dados ou restaurar o conteúdo errado."""
import io
import os
import tarfile
import time

import pytest
import zstandard as zstd

from src.config import ConfigManager
from src.core import orchestrator as orch
from src.drivers.file_backup import FileBackupEngine
from src.storage.local import LocalStorageEngine


def write(path, text, mtime=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if mtime:
        os.utime(str(path), (mtime, mtime))


def backup(engine, sources, dests, kind, profile="P"):
    """Nomes de pacote têm resolução de um segundo."""
    time.sleep(1.05)
    return engine.execute_backup([str(s) for s in sources], [str(d) for d in dests], kind, profile, 1)


def restore(engine, package, target):
    engine.execute_restore(package, os.path.dirname(package), str(target))
    return {str(p.relative_to(target)).replace("\\", "/"): p.read_text() for p in target.rglob("*") if p.is_file()}


# ---------------------------------------------------------------- arquivos

def test_profiles_sharing_a_destination_do_not_mix(tmp_path):
    engine, dest = FileBackupEngine(), tmp_path / "dest"
    write(tmp_path / "a/dados.txt", "conteudo A", 1e9)
    write(tmp_path / "b/dados.txt", "conteudo B", 1e9)
    backup(engine, [tmp_path / "b"], [dest], "full", "B")
    backup(engine, [tmp_path / "a"], [dest], "full", "A")
    package = backup(engine, [tmp_path / "b"], [dest], "incremental", "B")[0]
    assert engine.backup_type == "incremental"
    assert restore(engine, package, tmp_path / "out") == {"dados.txt": "conteudo B"}


def test_sources_with_the_same_folder_name_do_not_overwrite_each_other(tmp_path):
    engine = FileBackupEngine()
    write(tmp_path / "x/dados/f.txt", "um")
    write(tmp_path / "y/dados/f.txt", "dois")
    package = backup(engine, [tmp_path / "x/dados", tmp_path / "y/dados"], [tmp_path / "dest"], "full")[0]
    assert restore(engine, package, tmp_path / "out") == {"dados/f.txt": "um", "dados (2)/f.txt": "dois"}


def test_restore_matches_the_chosen_point(tmp_path):
    engine, src, dest = FileBackupEngine(), tmp_path / "src", tmp_path / "dest"
    write(src / "fica.txt", "1")
    write(src / "apagado.txt", "x")
    write(src / "muda.txt", "v1")
    full = backup(engine, [src], [dest], "full")[0]
    (src / "apagado.txt").unlink()
    write(src / "muda.txt", "v2-maior")
    inc = backup(engine, [src], [dest], "incremental")[0]
    assert restore(engine, inc, tmp_path / "o2") == {"fica.txt": "1", "muda.txt": "v2-maior"}
    assert restore(engine, full, tmp_path / "o1") == {"fica.txt": "1", "apagado.txt": "x", "muda.txt": "v1"}


def test_incremental_becomes_full_when_a_destination_lacks_the_chain(tmp_path):
    engine, src, d1, d2 = FileBackupEngine(), tmp_path / "src", tmp_path / "d1", tmp_path / "d2"
    write(src / "f.txt", "1")
    backup(engine, [src], [d1], "full")
    d2.mkdir()
    paths = backup(engine, [src], [d1, d2], "incremental")
    assert engine.backup_type == "full"
    assert restore(engine, paths[1], tmp_path / "out") == {"f.txt": "1"}


def test_unreadable_file_is_reported_and_previous_version_kept(tmp_path, monkeypatch):
    engine, src, dest = FileBackupEngine(), tmp_path / "src", tmp_path / "dest"
    write(src / "aberto.txt", "antigo")
    write(src / "ok.txt", "ok")
    backup(engine, [src], [dest], "full")
    write(src / "aberto.txt", "novo conteudo")
    real_open = open

    def locked(path, *args, **kwargs):
        if str(path).endswith("aberto.txt") and "src" in str(path):
            raise PermissionError(13, "em uso", str(path))
        return real_open(path, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr("builtins.open", locked)
        package = backup(engine, [src], [dest], "incremental")[0]
    assert len(engine.problems) == 1 and "aberto.txt" in engine.problems[0]
    assert restore(engine, package, tmp_path / "out") == {"aberto.txt": "antigo", "ok.txt": "ok"}


def test_missing_source_is_reported(tmp_path):
    engine = FileBackupEngine()
    write(tmp_path / "a/f.txt", "1")
    backup(engine, [tmp_path / "a", tmp_path / "sumiu"], [tmp_path / "dest"], "full")
    assert "sumiu" in engine.problems[0]


def test_destination_inside_the_source_is_not_backed_up(tmp_path):
    engine, src = FileBackupEngine(), tmp_path / "src"
    write(src / "f.txt", "1")
    backup(engine, [src], [src / "bkp"], "full")
    package = backup(engine, [src], [src / "bkp"], "full")[0]
    assert list(engine.read_manifest(package)["files"]) == ["f.txt"]


def test_damaged_package_is_detected_but_the_rest_is_restored(tmp_path):
    engine, src, dest = FileBackupEngine(), tmp_path / "src", tmp_path / "dest"
    write(src / "base.txt", "base")
    full = backup(engine, [src], [dest], "full")[0]
    write(src / "novo.txt", "novo")
    inc = backup(engine, [src], [dest], "incremental")[0]
    with open(full, "r+b") as fp:
        fp.seek(-20, 2)
        fp.write(b"\xff" * 20)
    with pytest.raises(RuntimeError, match="1 de 2"):
        restore(engine, inc, tmp_path / "out")
    assert (tmp_path / "out/novo.txt").read_text() == "novo"


def test_restore_never_writes_outside_the_target(tmp_path):
    engine, dest = FileBackupEngine(), tmp_path / "dest"
    dest.mkdir()
    name = "../fora.txt"
    manifest = b'{"files": {"../fora.txt": {"size": 1, "mtime": 1, "sha256": "x"}}}'
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tar:
        for member, data in (("PONEGLYPH-FILE-MANIFEST.json", manifest), (name, b"x")):
            info = tarfile.TarInfo(member)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    package = dest / "poneglyph_files_P_20260101_000000_full.pgb-files"
    package.write_bytes(zstd.ZstdCompressor().compress(raw.getvalue()))
    with pytest.raises(RuntimeError):
        engine.execute_restore(str(package), str(dest), str(tmp_path / "out"))
    assert not (tmp_path / "fora.txt").exists()


def test_failed_destination_is_a_problem_not_a_success(tmp_path):
    engine, blocked = FileBackupEngine(), tmp_path / "arquivo"
    write(blocked, "não é uma pasta")
    write(tmp_path / "src/f.txt", "1")
    paths = backup(engine, [tmp_path / "src"], [blocked / "x", tmp_path / "ok"], "full")
    assert len(paths) == 1 and str(tmp_path / "ok") in paths[0]
    assert len(engine.problems) == 1
    assert [p for p in os.listdir(tmp_path / "ok") if p.endswith(".tmp")] == []


# ---------------------------------------------------------------- bancos

class FakeDriver:
    """Servidor em memória."""
    server, failing = {}, set()

    def __init__(self, conn, database):
        self.database = database

    def connect(self):
        if self.database in self.failing:
            raise ConnectionError("servidor fora do ar")

    connect_for_restore = connect

    def database_exists(self):
        return self.database in self.server

    def check_integrity(self):
        return True

    def execute_backup(self, path):
        with open(path, "w") as fp:
            fp.write(self.server[self.database])

    def execute_restore(self, path):
        with open(path) as fp:
            self.server[self.database] = fp.read()

    def disconnect(self):
        pass


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(orch, "make_driver", FakeDriver)
    FakeDriver.server = {"ERP": "erp", "ERP_Fiscal": "fiscal"}
    FakeDriver.failing = set()
    config = ConfigManager()
    profile = {
        "name": "Loja (1)", "engine": "SQL Server", "database": "ERP,ERP_Fiscal",
        "destinations": [str(tmp_path / "dest")], "retention_type": "Quantidade", "retention_quantity": 2,
    }
    config.current_config["connections"] = [profile]
    orchestrator = orch.Orchestrator(config, work_root=str(tmp_path / "work"))
    return orchestrator, profile, tmp_path / "dest"


def run(orchestrator, profile):
    time.sleep(1.05)
    orchestrator.execute_backup_batch([profile]).join(30)
    return orchestrator.current_state


def test_retention_runs_after_each_backup(setup):
    orchestrator, profile, dest = setup
    assert [run(orchestrator, profile) for _ in range(4)] == ["STANDBY"] * 4
    assert len(os.listdir(dest)) == 2
    assert os.listdir(os.path.join(orchestrator.work_root, "tmp")) == []


def test_first_purge_waits_for_confirmation(setup):
    orchestrator, profile, dest = setup
    orchestrator.config_mgr.current_config["purge_confirmed"] = False
    for _ in range(3):
        run(orchestrator, profile)
    assert len(os.listdir(dest)) == 3
    assert len(orchestrator.all_expired()) == 1


def test_automatic_purge_starts_alone_when_nothing_accumulated(setup):
    orchestrator, profile, dest = setup
    assert orchestrator.first_purge_needs_review()  # destino fora do ar: não dá para saber
    dest.mkdir()
    assert not orchestrator.first_purge_needs_review()
    orchestrator.config_mgr.current_config["purge_confirmed"] = False
    for _ in range(3):
        run(orchestrator, profile)
    assert orchestrator.first_purge_needs_review()


def test_no_purge_when_a_database_failed(setup):
    orchestrator, profile, dest = setup
    run(orchestrator, profile), run(orchestrator, profile)
    FakeDriver.failing = {"ERP_Fiscal"}
    assert run(orchestrator, profile) == "ERROR"
    assert len(os.listdir(dest)) == 3


def test_renamed_profile_keeps_purging_old_packages(setup):
    orchestrator, profile, dest = setup
    run(orchestrator, profile), run(orchestrator, profile)
    profile.update(name="Matriz", previous_names=["Loja (1)"])
    run(orchestrator, profile)
    assert len(os.listdir(dest)) == 2


def test_emergency_copy_is_not_reported_as_success(setup, tmp_path):
    orchestrator, profile, dest = setup
    write(tmp_path / "arquivo", "x")
    profile["destinations"] = [str(tmp_path / "arquivo" / "x")]
    assert run(orchestrator, profile) == "WARNING"
    assert len(os.listdir(tmp_path / "emergencia")) == 1


def test_each_database_is_restored_to_itself(setup):
    orchestrator, profile, dest = setup
    run(orchestrator, profile)
    package = str(next(dest.iterdir()))
    FakeDriver.server = {"ERP": "estragado", "ERP_Fiscal": "estragado"}
    targets = {p["filename"]: p["database"] for p in LocalStorageEngine().list_payloads(package)}
    orchestrator.execute_restore_batch(profile, package, targets).join(30)
    assert orchestrator.current_state == "STANDBY"
    assert FakeDriver.server == {"ERP": "erp", "ERP_Fiscal": "fiscal"}
    safety = os.listdir(os.path.join(orchestrator.work_root, "SafetyBackups"))
    assert len(safety) == 2


def test_restore_works_on_a_new_server(setup):
    orchestrator, profile, dest = setup
    run(orchestrator, profile)
    package = str(next(dest.iterdir()))
    FakeDriver.server = {}
    orchestrator.execute_restore_batch(profile, package, {"1_ERP_Fiscal.bak": "ERP_Fiscal"}).join(30)
    assert FakeDriver.server == {"ERP_Fiscal": "fiscal"}


def test_failed_restore_stays_visible(setup):
    orchestrator, profile, dest = setup
    run(orchestrator, profile)
    FakeDriver.failing = {"ERP"}
    orchestrator.execute_restore_batch(profile, str(next(dest.iterdir())), {"0_ERP.bak": "ERP"}).join(30)
    assert orchestrator.current_state == "ERROR"


def test_legacy_packages_name_their_database(tmp_path):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tar:
        tar.addfile(tarfile.TarInfo("poneglyph_ERP_Fiscal_0_1_temp.bak"))
    package = tmp_path / "poneglyph_Loja_20260101_000000.pgb"
    package.write_bytes(zstd.ZstdCompressor().compress(raw.getvalue()))
    assert LocalStorageEngine().list_payloads(str(package))[0]["database"] == "ERP_Fiscal"


# ---------------------------------------------------------------- configuração

def test_interrupted_config_is_recovered_from_the_copy():
    config = ConfigManager()
    config.current_config["connections"] = [{"name": "Loja"}]
    config.save_config(config.current_config)
    config.save_config(config.current_config)
    with open(config.config_path, "w") as fp:
        fp.write('{"connections": [')
    assert ConfigManager().current_config["connections"][0]["name"] == "Loja"


def test_upgrade_asks_before_the_first_purge(tmp_path):
    (tmp_path / "config.json").write_text('{"connections": [{"name": "Loja", "retention_type": "QUANTITY"}]}')
    config = ConfigManager()
    assert config.get("purge_confirmed") is False
    assert config.current_config["connections"][0]["retention_type"] == "Quantidade"


def test_imported_profiles_never_share_file_names():
    config = ConfigManager()
    config.import_profiles([{"name": "Loja"}, {"name": "Loja"}, {"name": "Loja?"}])
    assert [c["name"] for c in config.current_config["connections"]] == ["Loja", "Loja 2", "Loja? 3"]


# ---------------------------------------------------------------- SQL Server

def test_sql_server_restore_checks_the_dump_before_dropping_connections(monkeypatch):
    from src.drivers.sql_server import SQLServerBackupEngine

    queries = []

    class Cursor:
        def execute(self, query, *args):
            queries.append(query)
            return self

        def fetchone(self):
            return (5,)

        def nextset(self):
            return False

        def close(self):
            pass

    driver = SQLServerBackupEngine("h", 1433, "", "", "", "Loja]'x")
    driver.connection = type("Conn", (), {"cursor": lambda self: Cursor()})()
    driver.execute_restore("C:\\d'a.bak")
    steps = [q.split(" ")[0] + " " + q.split(" ")[1] for q in queries]
    assert steps == ["RESTORE VERIFYONLY", "SELECT DB_ID(?)", "ALTER DATABASE", "RESTORE DATABASE", "ALTER DATABASE"]
    assert "[Loja]]'x]" in queries[3] and "N'C:\\d''a.bak'" in queries[3]
    assert "MULTI_USER" in queries[-1]


@pytest.mark.parametrize("instance, port, user, servers, login", [
    ("", 1433, "", ["h,1433"], "Trusted_Connection=yes"),
    ("SQL2019", 1433, "", ["h\\SQL2019", "h\\SQL2019,1433"], "Trusted_Connection=yes"),
    ("SQL2019", 5000, "sa", ["h\\SQL2019,5000"], "UID={sa};PWD={}"),
])
def test_sql_server_connection_attempts(monkeypatch, instance, port, user, servers, login):
    import socket

    from src.drivers import sql_server

    tried = []

    def refuse(text, **kwargs):
        tried.append(text)
        raise sql_server.pyodbc.Error("08001", f"motivo {len(tried)}")

    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: socket.socket())
    monkeypatch.setattr(sql_server.pyodbc, "drivers", lambda: ["SQL Server"])
    monkeypatch.setattr(sql_server.pyodbc, "connect", refuse)
    with pytest.raises(ConnectionError, match="motivo 1"):
        sql_server.SQLServerBackupEngine("h", port, instance, user, "", "ERP").connect()
    assert [t.split("SERVER=")[1].split(";")[0] for t in tried] == servers
    assert all(login in t for t in tried)
