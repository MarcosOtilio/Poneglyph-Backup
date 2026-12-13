import os
from datetime import datetime, timedelta

import pytest

from src.core.scheduler import RetentionEngine, select_expired


def make_packages(folder, name, count, step=timedelta(days=1)):
    start = datetime(2026, 6, 30, 23, 0)
    for i in range(count):
        (folder / f"poneglyph_{name}_{start - i * step:%Y%m%d_%H%M%S}.pgb").write_bytes(b"x")


@pytest.mark.parametrize("kind", ["Quantidade", "QUANTITY"])
@pytest.mark.parametrize("name", ["Loja", "Loja (1)", "Loja + Filial"])
def test_quantity_keeps_only_the_newest(tmp_path, kind, name):
    from src.core.paths import db_package_name
    make_packages(tmp_path, db_package_name(name), 20)
    config = {"retention_type": kind, "retention_quantity": 10}
    RetentionEngine.delete(RetentionEngine.find_expired(str(tmp_path), [name], config))
    left = sorted(os.listdir(tmp_path))
    assert len(left) == 10
    assert "20260630" in left[-1] and "20260621" in left[0]


def test_other_profiles_are_never_touched(tmp_path):
    make_packages(tmp_path, "Loja", 5)
    make_packages(tmp_path, "Loja_2", 5)
    expired = RetentionEngine.find_expired(str(tmp_path), ["Loja"], {"retention_quantity": 1})
    assert len(expired) == 4 and not any("Loja_2_" in p for p in expired)


def test_age_never_deletes_the_last_backup():
    old = [{"datetime": datetime(2020, 1, d), "path": str(d)} for d in (1, 2, 3)]
    config = {"retention_type": "Dias", "retention_age_days": 15}
    assert [b["path"] for b in select_expired(old, config)] == ["2", "1"]


@pytest.mark.parametrize("value", [0, -5, "", None, "abc"])
def test_invalid_limit_never_deletes_everything(value):
    backups = [{"datetime": datetime(2026, 1, d), "path": str(d)} for d in range(1, 4)]
    expired = select_expired(backups, {"retention_type": "Quantidade", "retention_quantity": value})
    assert "3" not in [b["path"] for b in expired]


def test_unknown_type_deletes_nothing():
    backups = [{"datetime": datetime(2026, 1, d), "path": str(d)} for d in range(1, 4)]
    assert select_expired(backups, {"retention_type": "Outro"}) == []


def test_gfs_counts_days_not_files():
    # 10 dias com backup de hora em hora
    start = datetime(2026, 6, 30, 23, 0)
    backups = [{"datetime": start - timedelta(hours=i), "path": str(i)} for i in range(240)]
    config = {"retention_type": "GFS", "gfs_daily": 3, "gfs_weekly": 1, "gfs_monthly": 1}
    expired = {b["path"] for b in select_expired(backups, config)}
    kept = sorted(b["datetime"] for b in backups if b["path"] not in expired)
    assert kept == [datetime(2026, 6, d, 23, 0) for d in (28, 29, 30)]
