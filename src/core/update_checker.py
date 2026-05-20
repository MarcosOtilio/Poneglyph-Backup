import json
import logging
import os
import re
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from src.version import APP_VERSION, DEFAULT_UPDATE_MANIFEST_URL, GITHUB_RELEASES_URL


MAX_MANIFEST_BYTES = 512 * 1024


@dataclass
class UpdateStatus:
    status: str
    current_version: str
    latest_version: str
    message: str
    manifest: dict
    source: str
    release_url: str = ""
    download_url: str = ""
    checked_at: str = ""
    error: str = ""

    @property
    def update_available(self):
        return self.status == "update_available"


class UpdateChecker:
    def __init__(
        self,
        manifest_url=DEFAULT_UPDATE_MANIFEST_URL,
        local_manifest_path=None,
        cache_path=None,
        timeout=5,
    ):
        self.manifest_url = manifest_url
        self.local_manifest_path = local_manifest_path
        self.cache_path = cache_path or self._default_cache_path()
        self.timeout = timeout

    def get_local_status(self, current_version=APP_VERSION):
        manifest = self._load_json_file(self.local_manifest_path) if self.local_manifest_path else {}
        if not manifest:
            manifest = self._empty_manifest(current_version)
        return self._build_status(manifest, current_version, source="local")

    def check_for_updates(self, current_version=APP_VERSION):
        try:
            manifest = self._fetch_manifest()
            self._validate_manifest(manifest)
            self._save_cache(manifest)
            return self._build_status(manifest, current_version, source="remote")
        except Exception as exc:
            logging.warning("Falha ao verificar atualizacao: %s", exc)
            cached = self._load_json_file(self.cache_path)
            if cached:
                status = self._build_status(cached, current_version, source="cache")
                status.status = "check_failed" if not status.update_available else status.status
                status.message = "Nao foi possivel verificar agora. Exibindo ultimo manifest salvo."
                status.error = str(exc)
                return status

            local_status = self.get_local_status(current_version)
            local_status.status = "check_failed"
            local_status.message = "Nao foi possivel verificar atualizacoes. Exibindo changelog local."
            local_status.error = str(exc)
            return local_status

    def _fetch_manifest(self):
        request = urllib.request.Request(
            self.manifest_url,
            headers={
                "User-Agent": "PoneglyphBackup-UpdateChecker",
                "Accept": "application/json",
            },
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            payload = response.read(MAX_MANIFEST_BYTES + 1)
        if len(payload) > MAX_MANIFEST_BYTES:
            raise ValueError("Manifest excede o tamanho maximo permitido.")
        return json.loads(payload.decode("utf-8"))

    def _validate_manifest(self, manifest):
        if not isinstance(manifest, dict):
            raise ValueError("Manifest deve ser um objeto JSON.")
        if manifest.get("schema_version") != 1:
            raise ValueError("schema_version do manifest nao suportado.")
        if not isinstance(manifest.get("latest_version"), str) or not manifest["latest_version"].strip():
            raise ValueError("latest_version ausente ou invalida.")
        if "changelog" in manifest and not isinstance(manifest["changelog"], list):
            raise ValueError("changelog deve ser uma lista.")

    def _build_status(self, manifest, current_version, source):
        latest_version = str(manifest.get("latest_version") or current_version)
        release_url = str(manifest.get("release_url") or GITHUB_RELEASES_URL)
        download_url = str(manifest.get("download_url") or "")
        comparison = compare_versions(current_version, latest_version)

        if comparison < 0:
            status = "update_available"
            message = f"Nova versao disponivel: {latest_version}."
        elif comparison == 0:
            status = "up_to_date"
            message = "Voce esta usando a versao mais recente."
        else:
            status = "ahead"
            message = "Esta instalacao esta acima da ultima versao publicada."

        return UpdateStatus(
            status=status,
            current_version=current_version,
            latest_version=latest_version,
            message=message,
            manifest=manifest,
            source=source,
            release_url=release_url,
            download_url=download_url,
            checked_at=datetime.now().isoformat(timespec="seconds"),
        )

    def _load_json_file(self, path):
        if not path:
            return {}
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as fp:
                    data = json.load(fp)
                self._validate_manifest(data)
                return data
        except Exception as exc:
            logging.warning("Manifest local/cache invalido em %s: %s", path, exc)
        return {}

    def _save_cache(self, manifest):
        try:
            cache_path = Path(self.cache_path)
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            with open(cache_path, "w", encoding="utf-8") as fp:
                json.dump(manifest, fp, indent=2)
        except Exception as exc:
            logging.debug("Nao foi possivel gravar cache de atualizacao: %s", exc)

    def _default_cache_path(self):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if not base:
            base = str(Path.home() / "AppData" / "Local")
        return str(Path(base) / "PoneglyphBackup" / "update-manifest-cache.json")

    def _empty_manifest(self, current_version):
        return {
            "schema_version": 1,
            "latest_version": current_version,
            "release_url": GITHUB_RELEASES_URL,
            "changelog": [],
        }


def compare_versions(left, right):
    left_parts = _version_parts(left)
    right_parts = _version_parts(right)
    max_len = max(len(left_parts), len(right_parts))
    left_parts.extend([0] * (max_len - len(left_parts)))
    right_parts.extend([0] * (max_len - len(right_parts)))

    if left_parts < right_parts:
        return -1
    if left_parts > right_parts:
        return 1
    return 0


def _version_parts(value):
    text = str(value).strip().lower()
    if text.startswith("v"):
        text = text[1:]
    parts = []
    for token in re.split(r"[^0-9]+", text):
        if token:
            parts.append(int(token))
    return parts or [0]
