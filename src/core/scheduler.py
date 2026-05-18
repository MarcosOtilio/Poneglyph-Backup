import os
import re
import logging
from datetime import datetime
import time
import threading

class RetentionEngine:
    def apply_retention(self, destination_path: str, database_name: str, config: dict):
        if not os.path.exists(destination_path): return
        pattern = re.compile(rf"^poneglyph_{database_name}_(\d{{8}}_\d{{6}})\.pgb$")
        backups = []
        for file in os.listdir(destination_path):
            match = pattern.match(file)
            if match:
                dt_obj = datetime.strptime(match.group(1), "%Y%m%d_%H%M%S")
                backups.append({"filename": file, "datetime": dt_obj, "path": os.path.join(destination_path, file)})

        if not backups: return
        backups.sort(key=lambda x: x["datetime"], reverse=True)

        retention_type = config.get("retention_type", "Quantidade")
        to_delete = []

        if retention_type == "Quantidade":
            limit = config.get("retention_quantity", 10)
            if len(backups) > limit: to_delete = backups[limit:]

        elif retention_type == "Dias":
            age_days = config.get("retention_age_days", 15)
            import datetime as dt_module
            cutoff_date = datetime.now() - dt_module.timedelta(days=age_days)
            to_delete = [b for b in backups if b["datetime"] < cutoff_date]

        elif retention_type == "GFS":
            kept_dailies, kept_weeklies, kept_monthlies = [], {}, {}
            for b in backups:
                dt = b["datetime"]
                is_kept = False

                m_key = dt.strftime("%Y-%m")
                if m_key not in kept_monthlies and len(kept_monthlies) < config.get("gfs_monthly", 12):
                    kept_monthlies[m_key] = b
                    is_kept = True

                w_key = dt.strftime("%Y-%W")
                if w_key not in kept_weeklies and len(kept_weeklies) < config.get("gfs_weekly", 4):
                    kept_weeklies[w_key] = b
                    is_kept = True

                if len(kept_dailies) < config.get("gfs_daily", 7) and b not in kept_dailies:
                    kept_dailies.append(b)
                    is_kept = True

                if not is_kept: to_delete.append(b)

        for b in to_delete:
            try:
                os.chmod(b["path"], 0o777)
                os.remove(b["path"])
                logging.info(f"[Retention] {b['filename']} excluído.")
            except Exception as e: logging.error(e)

    def apply_file_retention(self, destination_path: str, profile_name: str, config: dict):
        if not os.path.exists(destination_path): return
        
        try:
            from src.drivers.file_backup import FileBackupEngine
            engine = FileBackupEngine()
            
            # Descobre todas as cadeias de backup
            chains = engine.discover_restore_points(destination_path)
            if not chains: return
            
            # Filtra apenas as cadeias deste perfil
            profile_chains = {}
            for chain_id, pkgs in chains.items():
                if not pkgs: continue
                first_pkg = pkgs[0]
                filename = first_pkg["filename"]
                if filename.startswith(f"poneglyph_files_{profile_name}_"):
                    profile_chains[chain_id] = pkgs
                    
            if not profile_chains: return
            
            # Ordena as cadeias pelo timestamp do backup FULL fundador (mais recente primeiro)
            sorted_chains = list(profile_chains.values())
            sorted_chains.sort(key=lambda c: c[0]["timestamp"], reverse=True)
            
            full_limit = config.get("retention_full_qty", 5)
            
            to_delete_paths = []
            if len(sorted_chains) > full_limit:
                discarded_chains = sorted_chains[full_limit:]
                for chain in discarded_chains:
                    for pkg in chain:
                        to_delete_paths.append(pkg["package_path"])
                        
            # Executa a remoção física dos arquivos descartados
            for filepath in to_delete_paths:
                try:
                    os.chmod(filepath, 0o777)
                    os.remove(filepath)
                    logging.info(f"[FileRetention] Arquivo expirado excluído: {os.path.basename(filepath)}")
                except Exception as e:
                    logging.error(f"[FileRetention] Erro ao excluir {filepath}: {e}")
                    
        except Exception as e:
            logging.error(f"[FileRetention] Erro na rotina de expurgo de arquivos: {e}")


class ScheduleDaemon:
    def __init__(self, orchestrator, config_mgr):
        self.orchestrator = orchestrator
        self.config_mgr = config_mgr
        self.last_run_minute = None

    def start_loop(self):
        threading.Thread(target=self._loop, daemon=True, name="TimeDaemon").start()

    def _loop(self):
        while True:
            try:
                cfg = self.config_mgr.current_config
                connections = cfg.get("connections", [])
                
                now = datetime.now()
                current_time = now.strftime("%H:%M")

                if current_time != self.last_run_minute:
                    self.last_run_minute = current_time
                    
                    # 1. Bancos de Dados (Agendamentos lógicos) - apenas se habilitado
                    conns_to_run = [c for c in connections if current_time in c.get("schedules", []) and c.get("db_backup_enabled", True)]
                    if conns_to_run:
                        logging.info(f"Horário atingido ({current_time}). Agregação acionou {len(conns_to_run)} conexões de Banco de Dados.")
                        self.orchestrator.execute_backup_batch(conns_to_run, is_manual=False)
                        
                    # 2. Arquivos Físicos (Agendamentos de arquivos) - apenas se habilitado
                    for conn in connections:
                        file_cfg = conn.get("file_backup", {})
                        if not file_cfg.get("enabled", True):
                            continue
                            
                        conn_dests = file_cfg.get("destinations", [])
                        sources = file_cfg.get("sources", [])
                        if not sources or not conn_dests:
                            continue
                            
                        profile_name = conn.get("name", "arquivos")
                        zstd_level = file_cfg.get("compression_level", 15)
                        
                        # Obtém cronograma Full e Incremental
                        # full_schedules é um dicionário: {"Monday": "HH:MM", ...}
                        full_scheds = file_cfg.get("full_schedules", {})
                        inc_scheds = file_cfg.get("incremental_schedules", [])
                        
                        today_en = now.strftime("%A")
                        
                        # Mapeamento robusto de dias da semana em português/inglês para garantir compatibilidade
                        day_map = {
                            "segunda-feira": "Monday", "segunda": "Monday", "monday": "Monday",
                            "terça-feira": "Tuesday", "terça": "Tuesday", "tuesday": "Tuesday",
                            "quarta-feira": "Wednesday", "quarta": "Wednesday", "wednesday": "Wednesday",
                            "quinta-feira": "Thursday", "quinta": "Thursday", "thursday": "Thursday",
                            "sexta-feira": "Friday", "sexta": "Friday", "friday": "Friday",
                            "sábado": "Saturday", "saturday": "Saturday",
                            "domingo": "Sunday", "sunday": "Sunday"
                        }
                        
                        # Traduz a chave do agendamento configurado
                        today_full_time = None
                        for day_key, time_val in full_scheds.items():
                            if day_map.get(day_key.strip().lower()) == today_en:
                                today_full_time = time_val
                                break
                        
                        # Decisão inteligente de execução (Sem colisões, prioridade absoluta para FULL)
                        should_run_full = (today_full_time == current_time)
                        should_run_inc = (current_time in inc_scheds) and (today_full_time != current_time)
                        
                        if should_run_full or should_run_inc:
                            backup_type = "full" if should_run_full else "incremental"
                            logging.info(f"Horário atingido ({current_time}). Agendamento de Arquivos acionou Perfil '{profile_name}' ({backup_type.upper()}).")
                            
                            self.orchestrator.execute_file_backup(
                                sources=sources,
                                destinations=conn_dests,
                                backup_type=backup_type,
                                profile_name=profile_name,
                                compression_level=zstd_level,
                                retention_config=file_cfg,
                                is_manual=False
                            )
                        
            except Exception as e:
                logging.error(f"Falha TimeDaemon: {e}")
            time.sleep(30)
