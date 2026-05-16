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

    def save_backup(self, source_file_path: str, database_name: str, destinations: List[str]) -> List[str]:
        if not os.path.exists(source_file_path):
            raise FileNotFoundError(f"Source de backup não encontrado: {source_file_path}")

        # Regra Estrita de Nomenclatura ISO8601 exigida no SDD
        timestamp_iso8601 = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"poneglyph_{database_name}_{timestamp_iso8601}.pgb"
        
        final_paths = []

        # Instancia compressão temporária no próprio diretório de origem (evitando saturar disco C:)
        temp_pgb_path = source_file_path + ".pgb.tmp"
        logging.info(f"Stream ZSTD inicializado (Level 3 - Balanceado). Alvo temporário: {temp_pgb_path}")
        
        try:
            # Compressão em Stream economiza RAM durante dumps de multi-terabytes
            cctx = zstd.ZstdCompressor(level=3)
            with open(source_file_path, 'rb') as f_in:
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
            logging.error(f"Falha de I/O na montagem do envelope ZSTD: {e}")
            raise
        finally:
            # Housekeeping restrito e limpeza dos temporários independentemente do sucesso
            if os.path.exists(temp_pgb_path):
                os.remove(temp_pgb_path)
            if os.path.exists(source_file_path):
                os.remove(source_file_path)
                
        return final_paths

    def extract_backup(self, pgb_path: str, output_dir: str) -> str:
        """Pipeline reverso: Decomprime um pacote fechado Poneglyph (.pgb) de volta ao formato bruto (.bak)."""
        if not os.path.exists(pgb_path):
            raise FileNotFoundError(f"Pacote PGB Inacessível: {pgb_path}")
            
        filename = os.path.basename(pgb_path).replace(".pgb", ".bak")
        temp_bak_path = os.path.join(output_dir, filename)
        
        logging.info(f"Revertendo blindagem ZSTD: '{pgb_path}' -> '{temp_bak_path}'")
        try:
            dctx = zstd.ZstdDecompressor()
            with open(pgb_path, 'rb') as f_in:
                with open(temp_bak_path, 'wb') as f_out:
                    dctx.copy_stream(f_in, f_out)
            logging.info("Reversão concluída com sucesso. Payload T-SQL exposto.")
            return temp_bak_path
        except Exception as e:
            logging.error(f"Falha de integridade durante a extração ZSTD: {e}")
            if os.path.exists(temp_bak_path):
                try: os.remove(temp_bak_path)
                except: pass
            raise Exception(f"Falha na descompressão do pacote: O arquivo pode estar corrompido ou inacessível. Detalhe: {e}")
