from datetime import datetime

import pytest

from src.ui.status import friendly_date, profile_status
from src.ui.theme import parse_time

CONN = {"name": "Loja", "database": "ERP,CRM", "db_backup_enabled": True}


def log(subject, status, when="2026-06-01 10:00:00", kind="Backup"):
    return {"database_name": subject, "status": status, "timestamp": when, "integrity_check": kind}


@pytest.mark.parametrize("logs, level", [
    ([], "warn"),
    ([log("Loja / ERP", "SUCESSO"), log("Loja / CRM", "SUCESSO")], "ok"),
    ([log("Loja / ERP", "SUCESSO"), log("Loja / CRM", "FALHA")], "error"),
    ([log("Loja / ERP", "SUCESSO"), log("Loja / CRM", "SUCESSO"), log("Loja / CRM", "FALHA")], "ok"),
    ([log("Loja", "FALHA"), log("Loja / ERP", "SUCESSO"), log("Loja / CRM", "SUCESSO")], "error"),
    ([log("Loja / ERP", "SUCESSO"), log("Loja / CRM", "PARCIAL")], "warn"),
    ([log("Loja / ERP", "SUCESSO")], "warn"),
    # formato das versões 2.x, e operações que não são backup
    ([log("Loja / ERP", "SUCESSO", kind="PASS (SQL Server)"), log("Loja / CRM", "SUCESSO", kind="PASS (SQL Server)")], "ok"),
    ([log("Loja / ERP", "SUCESSO", kind="Restauração"), log("Loja / CRM", "SUCESSO", kind="Limpeza")], "warn"),
])
def test_profile_status(logs, level):
    assert profile_status(CONN, logs).level == level


def test_friendly_date():
    now = datetime(2026, 6, 10, 12, 0)
    assert friendly_date(datetime(2026, 6, 10, 23, 0), now) == "hoje, 23:00"
    assert friendly_date(datetime(2026, 6, 9, 1, 0), now) == "ontem, 01:00"
    assert friendly_date(None) == "nunca"


@pytest.mark.parametrize("text, expected", [
    ("8", "08:00"), ("8:30", "08:30"), ("0830", "08:30"), ("23h", "23:00"), ("24:00", ""), ("12:60", ""), ("abc", ""),
])
def test_parse_time(text, expected):
    assert parse_time(text) == expected
