import json
import subprocess
import sys
import types
from pathlib import Path

from src.core.startup import StartupManager


class _FakeShortcut:
    def __init__(self, store):
        self._store = store
        self.TargetPath = ""
        self.Arguments = ""
        self.WorkingDirectory = ""
        self.Description = ""
        self.IconLocation = ""

    def Save(self):
        self._store["shortcut"] = {
            "target": self.TargetPath,
            "arguments": self.Arguments,
            "working_dir": self.WorkingDirectory,
            "description": self.Description,
            "icon": self.IconLocation,
        }


class _FakeShell:
    def __init__(self, store):
        self._store = store

    def CreateShortCut(self, path):
        self._store["shortcut_path"] = path
        return _FakeShortcut(self._store)


class _FakeRegistryKey:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def _install_fake_win32com(monkeypatch, store):
    win32com = types.ModuleType("win32com")
    client = types.ModuleType("win32com.client")
    client.Dispatch = lambda _: _FakeShell(store)
    win32com.client = client
    monkeypatch.setitem(sys.modules, "win32com", win32com)
    monkeypatch.setitem(sys.modules, "win32com.client", client)


def _install_fake_winreg(monkeypatch, registry):
    fake = types.SimpleNamespace()
    fake.HKEY_CURRENT_USER = object()
    fake.KEY_SET_VALUE = 0x0002
    fake.REG_SZ = 1
    fake.CreateKeyEx = lambda *_: _FakeRegistryKey()
    fake.OpenKey = lambda *_: _FakeRegistryKey()
    fake.SetValueEx = lambda _key, name, _reserved, _type, value: registry.__setitem__(name, value)
    fake.DeleteValue = lambda _key, name: registry.pop(name, None)
    monkeypatch.setitem(sys.modules, "winreg", fake)


def _packaged_manager(monkeypatch, tmp_path):
    appdata = tmp_path / "Roaming"
    programdata = tmp_path / "ProgramData"
    install_dir = tmp_path / "Poneglyph Backup"
    exe = install_dir / "PoneglyphBackup.exe"
    install_dir.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")

    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.setenv("PROGRAMDATA", str(programdata))
    monkeypatch.setenv("WINDIR", r"C:\Windows")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    return StartupManager(), exe


def test_sync_startup_creates_elevated_task_and_task_launch_fallbacks(monkeypatch, tmp_path):
    store = {}
    registry = {}
    run_calls = []
    manager, exe = _packaged_manager(monkeypatch, tmp_path)
    _install_fake_win32com(monkeypatch, store)
    _install_fake_winreg(monkeypatch, registry)

    def fake_run(args, **_kwargs):
        run_calls.append(args)
        return subprocess.CompletedProcess(args, 0, "OK", "")

    monkeypatch.setattr(subprocess, "run", fake_run)

    result = manager.sync_startup(enabled=True, start_minimized=True)

    assert result["scheduled_task"] is True
    create_call = run_calls[0]
    assert "/Create" in create_call
    assert "/SC" in create_call and "ONLOGON" in create_call
    assert "/RL" in create_call and "HIGHEST" in create_call
    assert "/DELAY" in create_call and "0000:30" in create_call

    task_run = create_call[create_call.index("/TR") + 1]
    assert str(exe) in task_run
    assert "--minimized" in task_run
    assert "--startup-source=task" in task_run

    run_value = registry["PoneglyphBackup"]
    assert "schtasks.exe" in run_value
    assert "/Run" in run_value
    assert "PoneglyphBackupAutoStart" in run_value
    assert str(exe) not in run_value

    shortcut = store["shortcut"]
    assert shortcut["target"].endswith(r"System32\schtasks.exe")
    assert shortcut["arguments"] == '/Run /TN "PoneglyphBackupAutoStart"'
    assert shortcut["icon"] == str(exe)

    health_file = tmp_path / "ProgramData" / "PoneglyphBackup" / "logs" / "startup-health.json"
    assert health_file.exists()
    health = json.loads(health_file.read_text(encoding="utf-8"))
    assert health["startup"]["enabled"] is True


def test_sync_startup_disabled_removes_task_run_key_and_shortcut(monkeypatch, tmp_path):
    registry = {"PoneglyphBackup": "old"}
    run_calls = []
    manager, _exe = _packaged_manager(monkeypatch, tmp_path)
    _install_fake_winreg(monkeypatch, registry)

    shortcut_path = Path(manager.shortcut_path)
    shortcut_path.parent.mkdir(parents=True)
    shortcut_path.write_text("old shortcut", encoding="utf-8")

    def fake_run(args, **_kwargs):
        run_calls.append(args)
        return subprocess.CompletedProcess(args, 0, "OK", "")

    monkeypatch.setattr(subprocess, "run", fake_run)

    result = manager.sync_startup(enabled=False, start_minimized=True)

    assert result["enabled"] is False
    assert any("/Delete" in call for call in run_calls)
    assert "PoneglyphBackup" not in registry
    assert not shortcut_path.exists()


def test_legacy_install_call_reads_config_before_sync(monkeypatch, tmp_path):
    registry = {"PoneglyphBackup": "old"}
    run_calls = []
    manager, exe = _packaged_manager(monkeypatch, tmp_path)
    _install_fake_winreg(monkeypatch, registry)

    (exe.parent / "config.json").write_text(
        json.dumps({"start_with_windows": False, "start_minimized": False}),
        encoding="utf-8",
    )

    def fake_run(args, **_kwargs):
        run_calls.append(args)
        return subprocess.CompletedProcess(args, 0, "OK", "")

    monkeypatch.setattr(subprocess, "run", fake_run)

    result = manager.install_startup_shortcut()

    assert result["enabled"] is False
    assert any("/Delete" in call for call in run_calls)
    assert "PoneglyphBackup" not in registry
