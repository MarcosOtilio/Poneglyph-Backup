import os
import shutil
import logging
from datetime import datetime
from typing import List
import zstandard as zstd
from src.storage.base import BaseStorageEngine
from src.core.security import SecurityManager

class LocalStorageEngine(BaseStorageEngine):
    """
    Storage Engine local e de Redes Mapeadas (SMB). 
    Envelopa nativamente com compressão ZSTD formatado como Poneglyph Backup Package (.pgb).
    """
    def __init__(self):
        self.security = SecurityManager()

    def save_backup(self, source_file_path: str, database_name: str, destinations: List[str], extras: List[str] = None) -> List[str]:
        if extras is None: extras = []
        if not os.path.exists(source_file_path):
            raise FileNotFoundError(f"Source de backup não encontrado: {source_file_path}")

        # Regra Estrita de Nomenclatura ISO8601 exigida no SDD
        timestamp_iso8601 = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"poneglyph_{database_name}_{timestamp_iso8601}.pgb"
        final_paths = []

        temp_tar_path = source_file_path + ".tar"
        temp_pgb_path = source_file_path + ".pgb.tmp"
        
        logging.info("Envelopando dump primário e arquivos extras em estrutura TAR não-comprimida...")
        try:
            import tarfile
            with tarfile.open(temp_tar_path, "w") as tar:
                tar.add(source_file_path, arcname=os.path.basename(source_file_path))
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
                try:
                    if not os.path.exists(dest_dir):
                        os.makedirs(dest_dir, exist_ok=True)
                except OSError as e:
                    logging.error(f"Local de destino inacessível ou falha de permissão: {dest_dir}. Erro: {e}")
                    raise Exception(f"Local de destino inacessível: {dest_dir}. Verifique as permissões de acesso da rede ou se o disco externo está conectado.")
                
                final_path = os.path.join(dest_dir, filename)
                shutil.copy2(temp_pgb_path, final_path)
                
                # Chamada de Blindagem Win32 API (Ransomware Proof)
                self.security.apply_ntfs_protection(final_path)
                final_paths.append(final_path)
                logging.info(f"Transporte de pacote protegido alocado em: {final_path}")
                
        except Exception as e:
            logging.error(f"Falha de I/O na montagem do envelope TAR/ZSTD: {e}")
            raise
        finally:
            # Housekeeping restrito e limpeza dos temporários independentemente do sucesso
            if os.path.exists(temp_tar_path):
                os.remove(temp_tar_path)
            if os.path.exists(temp_pgb_path):
                os.remove(temp_pgb_path)
            if os.path.exists(source_file_path):
                os.remove(source_file_path)
                
        return final_paths

    def extract_backup(self, pgb_path: str, output_dir: str) -> str:
        """Pipeline reverso: Decomprime um pacote fechado Poneglyph (.pgb) de volta ao formato bruto (.bak)."""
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
            
            logging.info("Reversão ZSTD concluída. Lendo contêiner TAR para extrair o Payload T-SQL...")
            import tarfile
            try:
                with tarfile.open(temp_tar_path, "r") as tar:
                    bak_member = next((m for m in tar.getmembers() if m.name.endswith(".bak")), None)
                    if not bak_member:
                        raise Exception("O pacote PGB não contém um payload SQL Válido (.bak).")
                    tar.extract(bak_member, path=output_dir)
                    final_bak_path = os.path.join(output_dir, bak_member.name)
            except tarfile.ReadError:
                # Retrocompatibilidade: Se não for um TAR, trata como um dump Raw ZSTD antigo (v1.0)
                logging.info("Pacote v1.0 Legacy detectado (Sem container TAR). Restaurando stream bruto.")
                filename = os.path.basename(pgb_path).replace(".pgb", ".bak")
                final_bak_path = os.path.join(output_dir, filename)
                shutil.move(temp_tar_path, final_bak_path)
                
            logging.info("Reversão concluída com sucesso. Payload T-SQL exposto.")
            return final_bak_path
        except Exception as e:
            logging.error(f"Falha de integridade durante a extração ZSTD: {e}")
            raise Exception(f"Falha na descompressão do pacote: O arquivo pode estar corrompido ou inacessível. Detalhe: {e}")
        finally:
            if os.path.exists(temp_tar_path):
                try: os.remove(temp_tar_path)
                except: pass
