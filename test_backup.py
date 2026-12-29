import datetime
import os
import sqlite3

import pytest

import backup
import database

T0 = datetime.datetime(2026, 12, 29, 9, 0, 0)


def make_employee(emp_id, name):
    return {"id": emp_id, "name": name, "birthday": datetime.date(1990, 5, 17),
            "joining_date": datetime.date(2020, 3, 2),
            "color": "Blue", "snack": "Cake", "recognition": "Public"}


@pytest.fixture
def env(tmp_path):
    db = str(tmp_path / "hr.db")
    database.init_db(db)
    database.add_employee(make_employee(1, "Asha Rao"), path=db)
    return db, str(tmp_path / "backups")


def names_in(db_path):
    return {e["name"] for e in database.load_all(path=db_path)[0].values()}


def test_backup_is_a_real_copy_of_the_data(env):
    db, folder = env
    path = backup.create_backup(db, folder, now=T0)
    assert os.path.basename(path) == "hr_20261229_090000.db"
    assert names_in(path) == {"Asha Rao"}


def test_no_temporary_file_is_left_behind(env):
    db, folder = env
    backup.create_backup(db, folder, now=T0)
    assert not [f for f in os.listdir(folder) if f.endswith(".tmp")]


def test_two_backups_in_the_same_second_do_not_overwrite_each_other(env):
    db, folder = env
    first = backup.create_backup(db, folder, now=T0)
    second = backup.create_backup(db, folder, now=T0)
    assert first != second and os.path.exists(first) and os.path.exists(second)


def test_only_the_newest_backups_are_kept(env):
    db, folder = env

    for day in range(5):
        backup.create_backup(db, folder, keep=3, now=T0 + datetime.timedelta(days=day))

    names = [b["name"] for b in backup.list_backups(folder)]
    assert len(names) == 3
    assert names[0] == "hr_20270102_090000.db"
    assert names[-1] == "hr_20261231_090000.db"


def test_pruning_never_touches_unrelated_files(env):
    db, folder = env
    os.makedirs(folder)
    other = os.path.join(folder, "notes.txt")
    open(other, "w").write("keep me")

    for day in range(3):
        backup.create_backup(db, folder, keep=1, now=T0 + datetime.timedelta(days=day))

    assert os.path.exists(other)
    assert len(backup.list_backups(folder)) == 1


def test_backup_of_a_missing_database_fails_clearly(tmp_path):
    with pytest.raises(FileNotFoundError):
        backup.create_backup(str(tmp_path / "nope.db"), str(tmp_path / "b"), now=T0)


def test_list_is_newest_first_and_empty_folder_is_fine(env):
    db, folder = env
    assert backup.list_backups(folder) == []
    backup.create_backup(db, folder, now=T0)
    backup.create_backup(db, folder, now=T0 + datetime.timedelta(hours=1))
    assert [b["name"] for b in backup.list_backups(folder)] == [
        "hr_20261229_100000.db", "hr_20261229_090000.db"]


def test_restore_brings_back_deleted_data_and_keeps_a_safety_copy(env):
    db, folder = env
    saved = backup.create_backup(db, folder, now=T0)
    database.delete_employee(1, path=db)
    database.add_employee(make_employee(2, "Newer Person"), path=db)

    safety = backup.restore_backup(os.path.basename(saved), db, folder,
                                   now=T0 + datetime.timedelta(hours=2))

    assert names_in(db) == {"Asha Rao"}
    assert names_in(safety) == {"Newer Person"}


def test_restore_rejects_names_that_are_not_plain_backup_names(env):
    db, folder = env
    backup.create_backup(db, folder, now=T0)

    for bad in ["../hr.db", "..\\hr.db", "C:\\x\\hr_20261229_090000.db", "hr.db",
                "hr_20261229_090000.db.tmp", "missing.db"]:
        with pytest.raises(ValueError):
            backup.restore_backup(bad, db, folder)


def test_restore_of_a_missing_backup_fails_clearly(env):
    db, folder = env
    with pytest.raises(ValueError):
        backup.restore_backup("hr_20200101_000000.db", db, folder)


def test_damaged_backup_is_refused_and_data_is_untouched(env):
    db, folder = env
    os.makedirs(folder)
    bad = os.path.join(folder, "hr_20261229_090000.db")
    open(bad, "wb").write(b"this is not a database" * 100)

    with pytest.raises(RuntimeError):
        backup.restore_backup("hr_20261229_090000.db", db, folder)

    assert names_in(db) == {"Asha Rao"}


def test_restoring_an_old_format_backup_upgrades_it(env, tmp_path):
    db, folder = env
    os.makedirs(folder)
    old = os.path.join(folder, "hr_20250101_000000.db")
    conn = sqlite3.connect(old)
    conn.executescript("""
        CREATE TABLE companies (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
        INSERT INTO companies VALUES (1, 'My Company');
        CREATE TABLE employees (
            company_id INTEGER NOT NULL, id INTEGER NOT NULL, name TEXT NOT NULL,
            birthday TEXT, joining_date TEXT,
            color TEXT NOT NULL DEFAULT '', snack TEXT NOT NULL DEFAULT '',
            recognition TEXT NOT NULL DEFAULT '', PRIMARY KEY (company_id, id));
        INSERT INTO employees (company_id, id, name) VALUES (1, 5, 'Old Timer');
    """)
    conn.commit()
    conn.close()

    backup.restore_backup("hr_20250101_000000.db", db, folder)
    assert database.load_profiles(path=db)[5]["status"] == "Active"


def test_safety_copies_are_pruned_separately(env):
    db, folder = env
    saved = os.path.basename(backup.create_backup(db, folder, now=T0))

    for hour in range(1, 9):
        backup.restore_backup(saved, db, folder, now=T0 + datetime.timedelta(hours=hour))

    kinds = [b["kind"] for b in backup.list_backups(folder)]
    assert kinds.count("before_restore") == backup.KEEP_BEFORE_RESTORE
    assert kinds.count("hr") == 1


def test_command_line_now_list_and_restore(env, capsys):
    db, folder = env
    assert backup.main(["now"], db_path=db, folder=folder) == 0
    name = backup.list_backups(folder)[0]["name"]

    capsys.readouterr()
    assert backup.main(["list"], db_path=db, folder=folder) == 0
    assert name in capsys.readouterr().out

    assert backup.main(["restore", name, "--yes"], db_path=db, folder=folder) == 0
    assert backup.main(["restore", "../evil.db", "--yes"], db_path=db, folder=folder) == 1


def test_restore_asks_for_confirmation(env, monkeypatch):
    db, folder = env
    backup.create_backup(db, folder, now=T0)
    name = backup.list_backups(folder)[0]["name"]
    database.delete_employee(1, path=db)

    monkeypatch.setattr("builtins.input", lambda _: "no")
    assert backup.main(["restore", name], db_path=db, folder=folder) == 1
    assert names_in(db) == set()

    monkeypatch.setattr("builtins.input", lambda _: "RESTORE")
    assert backup.main(["restore", name], db_path=db, folder=folder) == 0
    assert names_in(db) == {"Asha Rao"}