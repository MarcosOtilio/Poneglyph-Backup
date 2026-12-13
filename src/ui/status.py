"""Interpreta o histórico para as telas. Sem interface, para poder ser testado."""
from datetime import datetime, timedelta
from typing import List, NamedTuple, Optional

from src.core.orchestrator import database_list


class ProfileStatus(NamedTuple):
    level: str  # ok, warn, error ou none
    text: str
    last_success: Optional[datetime]


def is_backup(log: dict) -> bool:
    kind = log["integrity_check"] or ""
    return kind == "Backup" or kind.startswith(("PASS (", "FAILED ("))  # versões 2.x


def result_level(status: str) -> str:
    if status == "SUCESSO":
        return "ok"
    return "warn" if status == "PARCIAL" else "error"


def has_files(conn: dict) -> bool:
    files = conn.get("file_backup", {})
    return bool(files.get("enabled", True) and files.get("sources"))


def profile_status(conn: dict, logs: List[dict]) -> ProfileStatus:
    """Pior resultado entre os itens atuais do perfil, olhando só o backup mais recente de cada um."""
    names = [conn["name"]] + conn.get("previous_names", [])
    items = database_list(conn) if conn.get("db_backup_enabled", True) else []
    subjects = [{f"{n} / {item}" for n in names} | set(names) for item in items]
    if has_files(conn):
        subjects.append({f"{n} / Arquivos" for n in names} | {f"Arquivos ({n})" for n in names})
    if not subjects:
        return ProfileStatus("none", "Nada para copiar", None)

    backups = [log for log in logs if is_backup(log)]
    levels, successes = [], []
    for subject in subjects:
        mine = [log for log in backups if log["database_name"] in subject]
        if mine:
            levels.append(result_level(mine[0]["status"]))  # o histórico vem do mais novo para o mais antigo
        good = next((log for log in mine if log["status"] in ("SUCESSO", "PARCIAL")), None)
        successes.append(datetime.fromisoformat(good["timestamp"]) if good else None)

    last = min(successes) if all(successes) else None
    if "error" in levels:
        return ProfileStatus("error", "O último backup falhou", last)
    if not last:
        return ProfileStatus("warn", "Ainda sem backup", None)
    if "warn" in levels:
        return ProfileStatus("warn", "Último backup com ressalvas", last)
    return ProfileStatus("ok", "Em dia", last)


def friendly_date(when: Optional[datetime], now: datetime = None) -> str:
    if not when:
        return "nunca"
    days = (when.date() - (now or datetime.now()).date()) // timedelta(days=1)
    day = {0: "hoje", -1: "ontem", 1: "amanhã"}.get(days) or when.strftime("%d/%m/%Y")
    return f"{day}, {when:%H:%M}"


def describe_profile(conn: dict) -> str:
    parts = []
    if conn.get("db_backup_enabled", True):
        count = len(database_list(conn))
        parts.append(f"{conn.get('engine', 'SQL Server')}, {count} banco{'s' if count != 1 else ''}")
    if has_files(conn):
        count = len(conn["file_backup"]["sources"])
        parts.append(f"{count} pasta{'s' if count != 1 else ''} ou arquivo{'s' if count != 1 else ''}")
    return " e ".join(parts) or "Sem origem configurada"
