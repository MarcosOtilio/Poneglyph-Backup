import os
import io
import json
import time
import hashlib
import logging
import tarfile
from datetime import datetime
from typing import List, Dict, Tuple
import zstandard as zstd
from src.core.security import SecurityManager

class FileBackupEngine:
    """
    Motor isolado para Backup e Restauração de Arquivos e Pastas.
    Utiliza compressão TAR + ZSTD em alto nível com suporte a Backups Incrementais Híbridos.
    """
    def __init__(self):
        self.security = SecurityManager()

    @staticmethod
    def calculate_sha256(filepath: str) -> str:
        """Calcula de forma eficiente (em pedaços) o Hash SHA-256 de um arquivo."""
        sha256 = hashlib.sha256()
        try:
            with open(filepath, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    sha256.update(chunk)
            return sha256.hexdigest()
        except OSError as e:
            logging.error(f"Erro ao calcular SHA-256 para {filepath}: {e}")
            raise

    def read_manifest(self, pgb_files_path: str) -> dict:
        """Lê o arquivo de estado PONEGLYPH-FILE-MANIFEST.json embutido no pacote sem descompactar tudo."""
        if not os.path.exists(pgb_files_path):
            raise FileNotFoundError(f"Pacote PGB-Files Inacessível: {pgb_files_path}")

        temp_tar_path = os.path.join(os.path.dirname(pgb_files_path), "temp_manifest_file_read.tar")
        try:
            dctx = zstd.ZstdDecompressor()
            with open(pgb_files_path, 'rb') as f_in:
                with open(temp_tar_path, 'wb') as f_out:
                    dctx.copy_stream(f_in, f_out)

            with tarfile.open(temp_tar_path, "r") as tar:
                try:
                    member = tar.getmember("PONEGLYPH-FILE-MANIFEST.json")
                except KeyError:
                    return {}

                manifest_file = tar.extractfile(member)
                if not manifest_file:
                    return {}
                return json.loads(manifest_file.read().decode("utf-8"))
        except tarfile.ReadError:
            return {}
        finally:
            if os.path.exists(temp_tar_path):
                try:
                    os.remove(temp_tar_path)
                except Exception:
                    pass

    def find_latest_manifest(self, destination_dirs: List[str]) -> Tuple[dict, str]:
        """
        Varre os diretórios de destino para encontrar o pacote .pgb-files mais recente,
        retornando seu manifesto e o caminho físico do pacote.
        """
        packages = []
        for dest in destination_dirs:
            if not os.path.exists(dest):
                continue
            for f in os.listdir(dest):
                if f.endswith(".pgb-files"):
                    full_path = os.path.join(dest, f)
                    try:
                        manifest = self.read_manifest(full_path)
                        if manifest and "chain_id" in manifest and "timestamp" in manifest:
                            packages.append((manifest, full_path))
                    except Exception as e:
                        logging.warning(f"Ignorando pacote {f} com erro no manifesto: {e}")
        
        if not packages:
            return {}, ""
            
        # Ordena pelo timestamp decrescente (mais recente primeiro)
        packages.sort(key=lambda x: x[0]["timestamp"], reverse=True)
        return packages[0]

    def _process_single_file(self, filepath: str, rel_path: str, backup_type: str, last_manifest_files: dict, new_manifest: dict, files_to_pack: list):
        try:
            current_size = os.path.getsize(filepath)
            current_mtime = os.path.getmtime(filepath)
        except OSError as e:
            logging.warning(f"Arquivo ilegível/inacessível ignorado: {filepath}. Erro: {e}")
            return

        should_pack = False
        file_sha256 = ""

        if backup_type == "full":
            should_pack = True
        else:
            # Lógica Incremental Híbrida (Heurística)
            if rel_path in last_manifest_files:
                last_file_state = last_manifest_files[rel_path]
                last_size = last_file_state.get("size")
                last_mtime = last_file_state.get("mtime")
                last_sha256 = last_file_state.get("sha256")

                # Passo Rápido
                if current_size == last_size and current_mtime == last_mtime:
                    should_pack = False
                    file_sha256 = last_sha256
                else:
                    # Passo Seguro (Tira-teima)
                    file_sha256 = self.calculate_sha256(filepath)
                    if file_sha256 != last_sha256:
                        should_pack = True
                    else:
                        should_pack = False
            else:
                # Arquivo novo
                should_pack = True

        # Calcula SHA-256 se for empacotado e ainda não calculado
        if should_pack and not file_sha256:
            file_sha256 = self.calculate_sha256(filepath)

        new_manifest["files"][rel_path] = {
            "size": current_size,
            "mtime": current_mtime,
            "sha256": file_sha256
        }

        if should_pack:
            files_to_pack.append((filepath, rel_path))

    def execute_backup(
        self,
        sources: List[str] = None,
        destinations: List[str] = None,
        backup_type: str = "full",
        profile_name: str = "files",
        compression_level: int = 15,
        source_dir: str = None
    ) -> List[str]:
        """
        Realiza o backup de arquivos (Full ou Incremental Híbrido) a partir de uma lista de origens.
        Empacota novos/modificados, cria o manifesto interno e aplica ACLs no destino.
        """
        if not sources and source_dir:
            sources = [source_dir]

        if not sources:
            raise ValueError("Pelo menos uma origem (pasta ou arquivo) deve ser fornecida.")
        if not destinations:
            raise ValueError("Pelo menos um destino de armazenamento deve ser fornecido.")

        sources = [os.path.abspath(s) for s in sources if os.path.exists(s)]
        if not sources:
            raise FileNotFoundError("Nenhuma das origens especificadas existe no disco.")

        timestamp = time.time()
        timestamp_str = datetime.fromtimestamp(timestamp).strftime("%Y%m%d_%H%M%S")

        last_manifest = {}
        last_package_path = ""
        
        if backup_type == "incremental":
            last_manifest, last_package_path = self.find_latest_manifest(destinations)
            if not last_manifest:
                logging.warning("Nenhum backup base encontrado. Revertendo para backup FULL.")
                backup_type = "full"

        if backup_type == "full":
            chain_id = f"full_chain_{timestamp_str}"
            backup_id = f"full_{timestamp_str}"
        else:
            chain_id = last_manifest["chain_id"]
            backup_id = f"inc_{timestamp_str}"

        logging.info(f"File Backup: {backup_type.upper()} | ID: {backup_id} | Cadeia: {chain_id}")

        new_manifest = {
            "backup_id": backup_id,
            "chain_id": chain_id,
            "backup_type": backup_type,
            "timestamp": timestamp,
            "files": {}
        }

        # Diretório temporário para a montagem do TAR
        base_temp_dir = destinations[0]
        if not os.path.exists(base_temp_dir):
            os.makedirs(base_temp_dir, exist_ok=True)

        temp_tar_path = os.path.join(base_temp_dir, f"poneglyph_files_{profile_name}_temp.tar")
        temp_pgb_path = os.path.join(base_temp_dir, f"poneglyph_files_{profile_name}_temp.pgb.tmp")

        files_to_pack = []
        last_manifest_files = last_manifest.get("files", {})

        # Varredura recursiva de arquivos nas origens
        for source in sources:
            if os.path.isdir(source):
                # Varre a pasta recursivamente
                for root, dirs, files in os.walk(source):
                    for file in files:
                        filepath = os.path.join(root, file)
                        if len(sources) == 1:
                            # Se for apenas uma origem pasta, comporta-se exatamente como antes
                            rel_path = os.path.relpath(filepath, source).replace("\\", "/")
                        else:
                            # O rel_path precisa preservar a pasta raiz para evitar conflitos na extração sequencial
                            rel_path = os.path.relpath(filepath, os.path.dirname(source)).replace("\\", "/")
                        self._process_single_file(filepath, rel_path, backup_type, last_manifest_files, new_manifest, files_to_pack)
            elif os.path.isfile(source):
                # Varre arquivo único
                filepath = source
                rel_path = os.path.basename(source)
                self._process_single_file(filepath, rel_path, backup_type, last_manifest_files, new_manifest, files_to_pack)

        # Criação do TAR e compressão ZSTD
        try:
            with tarfile.open(temp_tar_path, "w") as tar:
                for filepath, rel_path in files_to_pack:
                    tar.add(filepath, arcname=rel_path)
                
                # Injeta manifesto JSON autodescritivo na raiz do contêiner
                manifest_bytes = json.dumps(new_manifest, ensure_ascii=False, indent=4).encode("utf-8")
                manifest_info = tarfile.TarInfo("PONEGLYPH-FILE-MANIFEST.json")
                manifest_info.size = len(manifest_bytes)
                tar.addfile(manifest_info, io.BytesIO(manifest_bytes))

            logging.info(f"Stream ZSTD inicializado (Level {compression_level} - Alto).")
            cctx = zstd.ZstdCompressor(level=compression_level)
            with open(temp_tar_path, 'rb') as f_in:
                with open(temp_pgb_path, 'wb') as f_out:
                    cctx.copy_stream(f_in, f_out)

            final_paths = []
            filename = f"poneglyph_files_{profile_name}_{timestamp_str}_{backup_type}.pgb-files"

            for dest_dir in destinations:
                if not os.path.exists(dest_dir):
                    os.makedirs(dest_dir, exist_ok=True)
                
                final_path = os.path.join(dest_dir, filename)
                import shutil
                shutil.copy2(temp_pgb_path, final_path)
                
                # Aplica as ACLs NTFS anti-ransomware
                self.security.apply_ntfs_protection(final_path)
                final_paths.append(final_path)
                logging.info(f"Transporte de arquivo protegido concluído em: {final_path}")

            return final_paths

        finally:
            if os.path.exists(temp_tar_path):
                os.remove(temp_tar_path)
            if os.path.exists(temp_pgb_path):
                os.remove(temp_pgb_path)

    def discover_restore_points(self, directory: str) -> Dict[str, List[dict]]:
        """
        Escaneia um diretório e agrupa todos os pacotes .pgb-files por chain_id,
        ordenando-os de forma ascendente pelo timestamp.
        """
        if not os.path.exists(directory):
            raise FileNotFoundError(f"Diretório de descoberta não existe: {directory}")

        chains = {}
        for f in os.listdir(directory):
            if f.endswith(".pgb-files"):
                filepath = os.path.join(directory, f)
                try:
                    manifest = self.read_manifest(filepath)
                    if manifest and "chain_id" in manifest and "timestamp" in manifest:
                        chain_id = manifest["chain_id"]
                        if chain_id not in chains:
                            chains[chain_id] = []
                        chains[chain_id].append({
                            "package_path": filepath,
                            "filename": f,
                            "backup_id": manifest.get("backup_id", ""),
                            "chain_id": chain_id,
                            "backup_type": manifest.get("backup_type", "full"),
                            "timestamp": manifest["timestamp"]
                        })
                except Exception as e:
                    logging.warning(f"Ignorando pacote corrompido ou inválido no restore discovery {f}: {e}")

        # Ordenação cronológica de cada cadeia
        for chain_id in chains:
            chains[chain_id].sort(key=lambda x: x["timestamp"])

        return chains

    def execute_restore(self, target_package_path: str, packages_dir: str, destination_dir: str, status_callback=None):
        """
        Restaura de forma stateless um ponto de restauração selecionado.
        Extrai o backup Full base e sequencialmente aplica todos os incrementais da cadeia até a data alvo.
        """
        if not os.path.exists(target_package_path):
            raise FileNotFoundError(f"Pacote selecionado inexistente: {target_package_path}")

        target_manifest = self.read_manifest(target_package_path)
        if not target_manifest or "chain_id" not in target_manifest or "timestamp" not in target_manifest:
            raise ValueError("O pacote selecionado não possui um manifesto operacional válido.")

        chain_id = target_manifest["chain_id"]
        target_timestamp = target_manifest["timestamp"]

        chains = self.discover_restore_points(packages_dir)
        chain_packages = chains.get(chain_id, [])

        if not chain_packages:
            raise ValueError(f"Cadeia de backups {chain_id} ausente na pasta fornecida.")

        # Filtra e mantém apenas os pacotes da cadeia que sejam anteriores ou iguais à data alvo
        packages_to_restore = [pkg for pkg in chain_packages if pkg["timestamp"] <= target_timestamp]

        if not packages_to_restore or packages_to_restore[0]["backup_type"] != "full":
            raise ValueError("Não foi possível localizar o backup FULL fundador da cadeia selecionada.")

        logging.info(f"Disaster Recovery Stateless iniciado. Cadeia: {chain_id} | Total pacotes: {len(packages_to_restore)}")
        if status_callback:
            status_callback("PROGRESS", f"Iniciando extração sequencial de {len(packages_to_restore)} pacotes...")

        os.makedirs(destination_dir, exist_ok=True)

        for idx, pkg in enumerate(packages_to_restore):
            pkg_path = pkg["package_path"]
            pkg_type = pkg["backup_type"].upper()
            pkg_id = pkg["backup_id"]

            logging.info(f"Aplicando pacote [{idx+1}/{len(packages_to_restore)}]: {pkg_id} ({pkg_type})")
            if status_callback:
                status_callback("PROGRESS", f"Extraindo [{idx+1}/{len(packages_to_restore)}]: {pkg_id} ({pkg_type})...")

            temp_tar_path = os.path.join(destination_dir, f"temp_restore_{idx}.tar")
            try:
                # Reverte a compressão ZSTD
                dctx = zstd.ZstdDecompressor()
                with open(pkg_path, 'rb') as f_in:
                    with open(temp_tar_path, 'wb') as f_out:
                        dctx.copy_stream(f_in, f_out)

                # Extrai os membros do TAR sobrescrevendo os antigos (ignora o manifesto interno)
                with tarfile.open(temp_tar_path, "r") as tar:
                    members = [m for m in tar.getmembers() if m.name != "PONEGLYPH-FILE-MANIFEST.json"]
                    tar.extractall(path=destination_dir, members=members)

            except Exception as e:
                logging.error(f"Erro catastrófico ao restaurar pacote {pkg_id}: {e}")
                raise Exception(f"Restauração abortada por falha na extração de {pkg_id}: {e}")
            finally:
                if os.path.exists(temp_tar_path):
                    try:
                        os.remove(temp_tar_path)
                    except Exception:
                        pass

        logging.info("Restauração física de arquivos concluída com sucesso absoluto.")
        if status_callback:
            status_callback("STANDBY", "Restauração de arquivos concluída com sucesso.")
