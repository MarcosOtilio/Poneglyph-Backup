from datetime import datetime

from src.core.scheduler import due_jobs, next_run, schedule_slots

DB = {"name": "Loja", "schedules": ["08:00", "20:00"]}
FILES = {
    "name": "Docs", "db_backup_enabled": False,
    "file_backup": {"enabled": True, "sources": ["x"], "destinations": ["y"],
                    "full_schedules": {"Monday": "22:00"}, "incremental_schedules": ["12:00", "22:00"]},
}


def kinds(jobs):
    return [(c["name"], k) for c, k in jobs]


def test_runs_once_per_slot():
    state = {}
    assert due_jobs([DB], state, datetime(2026, 6, 1, 19, 0)) == []
    assert kinds(due_jobs([DB], state, datetime(2026, 6, 1, 20, 0, 10))) == [("Loja", "db")]
    assert due_jobs([DB], state, datetime(2026, 6, 1, 20, 0, 40)) == []


def test_missed_backups_run_once_when_the_computer_comes_back():
    state = {}
    due_jobs([DB], state, datetime(2026, 6, 1, 7, 0))
    assert kinds(due_jobs([DB], state, datetime(2026, 6, 4, 9, 30))) == [("Loja", "db")]
    assert due_jobs([DB], state, datetime(2026, 6, 4, 9, 31)) == []


def test_new_slot_waits_for_its_next_occurrence():
    assert due_jobs([DB], {}, datetime(2026, 6, 1, 15, 0)) == []


def test_full_replaces_incremental_at_the_same_time():
    state = {}
    due_jobs([FILES], state, datetime(2026, 6, 1, 13, 0))  # segunda-feira
    assert kinds(due_jobs([FILES], state, datetime(2026, 6, 1, 22, 0))) == [("Docs", "full")]
    assert kinds(due_jobs([FILES], state, datetime(2026, 6, 2, 12, 0))) == [("Docs", "inc")]


def test_invalid_times_and_disabled_profiles_are_ignored():
    assert schedule_slots({"schedules": ["25:00", "", "9:00"]})["db"] == [(None, "9:00")]
    assert schedule_slots(dict(DB, db_backup_enabled=False))["db"] == []


def test_next_run():
    assert next_run(DB, datetime(2026, 6, 1, 21, 0)) == datetime(2026, 6, 2, 8, 0)
    assert next_run({"schedules": []}) is None
