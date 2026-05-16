import threading
import logging
import os
from datetime import datetime
from src.core.database import DatabaseManager
from src.core.scheduler import RetentionEngine
from src.drivers.sql_server import SQLServerBackupEngine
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
                    db_name = conn_cfg.get('database', 'Desconhecido')
                    self._change_state("PROGRESS", f"[{conn_cfg.get('name')}] Varrendo Expurgos...")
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
                for idx, conn_cfg in enumerate(connections):
                    conn_name = conn_cfg.get('name', f'Conn_{idx}')
                    database_name = conn_cfg.get('database', 'Unknown')
                    
                    # Cria .bak num diretório temporário do SO garantindo não-colisão com outros bancos
                    temp_bak_path = os.path.join(os.environ.get('TEMP', 'C:\\temp'), f"poneglyph_{database_name}_{idx}_temp.bak")
                    
                    try:
                        self._change_state("PROGRESS", f"[{conn_name}] Iniciando Extração T-SQL...")
                        
                        driver = SQLServerBackupEngine(
                            host=conn_cfg['host'], port=conn_cfg['port'], instance=conn_cfg['instance'],
                            username=conn_cfg['username'], encrypted_password=conn_cfg['password'],
                            database=database_name, timeout=conn_cfg.get('timeout', 3600)
                        )
                        driver.connect()
                        
                        if conn_cfg.get('require_dbcc', True):
                            self._change_state("PROGRESS", f"[{conn_name}] Validação DBCC de Integridade...")
                            if not driver.check_integrity():
                                raise Exception(f"Validação DBCC falhou no banco {database_name}.")

                        driver.execute_backup(temp_bak_path)
                        driver.disconnect()
                        
                        self._change_state("PROGRESS", f"[{conn_name}] Envelopando pgb e Trancando ACLs...")
                        storage = LocalStorageEngine()
                        final_paths = storage.save_backup(temp_bak_path, database_name, conn_cfg.get('destinations', []))
                        
                        if not final_paths:
                            raise Exception("Destinos de armazenamento inacessíveis ou pastas inexistentes.")
                            
                        file_size = os.path.getsize(final_paths[0])
                        self.db_manager.log_event(conn_name + " / " + database_name, "SUCESSO", file_size, "PASS", "")
                        
                    except Exception as loop_err:
                        error_msg = str(loop_err)
                        self.db_manager.log_event(conn_name + " / " + database_name, "FALHA CRÍTICA", 0, "FAILED", error_msg)
                        self._change_state("ERROR", f"Falha em {conn_name}: {error_msg}")
                        import time; time.sleep(2) # Permite usuário ler o status antes de pular
                    finally:
                        if os.path.exists(temp_bak_path):
                            try: os.remove(temp_bak_path)
                            except: pass

                self._change_state("STANDBY", "Ciclo de Backups finalizado.")
                
            except Exception as e:
                self._change_state("ERROR", str(e))
            finally:
                self.run_mutex.release()

        threading.Thread(target=task, daemon=True, name="BackupPipelineTask").start()
