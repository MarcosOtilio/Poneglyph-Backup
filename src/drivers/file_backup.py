import contextlib
import hashlib
import logging
import os
import re
import shutil
import stat
import tarfile
import time
from datetime import datetime, timedelta
from typing import Dict, List

import zstandard as zstd

from src.core.paths import file_package_name
from src.core.security import SecurityManager
from src.storage.package import CHUNK, deliver_package, manifest_member, open_package, read_manifest, write_package

MANIFEST_NAME = "PONEGLYPH-FILE-MANIFEST.json"
PACKAGE_NAME = re.compile(r"^poneglyph_files_(.+)_(\d{8}_\d{6})_(full|incremental)\.pgb-files$")
# Sem um novo completo, uma cadeia de incrementais cresceria para sempre e a limpeza nunca teria o que apagar.
MAX_CHAIN_AGE = timedelta(days=35)


class _PackingReader:
    """Entrega ao TAR exatamente `size` bytes e calcula o hash do que foi gravado, mesmo se o arquivo mudar."""

    def __init__(self, fp, size: int):
        self.fp, self.left = fp, size
        self.digest = hashlib.sha256()
        self.error = ""

    def read(self, count: int = -1) -> bytes:
        count = self.left if count < 0 else min(count, self.left)
        data = b""
        if not self.error:
            try:
                data = self.fp.read(count)
            except OSError as exc:
                self.error = str(exc)
            if len(data) < count and not self.error:
                self.error = "o arquivo diminuiu durante a leitura"
        data += b"\0" * (count - len(data))
        self.left -= count
        self.digest.update(data)
        return data


class FileBackupEngine:
    """Backup completo ou incremental de arquivos e pastas em pacotes .pgb-files (TAR + Zstandard)."""

    def __init__(self):
        self.security = SecurityManager()
        self.problems: List[str] = []
        self.backup_type = ""

    @staticmethod
    def calculate_sha256(filepath: str) -> str:
        digest = hashlib.sha256()
        with open(filepath, "rb") as fp:
            for chunk in iter(lambda: fp.read(CHUNK), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def read_manifest(self, path: str) -> dict:
        return read_manifest(path, MANIFEST_NAME)

    # ------------------------------------------------------------------ cadeias

    @staticmethod
    def discover_restore_points(directory: str, profile_names: List[str] = None) -> Dict[str, List[dict]]:
        """
        Agrupa os pacotes da pasta em cadeias: um completo e os incrementais seguintes do mesmo perfil.

        Usa só os nomes dos arquivos, então é rápido mesmo com pacotes grandes.
        """
        if not os.path.isdir(directory):
            raise FileNotFoundError(f"Pasta não encontrada: {directory}")

        wanted = None if profile_names is None else {file_package_name(n) for n in profile_names}
        packages = []
        for name in os.listdir(directory):
            match = PACKAGE_NAME.match(name)
            if not match or (wanted is not None and match.group(1) not in wanted):
                continue
            try:
                when = datetime.strptime(match.group(2), "%Y%m%d_%H%M%S")
            except ValueError:
                continue
            packages.append({
                "package_path": os.path.join(directory, name),
                "filename": name,
                "profile": match.group(1),
                "backup_type": match.group(3),
                "stamp": match.group(2),
                "timestamp": when.timestamp(),
            })
        # No mesmo segundo, o completo vem antes do incremental.
        packages.sort(key=lambda p: (p["profile"], p["stamp"], p["backup_type"] != "full"))

        chains: Dict[str, List[dict]] = {}
        current = {}
        for package in packages:
            profile = package["profile"]
            if package["backup_type"] == "full" or profile not in current:
                current[profile] = f"{profile}|{package['stamp']}"
            package["chain_id"] = current[profile]
            chains.setdefault(current[profile], []).append(package)
        return chains

    def _find_base(self, destinations: List[str], profile_name: str, now: datetime) -> dict:
        """
        Manifesto do último pacote do perfil, se ele servir de base para um incremental.

        Todo destino acessível precisa ter a cadeia inteira; senão a restauração a partir dele falharia.
        """
        latest = []
        for dest in destinations:
            if not os.path.isdir(dest):
                continue
            chains = list(self.discover_restore_points(dest, [profile_name]).values())
            latest.append(chains[-1] if chains else [])
        if not latest or not latest[0]:
            return {}
        names = [p["filename"] for p in latest[0]]
        if any([p["filename"] for p in chain] != names for chain in latest[1:]):
            logging.info("Os destinos não têm a mesma sequência de backups. Será feito um completo.")
            return {}
        first, last = latest[0][0], latest[0][-1]
        if first["backup_type"] != "full" or now - datetime.fromtimestamp(first["timestamp"]) > MAX_CHAIN_AGE:
            return {}
        manifest = self.read_manifest(last["package_path"])
        # Versões 2.x podiam encadear o incremental no backup de outro perfil.
        if manifest.get("chain_id") != f"full_chain_{first['stamp']}":
            return {}
        return manifest

    # ------------------------------------------------------------------- backup

    @staticmethod
    def _label_sources(sources: List[str]) -> List[tuple]:
        """Dá a cada origem uma pasta própria no pacote; origens de mesmo nome não podem se sobrescrever."""
        if len(sources) == 1:
            return [(sources[0], "")]
        labeled, used = [], set()
        for source in sources:
            base = os.path.basename(source.rstrip("\\/")) or source[0]
            label, n = base, 2
            while label.lower() in used:
                label, n = f"{base} ({n})", n + 1
            used.add(label.lower())
            labeled.append((source, label))
        return labeled

    def _scan(self, source: str, label: str, skip_dirs: set):
        """Gera (caminho, caminho no pacote) de cada arquivo da origem."""
        if os.path.isfile(source):
            yield source, label or os.path.basename(source)
            return

        def on_error(exc):
            # Junções antigas do Windows ("Application Data" etc.) negam acesso de propósito.
            with contextlib.suppress(OSError):
                if getattr(os.lstat(exc.filename), "st_reparse_tag", 0) == stat.IO_REPARSE_TAG_MOUNT_POINT:
                    return
            self.problems.append(f"Pasta inacessível: {exc.filename} ({exc.strerror})")

        for root, _dirs, files in os.walk(source, onerror=on_error):
            inside_destination = os.path.normcase(os.path.abspath(root)) in skip_dirs
            for name in files:
                # O destino pode estar dentro da origem: não fazer backup dos próprios backups.
                if inside_destination and name.startswith("poneglyph_"):
                    continue
                path = os.path.join(root, name)
                rel = os.path.relpath(path, source).replace("\\", "/")
                yield path, f"{label}/{rel}" if label else rel

    def _pack_file(self, tar: tarfile.TarFile, path: str, rel: str, last: dict) -> dict:
        """Grava o arquivo no pacote se for novo ou tiver mudado. Retorna a entrada dele no manifesto."""
        try:
            info = os.stat(path)
            if last and info.st_size == last["size"]:
                if info.st_mtime == last["mtime"]:
                    return last
                if self.calculate_sha256(path) == last["sha256"]:
                    return dict(last, mtime=info.st_mtime)
            fp = open(path, "rb")
        except OSError as exc:
            self.problems.append(f"Arquivo não copiado: {path} ({exc.strerror or exc})")
            return last  # a versão do backup anterior continua restaurável

        with fp:
            info = os.fstat(fp.fileno())
            member = tarfile.TarInfo(rel)
            member.size, member.mtime = info.st_size, info.st_mtime
            reader = _PackingReader(fp, info.st_size)
            tar.addfile(member, reader)
        if reader.error:
            self.problems.append(f"Arquivo não copiado por inteiro: {path} ({reader.error})")
            return last
        return {"size": info.st_size, "mtime": info.st_mtime, "sha256": reader.digest.hexdigest()}

    @staticmethod
    def _working_folder(destinations: List[str]) -> str:
        for dest in destinations:
            with contextlib.suppress(OSError):
                os.makedirs(dest, exist_ok=True)
                probe = os.path.join(dest, "poneglyph_teste.tmp")
                with open(probe, "wb"):
                    pass
                os.remove(probe)
                return dest
        raise OSError("Nenhum destino está acessível para gravação: " + ", ".join(destinations))

    def execute_backup(
        self,
        sources: List[str] = None,
        destinations: List[str] = None,
        backup_type: str = "full",
        profile_name: str = "files",
        compression_level: int = 3,
        source_dir: str = None,
        threads: int = 1,
    ) -> List[str]:
        """
        Grava o pacote em cada destino e retorna os caminhos.

        O que ficou de fora é listado em self.problems; self.backup_type diz se o incremental virou completo.
        """
        self.problems = []
        sources = [os.path.abspath(s) for s in (sources or ([source_dir] if source_dir else []))]
        if not sources:
            raise ValueError("Escolha pelo menos uma pasta ou arquivo de origem.")
        if not destinations:
            raise ValueError("Escolha pelo menos um destino.")
        if not any(os.path.exists(s) for s in sources):
            raise FileNotFoundError("Nenhuma das origens foi encontrada: " + ", ".join(sources))

        timestamp = time.time()
        now = datetime.fromtimestamp(timestamp)
        stamp = now.strftime("%Y%m%d_%H%M%S")
        base = self._find_base(destinations, profile_name, now) if backup_type == "incremental" else {}
        self.backup_type = backup_type = "incremental" if base else "full"
        last_files = base.get("files", {})

        manifest = {
            "backup_id": f"{'inc' if base else 'full'}_{stamp}",
            "chain_id": base["chain_id"] if base else f"full_chain_{stamp}",
            "backup_type": backup_type,
            "timestamp": timestamp,
            "profile": profile_name,
            "files": {},
        }
        skip_dirs = {os.path.normcase(os.path.abspath(d)) for d in destinations}
        filename = f"poneglyph_files_{file_package_name(profile_name)}_{stamp}_{backup_type}.pgb-files"
        folder = self._working_folder(destinations)
        body = os.path.join(folder, filename + ".body.tmp")
        package = os.path.join(folder, filename + ".package.tmp")
        try:
            with write_package(body, compression_level, threads) as tar:
                for source, label in self._label_sources(sources):
                    if not os.path.exists(source):
                        self.problems.append(f"Origem não encontrada: {source}")
                        manifest["files"].update(
                            {k: v for k, v in last_files.items() if label and (k == label or k.startswith(label + "/"))}
                        )
                        continue
                    for path, rel in self._scan(source, label, skip_dirs):
                        entry = self._pack_file(tar, path, rel, last_files.get(rel, {}))
                        if entry:
                            manifest["files"][rel] = entry

            # O manifesto só fica pronto agora, mas vai na frente para ser lido sem percorrer o pacote todo.
            # Quadros Zstandard concatenados formam um único TAR válido.
            info, data = manifest_member(MANIFEST_NAME, manifest)
            head = info.tobuf() + data + b"\0" * (-len(data) % tarfile.BLOCKSIZE)
            with open(package, "wb") as out, open(body, "rb") as src:
                out.write(zstd.ZstdCompressor(level=3, write_checksum=True).compress(head))
                shutil.copyfileobj(src, out, CHUNK)
            os.remove(body)

            paths, problems = deliver_package(package, destinations, filename, self.security)
            self.problems += problems
            return paths
        finally:
            for path in (body, package):
                with contextlib.suppress(OSError):
                    os.remove(path)

    # ------------------------------------------------------------------ restore

    def execute_restore(self, target_package_path: str, packages_dir: str, destination_dir: str, status_callback=None):
        """
        Restaura os arquivos como estavam no ponto escolhido e confere cada um pelo hash.

        Percorre a cadeia do mais novo para o mais antigo, gravando só a versão certa de cada arquivo.
        """
        manifest = self.read_manifest(target_package_path)
        if "files" not in manifest:
            raise ValueError("O pacote escolhido não tem um índice de arquivos válido.")

        target_name = os.path.basename(target_package_path)
        chain = next(
            (c for c in self.discover_restore_points(packages_dir).values() if any(p["filename"] == target_name for p in c)),
            None,
        )
        if chain is None:
            raise ValueError("O pacote escolhido não está na pasta informada.")
        chain = chain[: [p["filename"] for p in chain].index(target_name) + 1]

        root = os.path.realpath(destination_dir)
        os.makedirs(root, exist_ok=True)
        pending = {name: entry["sha256"] for name, entry in manifest["files"].items()}
        restored, errors, correct = set(), [], 0
        partial = os.path.join(root, "poneglyph_restore.tmp")

        try:
            for index, package in enumerate(reversed(chain), 1):
                if not pending:
                    break
                if status_callback:
                    status_callback("PROGRESS", f"Restaurando: pacote {index} de {len(chain)}")
                try:
                    with open_package(package["package_path"]) as tar:
                        for member in tar:
                            if not member.isfile() or member.name not in pending:
                                continue
                            path = os.path.realpath(os.path.join(root, member.name))
                            if os.path.commonpath([root, path]) != root:
                                errors.append(f"{member.name}: caminho fora da pasta de destino")
                                del pending[member.name]
                                continue
                            digest = hashlib.sha256()
                            try:
                                with open(partial, "wb") as out:
                                    stream = tar.extractfile(member)
                                    for chunk in iter(lambda: stream.read(CHUNK), b""):
                                        digest.update(chunk)
                                        out.write(chunk)
                                matches = digest.hexdigest() == pending[member.name]
                                # Se não confere, guarda mesmo assim e continua procurando a versão certa.
                                if matches or member.name not in restored:
                                    os.makedirs(os.path.dirname(path), exist_ok=True)
                                    os.replace(partial, path)
                                    os.utime(path, (member.mtime, member.mtime))
                                    restored.add(member.name)
                                if matches:
                                    correct += 1
                                    del pending[member.name]
                            except OSError as exc:
                                errors.append(f"{member.name}: {exc.strerror or exc}")
                                del pending[member.name]
                except (tarfile.TarError, zstd.ZstdError, EOFError) as exc:
                    errors.append(f"Pacote danificado {package['filename']}: {exc}")
        finally:
            with contextlib.suppress(OSError):
                os.remove(partial)

        errors += [
            f"{name}: " + ("restaurado, mas o conteúdo difere do registrado" if name in restored else "não encontrado nos pacotes")
            for name in pending
        ]
        if errors:
            extra = f"\n... e mais {len(errors) - 50}" if len(errors) > 50 else ""
            raise RuntimeError(
                f"{correct} de {len(manifest['files'])} arquivos restaurados corretamente. "
                "Problemas:\n" + "\n".join(errors[:50]) + extra
            )
