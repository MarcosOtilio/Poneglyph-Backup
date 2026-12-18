import contextlib
import logging
import os
import re
import shutil
import tarfile
from datetime import datetime
from typing import Dict, List, Tuple

import zstandard as zstd

from src.core.security import SecurityManager
from src.storage.package import (
    CHUNK, add_manifest, deliver_package, open_package, read_manifest, write_package,
)

PONEGLYPH_MANIFEST_NAME = "PONEGLYPH-MANIFEST.json"
MONGODUMP_ARCHIVE_MAGIC = (b"\x6d\xe2\x99\x81", b"\x81\x99\xe2\x6d")
# Dumps das versões 2.x: poneglyph_<banco>_<perfil>_<ordem>_temp.bak
LEGACY_PAYLOAD = re.compile(r"^poneglyph_(.+)_\d+_\d+_temp\.bak$")


class LocalStorageEngine:
    """Empacota dumps de banco em .pgb (TAR + Zstandard) e os grava em discos locais ou de rede."""

    def __init__(self):
        self.security = SecurityManager()
        self.problems: List[str] = []

    def save_backup(
        self,
        source_files: List[str],
        base_name: str,
        destinations: List[str],
        extras: List[str] = None,
        engine_type: str = "SQL Server",
        database_names: List[str] = None,
        level: int = 3,
        threads: int = 1,
    ) -> List[str]:
        """Grava o pacote e apaga os dumps. Avisos que não impediram o backup ficam em self.problems."""
        database_names = database_names or []
        self.problems = []
        if not source_files:
            raise FileNotFoundError("Nenhum dump foi gerado para empacotar.")
        for source in source_files:
            if not os.path.exists(source):
                raise FileNotFoundError(f"Dump não encontrado: {source}")

        now = datetime.now()
        filename = f"poneglyph_{base_name}_{now:%Y%m%d_%H%M%S}.pgb"
        package = os.path.join(os.path.dirname(source_files[0]), filename + ".tmp")
        manifest = {
            "format": "Poneglyph Backup Package",
            "manifest_version": 1,
            "created_at": now.isoformat(timespec="seconds"),
            "engine": engine_type,
            "databases": database_names,
            "payloads": [
                {
                    "filename": os.path.basename(source),
                    "engine": engine_type,
                    "database": database_names[i] if i < len(database_names) else "",
                }
                for i, source in enumerate(source_files)
            ],
        }
        try:
            with write_package(package, level, threads) as tar:
                add_manifest(tar, PONEGLYPH_MANIFEST_NAME, manifest)
                for source in source_files:
                    tar.add(source, arcname=os.path.basename(source))
                for extra in extras or []:
                    if os.path.exists(extra):
                        tar.add(extra, arcname=f"Arquivos Adicionais/{os.path.basename(extra)}")
                    else:
                        self.problems.append(f"Arquivo adicional não encontrado: {extra}")
            paths, problems = deliver_package(package, destinations, filename, self.security)
            self.problems += problems
            return paths
        finally:
            for path in [package] + source_files:
                with contextlib.suppress(OSError):
                    os.remove(path)

    def read_manifest(self, pgb_path: str) -> dict:
        return read_manifest(pgb_path, PONEGLYPH_MANIFEST_NAME)

    def list_payloads(self, pgb_path: str) -> List[Dict[str, str]]:
        """Lista os bancos do pacote. 'database' vem vazio quando o pacote não diz de qual banco é o dump."""
        manifest = self.read_manifest(pgb_path)
        if manifest.get("payloads"):
            return [
                {"filename": p["filename"], "database": p.get("database", ""), "engine": p.get("engine", "")}
                for p in manifest["payloads"]
            ]
        payloads = []
        try:
            with open_package(pgb_path) as tar:
                for member in tar:
                    if member.isfile() and "/" not in member.name and member.name.endswith(".bak"):
                        match = LEGACY_PAYLOAD.match(member.name)
                        payloads.append(
                            {"filename": member.name, "database": match.group(1) if match else "", "engine": ""}
                        )
        except tarfile.ReadError:
            # Pacote 1.0: um único dump comprimido, sem TAR.
            return [{"filename": "", "database": "", "engine": ""}]
        return payloads

    @staticmethod
    def detect_payload_engine(payload_path: str) -> str:
        """Reconhece dumps do MongoDB para impedir restauração no motor errado."""
        with open(payload_path, "rb") as fp:
            return "MongoDB" if fp.read(4) in MONGODUMP_ARCHIVE_MAGIC else "Unknown"

    def extract_payloads(self, pgb_path: str, output_dir: str, filenames: List[str]) -> Dict[str, str]:
        """Extrai os dumps pedidos e retorna {nome no pacote: caminho extraído}."""
        extracted = {}

        def target(index: int) -> str:
            # O nome em disco é gerado aqui: o conteúdo do pacote não escolhe onde gravar.
            return os.path.join(output_dir, f"restore_{index}.bak")

        if filenames == [""]:
            with open(pgb_path, "rb") as src, open(target(0), "wb") as dst:
                zstd.ZstdDecompressor().copy_stream(src, dst)
            return {"": target(0)}

        with open_package(pgb_path) as tar:
            for member in tar:
                if member.isfile() and member.name in filenames:
                    path = target(len(extracted))
                    with open(path, "wb") as dst:
                        shutil.copyfileobj(tar.extractfile(member), dst, CHUNK)
                    extracted[member.name] = path
        missing = set(filenames) - set(extracted)
        if missing:
            raise FileNotFoundError("O pacote não contém: " + ", ".join(sorted(missing)))
        logging.info("%d dump(s) extraído(s) de %s", len(extracted), pgb_path)
        return extracted
