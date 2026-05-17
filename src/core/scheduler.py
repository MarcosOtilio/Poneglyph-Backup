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
                    # Avalia TODAS as conexões ativas para ver se alguma cruza com o horário atual
                    conns_to_run = [c for c in connections if current_time in c.get("schedules", [])]
                    if conns_to_run:
                        logging.info(f"Horário atingido ({current_time}). Agregação acionou {len(conns_to_run)} conexões.")
                        self.last_run_minute = current_time
                        self.orchestrator.execute_backup_batch(conns_to_run, is_manual=False)
                        
            except Exception as e:
                logging.error(f"Falha TimeDaemon: {e}")
            time.sleep(30)
