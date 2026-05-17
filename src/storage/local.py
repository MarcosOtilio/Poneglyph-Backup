import os
import shutil
import logging
import json
import io
import tarfile
from datetime import datetime
from typing import List
import zstandard as zstd
from src.storage.base import BaseStorageEngine
from src.core.security import SecurityManager

PONEGLYPH_MANIFEST_NAME = "PONEGLYPH-MANIFEST.json"
MONGODUMP_ARCHIVE_MAGIC = (b"\x6d\xe2\x99\x81", b"\x81\x99\xe2\x6d")

class LocalStorageEngine(BaseStorageEngine):
    """
    Storage Engine local e de Redes Mapeadas (SMB). 
    Envelopa nativamente com compressão ZSTD formatado como Poneglyph Backup Package (.pgb).
    """
    def __init__(self):
        self.security = SecurityManager()

    def save_backup(
        self,
        source_files: List[str],
        base_name: str,
        destinations: List[str],
        extras: List[str] = None,
        engine_type: str = "SQL Server",
        database_names: List[str] = None
    ) -> List[str]:
        if extras is None: extras = []
        if database_names is None: database_names = []
        if not source_files:
            raise FileNotFoundError("Nenhum source de backup fornecido para compactação.")
            
        for f in source_files:
            if not os.path.exists(f):
                raise FileNotFoundError(f"Source de backup não encontrado: {f}")

        # Regra Estrita de Nomenclatura ISO8601 exigida no SDD
        timestamp_iso8601 = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"poneglyph_{base_name}_{timestamp_iso8601}.pgb"
        final_paths = []

        # Pega a pasta base do primeiro source pra jogar os arquivos temporários do tar
        base_temp_dir = os.path.dirname(source_files[0])
        temp_tar_path = os.path.join(base_temp_dir, f"poneglyph_{base_name}_temp.tar")
        temp_pgb_path = os.path.join(base_temp_dir, f"poneglyph_{base_name}_temp.pgb.tmp")
        
        logging.info("Envelopando dumps primários e arquivos extras em estrutura TAR não-comprimida...")
        try:
            with tarfile.open(temp_tar_path, "w") as tar:
                payloads = []
                for sf in source_files:
                    payload_name = os.path.basename(sf)
                    tar.add(sf, arcname=payload_name)
                    payloads.append({
                        "filename": payload_name,
                        "engine": engine_type,
                        "database": database_names[len(payloads)] if len(payloads) < len(database_names) else ""
                    })

                manifest = {
                    "format": "Poneglyph Backup Package",
                    "manifest_version": 1,
                    "created_at": datetime.now().isoformat(timespec="seconds"),
                    "engine": engine_type,
                    "databases": database_names,
                    "payloads": payloads
                }
                manifest_bytes = json.dumps(manifest, ensure_ascii=False).encode("utf-8")
                manifest_info = tarfile.TarInfo(PONEGLYPH_MANIFEST_NAME)
                manifest_info.size = len(manifest_bytes)
                tar.addfile(manifest_info, io.BytesIO(manifest_bytes))

                for extra in extras:
                    if os.path.exists(extra):
                        # Se for arquivo ou pasta, o tar lida recursivamente
                        tar.add(extra, arcname=f"Arquivos Adicionais/{os.path.basename(extra)}")
                    else:
                        logging.warning(f"Caminho extra não encontrado e ignorado: {extra}")

            logging.info(f"Stream ZSTD inicializado (Level 3 - Balanceado). Alvo temporário: {temp_pgb_path}")
            cctx = zstd.ZstdCompressor(level=3)
            with open(temp_tar_path, 'rb') as f_in:
                with open(temp_pgb_path, 'wb') as f_out:
                    cctx.copy_stream(f_in, f_out)
                    
            logging.info("Compressão finalizada. Injetando mascaramento de extensão .pgb e propagando...")

            # Propagação I/O para N diretórios (Disco mecânico primário, HD Externo, SMB)
            for dest_dir in destinations:
                success = False
                try:
                    if not os.path.exists(dest_dir):
                        os.makedirs(dest_dir, exist_ok=True)
                    
                    final_path = os.path.join(dest_dir, filename)
                    shutil.copy2(temp_pgb_path, final_path)
                    
                    # Chamada de Blindagem Win32 API (Ransomware Proof)
                    self.security.apply_ntfs_protection(final_path)
                    final_paths.append(final_path)
                    logging.info(f"Transporte de pacote protegido alocado em: {final_path}")
                    success = True
                except Exception as e:
                    logging.error(f"Falha de I/O no destino primário '{dest_dir}': {e}. Acionando REDUNDÂNCIA de contingência...")
                
                # Se falhou o destino primário, salva na pasta C:\\backup como contingência
                if not success:
                    try:
                        fallback_dir = "C:\\backup"
                        if not os.path.exists(fallback_dir):
                            os.makedirs(fallback_dir, exist_ok=True)
                        
                        fallback_path = os.path.join(fallback_dir, filename)
                        shutil.copy2(temp_pgb_path, fallback_path)
                        
                        # Blindagem de contingência
                        self.security.apply_ntfs_protection(fallback_path)
                        final_paths.append(fallback_path)
                        logging.warning(f"🔥 REDUNDÂNCIA ATIVADA: Backup de contingência salvo com sucesso em: {fallback_path}")
                    except Exception as fallback_err:
                        logging.error(f"Erro catastrófico: Falha de escrita no destino primário E na redundância em 'C:\\backup': {fallback_err}")
                        raise Exception(f"Falha total de armazenamento no destino primário '{dest_dir}' e na contingência em 'C:\\backup'.")
                
        except Exception as e:
            logging.error(f"Falha de I/O na montagem do envelope TAR/ZSTD: {e}")
            raise
        finally:
            # Housekeeping restrito e limpeza dos temporários independentemente do sucesso
            if os.path.exists(temp_tar_path):
                os.remove(temp_tar_path)
            if os.path.exists(temp_pgb_path):
                os.remove(temp_pgb_path)
            for sf in source_files:
                if os.path.exists(sf):
                    try: os.remove(sf)
                    except: pass
        return final_paths

    def read_manifest(self, pgb_path: str) -> dict:
        """Lê metadados seguros do pacote sem extrair payloads de banco."""
        if not os.path.exists(pgb_path):
            raise FileNotFoundError(f"Pacote PGB Inacessível: {pgb_path}")

        temp_tar_path = os.path.join(os.path.dirname(pgb_path), "temp_manifest_read.tar")
        try:
            dctx = zstd.ZstdDecompressor()
            with open(pgb_path, 'rb') as f_in:
                with open(temp_tar_path, 'wb') as f_out:
                    dctx.copy_stream(f_in, f_out)

            with tarfile.open(temp_tar_path, "r") as tar:
                try:
                    member = tar.getmember(PONEGLYPH_MANIFEST_NAME)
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
                try: os.remove(temp_tar_path)
                except: pass

    @staticmethod
    def detect_payload_engine(payload_path: str) -> str:
        """Detecta assinaturas conhecidas para impedir restore no motor errado."""
        with open(payload_path, "rb") as f:
            header = f.read(4)
        if header in MONGODUMP_ARCHIVE_MAGIC:
            return "MongoDB"
        return "Unknown"

    def extract_backup(self, pgb_path: str, output_dir: str) -> List[str]:
        """Pipeline reverso: Decomprime um pacote fechado Poneglyph (.pgb) e extrai todos os bancos (.bak)."""
        if not os.path.exists(pgb_path):
            raise FileNotFoundError(f"Pacote PGB Inacessível: {pgb_path}")
            
        temp_tar_path = os.path.join(output_dir, "temp_extract.tar")
        final_bak_path = None
        
        logging.info(f"Revertendo blindagem ZSTD: '{pgb_path}' -> '{temp_tar_path}'")
        try:
            dctx = zstd.ZstdDecompressor()
            with open(pgb_path, 'rb') as f_in:
                with open(temp_tar_path, 'wb') as f_out:
                    dctx.copy_stream(f_in, f_out)
            
            logging.info("Reversão ZSTD concluída. Lendo contêiner TAR para extrair os Payloads T-SQL...")
            import tarfile
            extracted_files = []
            try:
                with tarfile.open(temp_tar_path, "r") as tar:
                    bak_members = [m for m in tar.getmembers() if m.name.endswith(".bak")]
                        
                    if not bak_members:
                        raise Exception("O pacote PGB não contém nenhum payload Válido (.bak).")
                        
                    for member in bak_members:
                        tar.extract(member, path=output_dir)
                        extracted_files.append(os.path.join(output_dir, member.name))
                        
            except tarfile.ReadError:
                # Retrocompatibilidade: Se não for um TAR, trata como um dump Raw ZSTD antigo (v1.0)
                logging.info("Pacote v1.0 Legacy detectado (Sem container TAR). Restaurando stream bruto.")
                filename = os.path.basename(pgb_path).replace(".pgb", ".bak")
                final_bak_path = os.path.join(output_dir, filename)
                shutil.move(temp_tar_path, final_bak_path)
                extracted_files.append(final_bak_path)
                
            logging.info(f"Reversão concluída com sucesso. {len(extracted_files)} payload(s) exposto(s).")
            return extracted_files
        except Exception as e:
            logging.error(f"Falha de integridade durante a extração ZSTD: {e}")
            raise Exception(f"Falha na descompressão do pacote: O arquivo pode estar corrompido ou inacessível. Detalhe: {e}")
        finally:
            if os.path.exists(temp_tar_path):
                try: os.remove(temp_tar_path)
                except: pass
