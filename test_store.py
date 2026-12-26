import datetime

import pytest

import config
import employee_store as store

D = datetime.date
TODAY = D(2026, 12, 24)


def good(**changes):
    emp = {"id": 5, "name": "Sam Lee", "birthday": D(1990, 5, 17),
           "joining_date": D(2015, 3, 1), "color": "Blue", "snack": "Pizza",
           "recognition": "Public"}
    emp.update(changes)
    return emp


def test_valid_employee_has_no_errors():
    assert store.validate_new_employee(good(), {1, 2}, TODAY) == []


@pytest.mark.parametrize("changes", [
    {"id": 1},                       # duplicate
    {"id": 0},
    {"name": "R2D2"},
    {"color": ""},
    {"snack": "=SUM(A1)"},
    {"recognition": "Everyone"},
    {"birthday": D(2015, 1, 1)},     # too young
    {"joining_date": D(2030, 1, 1)}, # future
    {"joining_date": D(2000, 1, 1)}, # joined at age 9
])
def test_invalid_employee_is_rejected(changes):
    assert store.validate_new_employee(good(**changes), {1, 2}, TODAY)


def test_all_errors_reported_together():
    errors = store.validate_new_employee(good(name="R2D2", color=""), set(), TODAY)
    assert len(errors) == 2


@pytest.fixture
def files(tmp_path, monkeypatch):
    emp = tmp_path / "employee.csv"
    pref = tmp_path / "preference.csv"
    emp.write_text("ID,Name,Birthday,Joining_Date\n1,Aarav,1990-05-17,2015-03-01\n", encoding="utf-8")
    pref.write_text("ID,Color,Snack,Recognition\n1,Blue,Pizza,Public\n", encoding="utf-8")
    monkeypatch.setattr(config, "EMPLOYEE_FILE", str(emp))
    monkeypatch.setattr(config, "PREFERENCE_FILE", str(pref))
    return emp, pref


def test_append_employee_writes_both_files(files):
    emp, pref = files
    store.append_employee(good())
    assert "5,Sam Lee,1990-05-17,2015-03-01" in emp.read_text(encoding="utf-8")
    assert "5,Blue,Pizza,Public" in pref.read_text(encoding="utf-8")


def test_rewrite_csv_field_changes_one_cell(files):
    emp, pref = files
    store.rewrite_csv_field(str(pref), "Snack", 1, "Cake")
    assert "1,Blue,Cake,Public" in pref.read_text(encoding="utf-8")


def test_rewrite_unknown_id_raises(files):
    emp, pref = files
    with pytest.raises(ValueError):
        store.rewrite_csv_field(str(pref), "Snack", 99, "Cake")


def test_remove_employee_keeps_backups(files):
    emp, pref = files
    store.remove_employee_files(1)
    assert "Aarav" not in emp.read_text(encoding="utf-8")
    assert "Aarav" in (emp.parent / "employee.csv.bak").read_text(encoding="utf-8")
    assert "Blue" not in pref.read_text(encoding="utf-8")