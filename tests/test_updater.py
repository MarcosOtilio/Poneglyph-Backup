import hashlib
import io
from types import SimpleNamespace

import pytest

from src.config import ConfigManager
from src.core import updater as up
from src.core.orchestrator import Orchestrator
from src.version import GITHUB_RELEASES_URL

PAYLOAD = b"instalador"


def release_json(tag="v9.0.0", **asset):
    data = {
        "name": up.INSTALLER_NAME,
        "browser_download_url": f"{GITHUB_RELEASES_URL}/download/{tag}/{up.INSTALLER_NAME}",
        "digest": "sha256:" + hashlib.sha256(PAYLOAD).hexdigest(),
    }
    data.update(asset)
    return {"tag_name": tag, "html_url": GITHUB_RELEASES_URL, "assets": [data]}


@pytest.mark.parametrize("data, found", [
    (release_json("v3.0.1"), True),
    (release_json("3.10"), True),
    (release_json("v3.0.0"), False),
    (release_json("v2.9.9"), False),
    (release_json("stable"), False),
    (release_json(digest=None), False),
    (release_json(browser_download_url="https://example.com/PoneglyphBackup_Setup.exe"), False),
    (release_json(name="outro.exe"), False),
])
def test_only_newer_verifiable_releases_are_accepted(data, found):
    assert bool(up.parse_release(data, current="3.0.0")) is found


@pytest.fixture
def updater(tmp_path, monkeypatch):
    monkeypatch.setattr(up, "is_packaged", lambda: True)
    events = SimpleNamespace(messages=[], launched=[], restarted=[])
    orchestrator = Orchestrator(ConfigManager(), work_root=str(tmp_path / "work"))
    u = up.Updater(
        orchestrator, {}, events.messages.append, lambda: events.restarted.append(1), folder=str(tmp_path / "updates")
    )
    monkeypatch.setattr(u, "check", lambda: up.parse_release(release_json(), "3.0.0"))
    monkeypatch.setattr(u, "_open", lambda url: io.BytesIO(PAYLOAD))
    monkeypatch.setattr(u, "_launch", events.launched.append)
    return u, events


def test_installs_when_idle_and_blocks_new_backups(updater):
    u, events = updater
    u.run(install=True)
    assert len(events.launched) == 1 and events.restarted == [1]
    assert u.orchestrator.busy


def test_waits_for_a_running_backup(updater):
    u, events = updater
    u.orchestrator.run_mutex.acquire()
    u.run(install=True)
    assert events.launched == [] and events.restarted == []


def test_tampered_installer_is_discarded(updater, monkeypatch):
    u, events = updater
    monkeypatch.setattr(u, "_open", lambda url: io.BytesIO(b"adulterado"))
    u.run(install=True)
    assert events.launched == [] and not u.orchestrator.busy
    assert "não confere" in events.messages[-1]


def test_failed_version_is_not_retried_in_a_loop(updater):
    u, events = updater
    u.run(install=True)
    u.orchestrator.run_mutex.release()
    u.run(install=True)
    assert len(events.launched) == 1
    u.run(install=True, manual=True)
    assert len(events.launched) == 2


def test_auto_update_can_be_turned_off(updater):
    u, events = updater
    u.run(install=False)
    assert events.launched == [] and u.available.version == "9.0.0"
