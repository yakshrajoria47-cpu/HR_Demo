import datetime

import pytest

import data_loader
import database as db
from error_log import data_errors

D = datetime.date


@pytest.fixture(autouse=True)
def clear_errors():
    data_errors.clear()


@pytest.fixture
def path(tmp_path):
    p = str(tmp_path / "test.db")
    db.init_db(p)
    return p


def emp(emp_id=1, name="Sam Lee", **changes):
    e = {"id": emp_id, "name": name, "birthday": D(1990, 5, 17),
         "joining_date": D(2015, 3, 1), "color": "Blue", "snack": "Pizza",
         "recognition": "Public"}
    e.update(changes)
    return e


def test_init_db_is_repeatable_and_creates_the_default_company(path):
    db.init_db(path)

    with db.connect(path) as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM companies")]

    assert ids == [db.DEFAULT_COMPANY]


def test_add_and_load_round_trip(path):
    db.add_employee(emp(), path=path)
    db.add_employee(emp(2, "Priya", color="", snack="", recognition=""), path=path)

    employees, preferences, common = db.load_all(path=path)

    assert employees[1] == {"name": "Sam Lee", "birthday": D(1990, 5, 17),
                            "joining_date": D(2015, 3, 1)}
    assert preferences[1] == {"color": "Blue", "snack": "Pizza", "recognition": "Public"}
    assert common[1] == {**employees[1], **preferences[1]}
    assert common[2]["snack"] == "Not provided"      # blank is shown as not provided


def test_duplicate_id_is_rejected(path):
    db.add_employee(emp(), path=path)

    with pytest.raises(ValueError):
        db.add_employee(emp(name="Copy"), path=path)


def test_companies_are_kept_apart(path):
    other = db.create_company("Other Co", path)

    db.add_employee(emp(1, "Sam Lee"), path=path)
    db.add_employee(emp(1, "Priya"), other, path)        # same ID, different company

    assert db.load_all(path=path)[2][1]["name"] == "Sam Lee"
    assert db.load_all(other, path)[2][1]["name"] == "Priya"

    db.delete_employee(1, path=path)

    assert db.load_all(path=path)[2] == {}
    assert db.load_all(other, path)[2][1]["name"] == "Priya"


def test_add_many_is_all_or_nothing(path):
    db.add_employee(emp(1), path=path)

    with pytest.raises(ValueError):
        db.add_employees([emp(5, "New"), emp(1, "Clash")], path=path)

    assert list(db.load_all(path=path)[2]) == [1]        # 5 was not saved either


def test_update_field(path):
    db.add_employee(emp(), path=path)

    db.update_field(1, "snack", "Cake", path=path)
    db.update_field(1, "birthday", D(1991, 1, 2), path=path)

    common = db.load_all(path=path)[2]

    assert common[1]["snack"] == "Cake"
    assert common[1]["birthday"] == D(1991, 1, 2)


def test_update_rejects_unknown_field_and_id(path):
    db.add_employee(emp(), path=path)

    with pytest.raises(ValueError):
        db.update_field(1, "name = 'x'; DROP TABLE employees; --", "x", path=path)

    with pytest.raises(ValueError):
        db.update_field(99, "snack", "Cake", path=path)

    assert list(db.load_all(path=path)[2]) == [1]


def test_delete_employee(path):
    db.add_employee(emp(), path=path)
    db.delete_employee(1, path=path)

    assert db.load_all(path=path)[2] == {}

    with pytest.raises(ValueError):
        db.delete_employee(1, path=path)


def test_create_company_rejects_a_blank_name(path):
    with pytest.raises(ValueError):
        db.create_company("   ", path)


def test_backup_contains_the_data(path):
    db.add_employee(emp(), path=path)
    backup = db.backup_database(path)

    assert db.load_all(path=backup)[2][1]["name"] == "Sam Lee"


def test_migrate_from_csv(tmp_path, monkeypatch, path):
    employee_csv = tmp_path / "employee.csv"
    preference_csv = tmp_path / "preference.csv"
    employee_csv.write_text(
        "ID,Name,Birthday,Joining_Date\n"
        "1,Aarav,1990-05-17,2015-03-01\n"
        "2,Bad Date,not-a-date,2016-01-01\n"
        "3,No Prefs,1992-01-10,2018-07-01\n", encoding="utf-8")
    preference_csv.write_text(
        "ID,Color,Snack,Recognition\n"
        "1,Blue,Pizza,Public\n"
        "2,Red,Cake,Private\n"
        "9,Green,Fruit,Public\n", encoding="utf-8")
    monkeypatch.setattr(data_loader, "EMPLOYEE_FILE", str(employee_csv))
    monkeypatch.setattr(data_loader, "PREFERENCE_FILE", str(preference_csv))

    summary = db.migrate_from_csv(path=path)
    common = db.load_all(path=path)[2]

    assert summary["employees"] == 3
    assert summary["without_preferences"] == 1
    assert summary["ignored_preferences"] == 1
    assert summary["invalid_dates"] == 1
    assert summary["load_problems"] >= 1
    assert common[1]["recognition"] == "Public"
    assert common[2]["birthday"] is None
    assert common[3]["snack"] == "Not provided"

    with pytest.raises(ValueError):                       # a second copy is refused
        db.migrate_from_csv(path=path)