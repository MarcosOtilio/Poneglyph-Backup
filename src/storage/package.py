"""Leitura, verificação e entrega dos pacotes TAR + Zstandard, sem passar por arquivos TAR intermediários."""
import contextlib
import hashlib
import io
import json
import logging
import os
import shutil
import sys
import tarfile
from typing import List, Tuple

import zstandard as zstd

CHUNK = 1024 * 1024
PRESETS = {"rapida": 3, "equilibrada": 9, "maxima": 15}
CPU_CORES = os.cpu_count() or 1
AUTO_THREADS = min(CPU_CORES, 4)
# Um processo 32-bit tem pouca memória: com mais de 4 threads os níveis altos podem estourar.
THREAD_LIMIT = CPU_CORES if sys.maxsize > 2 ** 32 else AUTO_THREADS
CONTINGENCY_DIR = "C:\\backup"


@contextlib.contextmanager
def open_package(path: str):
    """Abre o pacote como TAR sequencial: os membros precisam ser lidos na ordem em que aparecem."""
    with open(path, "rb") as raw:
        with zstd.ZstdDecompressor().stream_reader(raw, read_across_frames=True) as stream:
            with tarfile.open(fileobj=stream, mode="r|") as tar:
                yield tar


def compression_settings(config: dict) -> Tuple[int, int]:
    """(nível, threads) do bloco "compression" do perfil. Valores inválidos voltam ao padrão."""
    config = config if isinstance(config, dict) else {}
    level = PRESETS.get(config.get("preset"), PRESETS["rapida"])
    try:
        threads = int(config.get("threads", "auto"))
    except (TypeError, ValueError):
        threads = AUTO_THREADS
    # Um perfil importado de um computador com mais núcleos não pode passar do que este tem.
    return level, max(1, min(threads, THREAD_LIMIT))


@contextlib.contextmanager
def write_package(path: str, level: int, threads: int = 1):
    cctx = zstd.ZstdCompressor(level=level, write_checksum=True, threads=threads)
    with open(path, "wb") as raw:
        with cctx.stream_writer(raw) as stream:
            with tarfile.open(fileobj=stream, mode="w|") as tar:
                yield tar


def manifest_member(name: str, manifest: dict) -> Tuple[tarfile.TarInfo, bytes]:
    data = json.dumps(manifest, ensure_ascii=False).encode("utf-8")
    info = tarfile.TarInfo(name)
    info.size = len(data)
    return info, data


def add_manifest(tar: tarfile.TarFile, name: str, manifest: dict):
    info, data = manifest_member(name, manifest)
    tar.addfile(info, io.BytesIO(data))


def read_manifest(path: str, name: str) -> dict:
    """Pacotes 3.x trazem o manifesto no início; nos 2.x ele está no fim e o pacote é lido por inteiro."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"Pacote não encontrado: {path}")
    try:
        with open_package(path) as tar:
            for member in tar:
                if member.name == name:
                    return json.loads(tar.extractfile(member).read().decode("utf-8"))
    except tarfile.ReadError:
        pass
    return {}


def verify_package(path: str):
    """Descompacta tudo em memória para garantir que o pacote pode ser lido de volta."""
    with open_package(path) as tar:
        for member in tar:
            if member.isfile():
                stream = tar.extractfile(member)
                while stream.read(CHUNK):
                    pass


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fp:
        for chunk in iter(lambda: fp.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def deliver_package(package: str, destinations: List[str], filename: str, security) -> Tuple[List[str], List[str]]:
    """
    Copia o pacote para cada destino e confere a cópia relendo o arquivo gravado.

    Retorna (caminhos gravados, problemas). Se nenhum destino funcionar, guarda uma cópia em C:\\backup.
    """
    verify_package(package)
    expected = sha256_file(package)

    def deliver(folder: str) -> str:
        os.makedirs(folder, exist_ok=True)
        final_path = os.path.join(folder, filename)
        partial = final_path + ".tmp"
        try:
            shutil.copyfile(package, partial)
            if sha256_file(partial) != expected:
                raise IOError("a cópia gravada ficou diferente do original")
            os.replace(partial, final_path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.remove(partial)
            raise
        security.apply_ntfs_protection(final_path)
        return final_path

    paths, problems = [], []
    for folder in destinations:
        try:
            paths.append(deliver(folder))
        except Exception as exc:
            logging.error("Falha ao gravar em %s: %s", folder, exc)
            problems.append(f"Destino '{folder}' falhou: {exc}")

    if not paths:
        try:
            path = deliver(CONTINGENCY_DIR)
        except Exception as exc:
            raise IOError("Nenhum destino aceitou o backup. " + " | ".join(problems + [f"'{CONTINGENCY_DIR}': {exc}"]))
        paths.append(path)
        problems.append(f"O backup foi guardado na pasta de emergência {CONTINGENCY_DIR}.")
    return paths, problems
