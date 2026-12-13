import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timedelta
from typing import Dict, List

from src.core.paths import base_dir, db_package_name
from src.drivers.file_backup import FileBackupEngine

RETENTION_TYPES = {"QUANTITY": "Quantidade", "AGE": "Dias"}
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
# Configurações importadas podem trazer os dias em português.
DAY_INDEX = {day.lower(): i for i, day in enumerate(WEEKDAYS)}
DAY_INDEX.update({
    "segunda": 0, "terça": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sábado": 5, "domingo": 6,
    "segunda-feira": 0, "terça-feira": 1, "quarta-feira": 2, "quinta-feira": 3, "sexta-feira": 4,
})


def _limit(config: dict, key: str, default: int) -> int:
    """Lê um limite da configuração. Nunca menor que 1, para a limpeza não apagar tudo."""
    try:
        return max(1, int(config.get(key, default)))
    except (TypeError, ValueError):
        return default


def select_expired(backups: List[dict], config: dict, now: datetime = None) -> List[dict]:
    """Escolhe os backups vencidos. O mais recente nunca entra na lista."""
    backups = sorted(backups, key=lambda b: b["datetime"], reverse=True)
    kind = config.get("retention_type", "Quantidade")
    kind = RETENTION_TYPES.get(kind, kind)

    if kind == "Quantidade":
        return backups[_limit(config, "retention_quantity", 10):]
    if kind == "Dias":
        cutoff = (now or datetime.now()) - timedelta(days=_limit(config, "retention_age_days", 15))
        return [b for b in backups[1:] if b["datetime"] < cutoff]
    if kind == "GFS":
        keep = set()
        for key, default, period in (
            ("gfs_daily", 7, lambda d: d.date()),
            ("gfs_weekly", 4, lambda d: d.isocalendar()[:2]),
            ("gfs_monthly", 12, lambda d: (d.year, d.month)),
        ):
            newest = {}
            for b in backups:  # do mais novo ao mais antigo: guarda o último de cada período
                newest.setdefault(period(b["datetime"]), b["path"])
            keep.update(list(newest.values())[:_limit(config, key, default)])
        return [b for b in backups if b["path"] not in keep]
    logging.error("Tipo de retenção desconhecido: %r. Nada foi apagado.", kind)
    return []


class RetentionEngine:
    """Encontra e apaga os backups vencidos de um perfil em uma pasta."""

    @staticmethod
    def find_expired(folder: str, profile_names: List[str], config: dict) -> List[str]:
        if not os.path.isdir(folder):
            return []
        names = "|".join(re.escape(db_package_name(n)) for n in profile_names)
        pattern = re.compile(rf"^poneglyph_(?:{names})_(\d{{8}}_\d{{6}})\.pgb$")
        backups = []
        for name in os.listdir(folder):
            match = pattern.match(name)
            if match:
                try:
                    when = datetime.strptime(match.group(1), "%Y%m%d_%H%M%S")
                except ValueError:
                    continue
                backups.append({"datetime": when, "path": os.path.join(folder, name)})
        return [b["path"] for b in select_expired(backups, config)]

    @staticmethod
    def find_expired_files(folder: str, profile_names: List[str], config: dict) -> List[str]:
        """Um completo só sai junto com todos os seus incrementais."""
        if not os.path.isdir(folder):
            return []
        chains = list(FileBackupEngine.discover_restore_points(folder, profile_names).values())
        chains.sort(key=lambda c: c[0]["timestamp"], reverse=True)
        kept_fulls, expired = 0, []
        for chain in chains:
            if kept_fulls >= _limit(config, "retention_full_qty", 5):
                expired += [p["package_path"] for p in chain]
            elif chain[0]["backup_type"] == "full":
                kept_fulls += 1
        return expired

    @staticmethod
    def delete(paths: List[str]) -> List[str]:
        """Apaga os arquivos e retorna os erros."""
        errors = []
        for path in paths:
            try:
                os.chmod(path, 0o666)
                os.remove(path)
                logging.info("[Limpeza] Apagado: %s", path)
            except OSError as exc:
                logging.error("[Limpeza] %s: %s", path, exc)
                errors.append(f"{path}: {exc.strerror or exc}")
        return errors


def schedule_slots(conn: dict) -> Dict[str, List[tuple]]:
    """Horários do perfil: {"db" | "full" | "inc": [(dia da semana ou None, "HH:MM")]}."""
    slots = {"db": [], "full": [], "inc": []}
    if conn.get("db_backup_enabled", True):
        slots["db"] = [(None, t) for t in conn.get("schedules", [])]
    files = conn.get("file_backup", {})
    if files.get("enabled", True) and files.get("sources") and files.get("destinations"):
        fulls = files.get("full_schedules", {})
        if isinstance(fulls, list):
            fulls = {day: "22:00" for day in fulls}
        slots["full"] = [(DAY_INDEX.get(d.strip().lower()), t) for d, t in fulls.items()]
        slots["full"] = [s for s in slots["full"] if s[0] is not None]
        slots["inc"] = [(None, t) for t in files.get("incremental_schedules", [])]

    def valid(slot):
        try:
            datetime.strptime(slot[1], "%H:%M")
            return True
        except (TypeError, ValueError):
            return False
    return {kind: [s for s in items if valid(s)] for kind, items in slots.items()}


def previous_run(slot: tuple, now: datetime) -> datetime:
    """Última vez, até agora, em que o horário deveria ter disparado."""
    day, text = slot
    at = datetime.strptime(text, "%H:%M")
    when = now.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
    if day is not None:
        when -= timedelta(days=(now.weekday() - day) % 7)
    return when if when <= now else when - timedelta(days=1 if day is None else 7)


def next_run(conn: dict, now: datetime = None):
    """Próximo backup agendado do perfil, ou None."""
    now = now or datetime.now()
    upcoming = [
        previous_run(slot, now) + timedelta(days=1 if slot[0] is None else 7)
        for items in schedule_slots(conn).values() for slot in items
    ]
    return min(upcoming) if upcoming else None


def due_jobs(connections: List[dict], state: Dict[str, str], now: datetime) -> List[tuple]:
    """
    Retorna [(perfil, "db" | "full" | "inc")] a executar agora e atualiza `state`.

    Horários perdidos com o computador desligado geram uma única execução ao voltar.
    Um horário recém-criado só vale a partir da próxima ocorrência.
    """
    stamp = now.isoformat(timespec="seconds")
    jobs, seen = [], set()
    for conn in connections:
        due = set()
        for kind, items in schedule_slots(conn).items():
            for slot in items:
                key = f"{conn.get('name')}|{kind}|{slot[0]}|{slot[1]}"
                seen.add(key)
                if key not in state:
                    state[key] = stamp
                elif datetime.fromisoformat(state[key]) < previous_run(slot, now):
                    due.add(kind)
                    state[key] = stamp
        if "full" in due:
            due.discard("inc")
        jobs += [(conn, kind) for kind in ("db", "full", "inc") if kind in due]
    for key in set(state) - seen:
        del state[key]
    return jobs


class ScheduleDaemon:
    def __init__(self, orchestrator, config_mgr, state_path: str = None):
        self.orchestrator = orchestrator
        self.config_mgr = config_mgr
        self.state_path = state_path or os.path.join(base_dir(), "schedule_state.json")

    def start_loop(self):
        threading.Thread(target=self._loop, daemon=True, name="TimeDaemon").start()

    def _load_state(self) -> dict:
        try:
            with open(self.state_path, encoding="utf-8") as fp:
                state = json.load(fp)
            for value in state.values():
                datetime.fromisoformat(value)
            return state
        except FileNotFoundError:
            return {}
        except Exception as exc:
            logging.error("Estado da agenda ilegível, recomeçando: %s", exc)
            return {}

    def tick(self, state: dict, now: datetime):
        self.config_mgr.reload_if_changed()
        before = dict(state)
        for conn, kind in due_jobs(self.config_mgr.current_config.get("connections", []), state, now):
            logging.info("Agenda: %s (%s)", conn.get("name"), kind)
            if kind == "db":
                self.orchestrator.execute_backup_batch([conn])
            else:
                self.orchestrator.execute_file_backup(conn, "full" if kind == "full" else "incremental")
        if state != before:
            with open(self.state_path + ".tmp", "w", encoding="utf-8") as fp:
                json.dump(state, fp)
            os.replace(self.state_path + ".tmp", self.state_path)

    def _loop(self):
        state = self._load_state()
        while True:
            try:
                self.tick(state, datetime.now())
            except Exception:
                logging.exception("Falha na agenda")
            time.sleep(20)
