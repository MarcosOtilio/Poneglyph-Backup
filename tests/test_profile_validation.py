import copy

import pytest

from src.config import DEFAULT_PROFILE
from src.ui.profiles import validate_profile


def profile(files=None, **changes):
    conn = copy.deepcopy(DEFAULT_PROFILE)
    conn.update(name="Loja", db_backup_enabled=True, database="ERP", destinations=["D:\\b"])
    conn.update(changes)
    conn["file_backup"].update(files or {})
    return conn


FILES = {"enabled": True, "sources": ["C:\\x"], "destinations": ["D:\\b"]}


@pytest.mark.parametrize("conn, step", [
    (profile(), None),
    (profile(name=" "), "Origem"),
    (profile(name="matriz?"), "Origem"),
    (profile(database=""), "Origem"),
    (profile(port="abc"), "Origem"),
    (profile(destinations=[]), "Destino"),
    (profile(retention_quantity="0"), "Retenção"),
    (profile(db_backup_enabled=False), "Origem"),
    (profile(FILES, db_backup_enabled=False, database=""), None),
    (profile(dict(FILES, sources=[])), "Origem"),
    (profile(dict(FILES, incremental_schedules=["12:00"])), "Agenda"),
])
def test_validate_profile(conn, step):
    problem = validate_profile(conn, ["Matriz"])
    assert (problem and problem[0]) == step
