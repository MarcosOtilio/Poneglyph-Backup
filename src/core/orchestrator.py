import threading
import logging
import os
import time
from datetime import datetime
from src.core.database import DatabaseManager
from src.core.scheduler import RetentionEngine
from src.drivers.sql_server import SQLServerBackupEngine
from src.drivers.mongo import MongoBackupEngine
from src.storage.local import LocalStorageEngine
from src.config import ConfigManager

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

    @staticmethod
    def _format_elapsed(seconds):
        """Converte segundos em formato humano (ex: 2m 35s, 1h 12m 5s)."""
        s = int(seconds)
        if s < 60:
            return "{}s".format(s)
        elif s < 3600:
            return "{}m {}s".format(s // 60, s % 60)
        else:
            h = s // 3600
            m = (s % 3600) // 60
            return "{}h {}m {}s".format(h, m, s % 60)

    def _change_state(self, new_state, message=""):
        self.current_state = new_state
        logging.info(f"[Orquestrador] Mapeamento de Estado: {new_state} | {message}")
        if self.state_callback:
            self.state_callback(new_state, message)

    @staticmethod
    def _get_public_work_dir(*parts):
        """Diretório público usado para dumps que o serviço do SQL Server precisa escrever."""
        return os.path.join(os.environ.get('PUBLIC', 'C:\\Users\\Public'), 'PoneglyphTemp', *parts)

    def force_gfs_cleanup_batch(self, connections: list):
        """Limpa de forma massiva as conexões listadas na entrada."""
        def task():
            if not self.run_mutex.acquire(blocking=False):
                self._change_state("ERROR", "Mutex Block: Outra transação I/O está bloqueando o acesso.")
                return
            try:
                from src.core.scheduler import RetentionEngine
                engine = RetentionEngine()
                for conn_cfg in connections:
                    raw_dbs = conn_cfg.get('database', 'Desconhecido')
                    db_names = [d.strip() for d in raw_dbs.split(',') if d.strip()]
                    self._change_state("PROGRESS", f"[{conn_cfg.get('name')}] Varrendo Expurgos...")
                    
                    for db_name in db_names:
                        for dest in conn_cfg.get("destinations", []):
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
            if not self.run_mutex.acquire(blocking=not is_manual):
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
                        
                    temp_baks = []
                    
                    engine_type = conn_cfg.get('engine', 'SQL Server')
                    conn_start_time = time.time()
                    for db_idx, database_name in enumerate(database_names):
                        # Cria .bak num diretório público do SO garantindo não-colisão e bypassando bloqueios de I/O do MSSQL
                        public_temp = self._get_public_work_dir()
                        os.makedirs(public_temp, exist_ok=True)
                        temp_bak_path = os.path.join(public_temp, f"poneglyph_{database_name}_{idx}_{db_idx}_temp.bak")
                        
                        try:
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
                            temp_baks.append((temp_bak_path, database_name))
                            
                        except Exception as loop_err:
                            errors_count += 1
                            import traceback
                            error_msg = f"{str(loop_err)}\n\nTraceback:\n{traceback.format_exc()}"
                            self.db_manager.log_event(conn_name + " / " + database_name, "FALHA CRÍTICA", 0, f"FAILED ({engine_type})", error_msg)
                            self._change_state("ERROR", f"Falha em {conn_name} ({database_name}): {str(loop_err)}")
                            time.sleep(2) # Permite usuário ler o status antes de pular
 
                    if temp_baks:
                        try:
                            self._change_state("PROGRESS", f"[{conn_name}] Envelopando múltiplos bancos e arquivos extras no PGB...")
                            storage = LocalStorageEngine()
                            
                            # Limpa nomes especiais pra gerar o nome do arquivo final baseado no conn_name
                            clean_conn_name = "".join(c for c in conn_name if c.isalnum() or c in (' ', '-', '_')).strip()
                            final_paths = storage.save_backup(
                                [t[0] for t in temp_baks],
                                clean_conn_name,
                                conn_cfg.get("destinations", []),
                                conn_cfg.get('extras', []),
                                engine_type,
                                [t[1] for t in temp_baks]
                            )
                            
                            if not final_paths:
                                raise Exception("Destinos de armazenamento inacessíveis ou pastas inexistentes.")
                                
                            file_size = os.path.getsize(final_paths[0])
                            elapsed = time.time() - conn_start_time
                            elapsed_str = self._format_elapsed(elapsed)
                            
                            # Registra sucesso para cada banco individualmente para fins de histórico
                            for _, db_name in temp_baks:
                                self.db_manager.log_event(conn_name + " / " + db_name, "SUCESSO", file_size, f"PASS ({engine_type})", f"Agrupado no pacote PGB | Tempo: {elapsed_str}")
                                
                        except Exception as pgb_err:
                            errors_count += 1
                            import traceback
                            elapsed = time.time() - conn_start_time
                            elapsed_str = self._format_elapsed(elapsed)
                            error_msg = f"{str(pgb_err)}\n\nTempo decorrido: {elapsed_str}\n\nTraceback:\n{traceback.format_exc()}"
                            self.db_manager.log_event(conn_name, "FALHA CRÍTICA", 0, f"FAILED ({engine_type})", error_msg)
                            self._change_state("ERROR", f"Falha ao gerar pacote PGB para {conn_name}: {str(pgb_err)}")
                            time.sleep(2)
                        finally:
                            for t, _ in temp_baks:
                                if os.path.exists(t):
                                    try: os.remove(t)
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
            raw_dbs = conn_cfg.get('database', 'Unknown')
            known_dbs = [d.strip() for d in raw_dbs.split(',') if d.strip()]
            
            public_temp = self._get_public_work_dir()
            os.makedirs(public_temp, exist_ok=True)
            extracted_baks = []
            
            try:
                storage = LocalStorageEngine()
                
                engine_type = conn_cfg.get('engine', 'SQL Server')
 
                # Se for um pacote Poneglyph ZSTD, extrai todos os bancos. Se já for bak bruto, usa direto.
                if pgb_path.lower().endswith('.pgb'):
                    self._change_state("PROGRESS", f"[{conn_name}] Extraindo pacote blindado PGB...")
                    manifest = storage.read_manifest(pgb_path)
                    manifest_engine = manifest.get("engine")
                    if manifest_engine and manifest_engine != engine_type:
                        raise Exception(
                            f"Proteção de motor acionada: este pacote PGB foi criado para '{manifest_engine}', "
                            f"mas a conexão selecionada é '{engine_type}'. Restore abortado."
                        )
                    extracted_baks = storage.extract_backup(pgb_path, public_temp)
                    target_files = extracted_baks
                else:
                    target_files = [pgb_path]
                
                errors_count = 0
                for target_file in target_files:
                    # Tenta descobrir de qual banco esse bak pertence cruzando com os nomes do perfil
                    target_db = next((db for db in known_dbs if f"_{db}_" in os.path.basename(target_file)), known_dbs[0] if known_dbs else "Unknown")
                    
                    self._change_state("PROGRESS", f"[{conn_name}] Injetando Restore ({engine_type}) no banco '{target_db}'...")
                    
                    try:
                        detected_engine = storage.detect_payload_engine(target_file)
                        if detected_engine != "Unknown" and detected_engine != engine_type:
                            raise Exception(
                                f"Proteção de motor acionada: o payload '{os.path.basename(target_file)}' "
                                f"parece ser '{detected_engine}', mas a conexão selecionada é '{engine_type}'. "
                                "Restore abortado antes do Safety Backup."
                            )
 
                        if engine_type == "MongoDB":
                            driver = MongoBackupEngine(
                                host=conn_cfg['host'], port=conn_cfg['port'],
                                username=conn_cfg['username'], encrypted_password=conn_cfg['password'],
                                database=target_db, timeout=conn_cfg.get('timeout', 3600)
                            )
                        else:
                            driver = SQLServerBackupEngine(
                                host=conn_cfg['host'], port=conn_cfg['port'], instance=conn_cfg['instance'],
                                username=conn_cfg['username'], encrypted_password=conn_cfg['password'],
                                database=target_db, timeout=conn_cfg.get('timeout', 3600)
                            )
                        driver.connect()
                        
                        safety_backup_dir = self._get_public_work_dir('SafetyBackups')
                        os.makedirs(safety_backup_dir, exist_ok=True)
                        import time
                        safety_bak_path = os.path.join(safety_backup_dir, f"safety_{target_db}_{int(time.time())}.bak")
                        self._change_state("PROGRESS", f"[{conn_name}] Criando Safety Backup preventivo para '{target_db}'...")
                        
                        try:
                            driver.execute_backup(safety_bak_path)
                            self.db_manager.log_event(f"{conn_name} / {target_db}", "SUCESSO", 0, f"SAFETY BACKUP ({engine_type})", f"Cópia salva em {safety_bak_path}")
                        except Exception as sf_err:
                            self.db_manager.log_event(f"{conn_name} / {target_db}", "FALHA CRÍTICA", 0, f"SAFETY BACKUP FAILED ({engine_type})", str(sf_err))
                            raise Exception(f"Falha ao gerar Safety Backup preventivo. O Restore foi abortado por segurança. Erro: {str(sf_err)}")
                            
                        self._change_state("PROGRESS", f"[{conn_name}] Injetando dados do Restore ({engine_type}) no banco '{target_db}'...")
                        driver.execute_restore(target_file)
                        driver.disconnect()
                        
                        self.db_manager.log_event(f"{conn_name} / {target_db}", "SUCESSO", 0, f"RESTORE ({engine_type})", f"Restaurado via {os.path.basename(pgb_path)}")
                    except Exception as loop_e:
                        errors_count += 1
                        import traceback
                        error_msg = f"{str(loop_e)}\n\nTraceback:\n{traceback.format_exc()}"
                        self.db_manager.log_event(f"{conn_name} / {target_db}", "FALHA CRÍTICA", 0, f"RESTORE FAILED ({engine_type})", error_msg)
                        self._change_state("ERROR", f"Falha no Restore de {target_db}: {str(loop_e)}")
                        import time; time.sleep(2)
 
                if errors_count == 0:
                    self._change_state("STANDBY", "Restauração Completa Finalizada com sucesso.")
                else:
                    self._change_state("ERROR", f"Restauração finalizada com {errors_count} erro(s).")
                    
            except Exception as e:
                import traceback
                error_msg = f"{str(e)}\n\nTraceback:\n{traceback.format_exc()}"
                self.db_manager.log_event(conn_name, "FALHA CRÍTICA", 0, "RESTORE FAILED", error_msg)
                self._change_state("ERROR", f"Falha Crítica no Restore: {str(e)}")
                import time; time.sleep(2)
            finally:
                if extracted_baks:
                    for f in extracted_baks:
                        if os.path.exists(f):
                            try: os.remove(f)
                            except: pass
                self._change_state("STANDBY", "Sistema operante.")
                self.run_mutex.release()
 
        threading.Thread(target=task, daemon=True, name="RestorePipelineTask").start()

    def execute_file_backup(self, sources: list, destinations: list, backup_type: str = "full", profile_name: str = "files", compression_level: int = 15, retention_config: dict = None, is_manual: bool = False):
        """Executa a rotina de backup de arquivos físicos em segundo plano, respeitando bloqueios."""
        def task():
            if not self.run_mutex.acquire(blocking=not is_manual):
                if is_manual:
                    self._change_state("ERROR", "Mutex Block: Outra transação I/O está bloqueando o acesso.")
                return

            conn_start_time = time.time()
            self._change_state("PROGRESS", f"Iniciando backup de arquivos ({backup_type.upper()})...")
            
            try:
                from src.drivers.file_backup import FileBackupEngine
                engine = FileBackupEngine()
                
                final_paths = engine.execute_backup(
                    sources=sources,
                    destinations=destinations,
                    backup_type=backup_type,
                    profile_name=profile_name,
                    compression_level=compression_level
                )
                
                if not final_paths:
                    raise Exception("Nenhum destino de armazenamento válido ou acessível.")

                file_size = os.path.getsize(final_paths[0])
                elapsed = time.time() - conn_start_time
                elapsed_str = self._format_elapsed(elapsed)
                
                self.db_manager.log_event(
                    f"Arquivos ({profile_name})",
                    "SUCESSO",
                    file_size,
                    f"PASS (FILES)",
                    f"Backup {backup_type.upper()} gerado com sucesso | Tempo: {elapsed_str}"
                )
                
                if retention_config:
                    self._change_state("PROGRESS", f"[{profile_name}] Varrendo Expurgos de Arquivos...")
                    from src.core.scheduler import RetentionEngine
                    ret_eng = RetentionEngine()
                    for dest in destinations:
                        ret_eng.apply_file_retention(dest, profile_name, retention_config)

                self._change_state("STANDBY", "Backup de arquivos finalizado com sucesso.")
                
            except Exception as e:
                import traceback
                elapsed = time.time() - conn_start_time
                elapsed_str = self._format_elapsed(elapsed)
                error_msg = f"{str(e)}\n\nTempo decorrido: {elapsed_str}\n\nTraceback:\n{traceback.format_exc()}"
                
                self.db_manager.log_event(
                    f"Arquivos ({profile_name})",
                    "FALHA CRÍTICA",
                    0,
                    f"FAILED (FILES)",
                    error_msg
                )
                self._change_state("ERROR", f"Falha no backup de arquivos: {str(e)}")
            finally:
                self.run_mutex.release()

        threading.Thread(target=task, daemon=True, name="FileBackupTask").start()

    def execute_file_restore(self, target_package_path: str, packages_dir: str, destination_dir: str):
        """Executa a restauração sequencial (DR) em segundo plano."""
        def task():
            if not self.run_mutex.acquire(blocking=False):
                self._change_state("ERROR", "Mutex Block: Outra transação I/O está bloqueando o acesso.")
                return

            self._change_state("PROGRESS", "Iniciando restauração de arquivos...")
            pkg_name = os.path.basename(target_package_path)
            
            try:
                from src.drivers.file_backup import FileBackupEngine
                engine = FileBackupEngine()
                
                engine.execute_restore(
                    target_package_path=target_package_path,
                    packages_dir=packages_dir,
                    destination_dir=destination_dir,
                    status_callback=self._change_state
                )
                
                self.db_manager.log_event(
                    "Restauração de Arquivos",
                    "SUCESSO",
                    0,
                    "RESTORE (FILES)",
                    f"Restaurado até o pacote {pkg_name} com sucesso."
                )
                self._change_state("STANDBY", "Restauração de arquivos finalizada com sucesso.")
                
            except Exception as e:
                import traceback
                error_msg = f"{str(e)}\n\nTraceback:\n{traceback.format_exc()}"
                
                self.db_manager.log_event(
                    "Restauração de Arquivos",
                    "FALHA CRÍTICA",
                    0,
                    "RESTORE FAILED (FILES)",
                    error_msg
                )
                self._change_state("ERROR", f"Falha na restauração de arquivos: {str(e)}")
            finally:
                self.run_mutex.release()

        threading.Thread(target=task, daemon=True, name="FileRestoreTask").start()

