import json
import urllib.error
import urllib.request

from src.core.update_checker import UpdateChecker, compare_versions


class _FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, _size=-1):
        return self.payload


def _manifest(version="2.4.0"):
    return {
        "schema_version": 1,
        "app": "Poneglyph Backup",
        "latest_version": version,
        "release_url": f"https://github.com/MarcosOtilio/Poneglyph-Backup/releases/tag/v{version}",
        "download_url": "https://github.com/MarcosOtilio/Poneglyph-Backup/releases",
        "changelog": [
            {
                "version": version,
                "date": "2026-05-20",
                "title": "Teste",
                "items": ["Item de teste"],
            }
        ],
    }


def test_compare_versions_handles_v_prefix_and_missing_parts():
    assert compare_versions("2.3.0", "2.3") == 0
    assert compare_versions("v2.3.0", "2.4.0") == -1
    assert compare_versions("2.10.0", "2.9.9") == 1


def test_check_for_updates_detects_remote_update_and_writes_cache(monkeypatch, tmp_path):
    remote_manifest = _manifest("2.4.0")
    payload = json.dumps(remote_manifest).encode("utf-8")

    monkeypatch.setattr(urllib.request, "urlopen", lambda *_args, **_kwargs: _FakeResponse(payload))

    cache_path = tmp_path / "update-cache.json"
    checker = UpdateChecker(
        manifest_url="https://example.invalid/update-manifest.json",
        cache_path=str(cache_path),
        timeout=1,
    )

    status = checker.check_for_updates(current_version="2.3.0")

    assert status.status == "update_available"
    assert status.latest_version == "2.4.0"
    assert status.source == "remote"
    assert status.release_url.endswith("/v2.4.0")
    assert cache_path.exists()


def test_check_for_updates_uses_cache_when_remote_fails(monkeypatch, tmp_path):
    cache_path = tmp_path / "update-cache.json"
    cache_path.write_text(json.dumps(_manifest("2.4.0")), encoding="utf-8")

    def fail_urlopen(*_args, **_kwargs):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", fail_urlopen)

    checker = UpdateChecker(
        manifest_url="https://example.invalid/update-manifest.json",
        cache_path=str(cache_path),
        timeout=1,
    )

    status = checker.check_for_updates(current_version="2.3.0")

    assert status.update_available is True
    assert status.source == "cache"
    assert "ultimo manifest salvo" in status.message


def test_get_local_status_uses_local_manifest(tmp_path):
    local_path = tmp_path / "changelog.json"
    local_path.write_text(json.dumps(_manifest("2.3.0")), encoding="utf-8")
    checker = UpdateChecker(local_manifest_path=str(local_path))

    status = checker.get_local_status(current_version="2.3.0")

    assert status.status == "up_to_date"
    assert status.source == "local"
    assert status.manifest["changelog"][0]["items"] == ["Item de teste"]
