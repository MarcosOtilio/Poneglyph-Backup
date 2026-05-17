import threading
import logging
import os
from datetime import datetime
from src.core.database import DatabaseManager
from src.core.scheduler import RetentionEngine
from src.drivers.sql_server import SQLServerBackupEngine
from src.drivers.mongo import MongoBackupEngine
from src.storage.local import LocalStorageEngine

class Orchestrator:
    """
    O Coração do Sistema. Opera como Singleton para garantir controle unificado de threads.
    Agora possui suporte a processamento em lote (Batch) de múltiplas conexões.
    """
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super(Orchestrator, cls).__new__(cls)
                    cls._instance._init_once()
        return cls._instance

    def _init_once(self):
        self.run_mutex = threading.Lock()
        self.db_manager = DatabaseManager()
        self.state_callback = None
        self.current_state = "STANDBY"

    def set_callback(self, callback_func):
        self.state_callback = callback_func

    def _change_state(self, new_state: str, message: str = ""):
        self.current_state = new_state
        logging.info(f"[Orquestrador] Mapeamento de Estado: {new_state} | {message}")
        if self.state_callback:
            self.state_callback(new_state, message)

    def force_gfs_cleanup_batch(self, connections: list):
        """Limpa de forma massiva as conexões listadas na entrada."""
        def task():
            if not self.run_mutex.acquire(blocking=False):
                self._change_state("ERROR", "Mutex Block: Outra transação I/O está bloqueando o acesso.")
                return
            try:
                engine = RetentionEngine()
                for conn_cfg in connections:
                    raw_dbs = conn_cfg.get('database', 'Desconhecido')
                    db_names = [d.strip() for d in raw_dbs.split(',') if d.strip()]
                    self._change_state("PROGRESS", f"[{conn_cfg.get('name')}] Varrendo Expurgos...")
                    
                    for db_name in db_names:
                        for dest in conn_cfg.get('destinations', []):
                            engine.apply_retention(dest, db_name, conn_cfg)
                self._change_state("STANDBY", "Varredura de Expurgo concluída com sucesso.")
            except Exception as e:
                self._change_state("ERROR", f"Falha catastrófica no motor de Retenção: {e}")
            finally:
                self.run_mutex.release()

        threading.Thread(target=task, daemon=True, name="ManualGFSTask").start()

    def execute_backup_batch(self, connections: list, is_manual: bool = False):
        """Executa um lote de backups lógicos em série, respeitando bloqueios."""
        def task():
            if not self.run_mutex.acquire(blocking=False):
                if is_manual:
                    self._change_state("ERROR", "Impossível intervir. Pipeline Agendada em andamento.")
                return

            try:
                errors_count = 0
                for idx, conn_cfg in enumerate(connections):
                    conn_name = conn_cfg.get('name', f'Conn_{idx}')
                    raw_dbs = conn_cfg.get('database', 'Unknown')
                    database_names = [d.strip() for d in raw_dbs.split(',') if d.strip()]
                    
                    if not database_names:
                        database_names = ['Unknown']
                        
                    for db_idx, database_name in enumerate(database_names):
                        # Cria .bak num diretório público do SO garantindo não-colisão e bypassando bloqueios de I/O do MSSQL
                        public_temp = os.path.join(os.environ.get('PUBLIC', 'C:\\Users\\Public'), 'PoneglyphTemp')
                        os.makedirs(public_temp, exist_ok=True)
                        temp_bak_path = os.path.join(public_temp, f"poneglyph_{database_name}_{idx}_{db_idx}_temp.bak")
                        
                        try:
                            engine_type = conn_cfg.get('engine', 'SQL Server')
                            self._change_state("PROGRESS", f"[{conn_name}] Iniciando Extração {engine_type} para '{database_name}'...")
                            
                            if engine_type == "MongoDB":
                                driver = MongoBackupEngine(
                                    host=conn_cfg['host'], port=conn_cfg['port'],
                                    username=conn_cfg['username'], encrypted_password=conn_cfg['password'],
                                    database=database_name, timeout=conn_cfg.get('timeout', 3600)
                                )
                            else:
                                driver = SQLServerBackupEngine(
                                    host=conn_cfg['host'], port=conn_cfg['port'], instance=conn_cfg['instance'],
                                    username=conn_cfg['username'], encrypted_password=conn_cfg['password'],
                                    database=database_name, timeout=conn_cfg.get('timeout', 3600)
                                )
                                
                            driver.connect()
                            
                            if conn_cfg.get('require_dbcc', True):
                                self._change_state("PROGRESS", f"[{conn_name}] Validação de Integridade no banco '{database_name}'...")
                                driver.check_integrity()

                            driver.execute_backup(temp_bak_path)
                            driver.disconnect()
                            
                            self._change_state("PROGRESS", f"[{conn_name}] Envelopando pgb e Trancando ACLs ({database_name})...")
                            storage = LocalStorageEngine()
                            final_paths = storage.save_backup(temp_bak_path, database_name, conn_cfg.get('destinations', []), conn_cfg.get('extras', []))
                            
                            if not final_paths:
                                raise Exception("Destinos de armazenamento inacessíveis ou pastas inexistentes.")
                                
                            file_size = os.path.getsize(final_paths[0])
                            self.db_manager.log_event(conn_name + " / " + database_name, "SUCESSO", file_size, "PASS", "")
                            
                        except Exception as loop_err:
                            errors_count += 1
                            import traceback
                            error_msg = f"{str(loop_err)}\n\nTraceback:\n{traceback.format_exc()}"
                            self.db_manager.log_event(conn_name + " / " + database_name, "FALHA CRÍTICA", 0, "FAILED", error_msg)
                            self._change_state("ERROR", f"Falha em {conn_name} ({database_name}): {str(loop_err)}")
                            import time; time.sleep(2) # Permite usuário ler o status antes de pular
                        finally:
                            if os.path.exists(temp_bak_path):
                                try: os.remove(temp_bak_path)
                                except: pass

                if errors_count == 0:
                    self._change_state("STANDBY", "Ciclo de Backups finalizado com sucesso.")
                else:
                    self._change_state("ERROR", f"Ciclo finalizado com {errors_count} erro(s). Verifique as Atividades.")
                
            except Exception as e:
                self._change_state("ERROR", str(e))
            finally:
                self.run_mutex.release()

        threading.Thread(target=task, daemon=True, name="BackupPipelineTask").start()

    def execute_restore_batch(self, conn_cfg: dict, pgb_path: str):
        """Pipeline reverso: Decripta e injeta um pacote .pgb ou .bak de volta no SQL Server."""
        def task():
            if not self.run_mutex.acquire(blocking=False):
                self._change_state("ERROR", "Mutex Block: Outra transação I/O está bloqueando o acesso.")
                return
                
            conn_name = conn_cfg.get('name', 'Desconhecido')
            database_name = conn_cfg.get('database', 'Unknown')
            public_temp = os.path.join(os.environ.get('PUBLIC', 'C:\\Users\\Public'), 'PoneglyphTemp')
            os.makedirs(public_temp, exist_ok=True)
            extracted_bak = None
            
            try:
                storage = LocalStorageEngine()
                
                # Se for um pacote Poneglyph ZSTD, extrai primeiro. Se já for bak bruto, usa direto.
                if pgb_path.lower().endswith('.pgb'):
                    self._change_state("PROGRESS", f"[{conn_name}] Extraindo pacote blindado PGB...")
                    extracted_bak = storage.extract_backup(pgb_path, public_temp)
                    target_file = extracted_bak
                else:
                    target_file = pgb_path
                
                engine_type = conn_cfg.get('engine', 'SQL Server')
                self._change_state("PROGRESS", f"[{conn_name}] Injetando Restore ({engine_type}) no banco...")
                
                if engine_type == "MongoDB":
                    driver = MongoBackupEngine(
                        host=conn_cfg['host'], port=conn_cfg['port'],
                        username=conn_cfg['username'], encrypted_password=conn_cfg['password'],
                        database=database_name, timeout=conn_cfg.get('timeout', 3600)
                    )
                else:
                    driver = SQLServerBackupEngine(
                        host=conn_cfg['host'], port=conn_cfg['port'], instance=conn_cfg['instance'],
                        username=conn_cfg['username'], encrypted_password=conn_cfg['password'],
                        database=database_name, timeout=conn_cfg.get('timeout', 3600)
                    )
                driver.connect()
                driver.execute_restore(target_file)
                driver.disconnect()
                
                self.db_manager.log_event(f"{conn_name} / {database_name}", "SUCESSO", 0, "RESTORE", f"Restaurado via arquivo {os.path.basename(pgb_path)}")
                self._change_state("STANDBY", "Restauração Finalizada com sucesso.")
            except Exception as e:
                import traceback
                error_msg = f"{str(e)}\n\nTraceback:\n{traceback.format_exc()}"
                self.db_manager.log_event(conn_name + " / " + database_name, "FALHA CRÍTICA", 0, "RESTORE FAILED", error_msg)
                self._change_state("ERROR", f"Falha no Restore: {str(e)}")
                import time; time.sleep(2)
            finally:
                if extracted_bak and os.path.exists(extracted_bak):
                    try: os.remove(extracted_bak)
                    except: pass
                self._change_state("STANDBY", "Sistema operante.")
                self.run_mutex.release()

        threading.Thread(target=task, daemon=True, name="RestorePipelineTask").start()
