import datetime
import sqlite3

import pytest

import database


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "test.db")
    database.init_db(path)
    return path


def make_employee(emp_id=1, **extra):
    emp = {"id": emp_id, "name": f"Person {emp_id}",
           "birthday": datetime.date(1990, 5, 17),
           "joining_date": datetime.date(2020, 3, 2),
           "color": "Blue", "snack": "Cake", "recognition": "Public"}
    emp.update(extra)
    return emp


def test_employee_without_profile_gets_defaults(db):
    database.add_employee(make_employee(), path=db)
    profile = database.load_profiles(path=db)[1]
    assert profile == {"department": "", "designation": "", "phone": "",
                       "email": "", "status": "Active"}


def test_employee_saved_with_profile(db):
    database.add_employee(make_employee(department="Sales", designation="Manager",
                                        phone="+91 98765 43210",
                                        email="a@example.com", status="On leave"), path=db)
    profile = database.load_profiles(path=db)[1]
    assert profile["department"] == "Sales"
    assert profile["designation"] == "Manager"
    assert profile["status"] == "On leave"


def test_status_is_matched_ignoring_case(db):
    database.add_employee(make_employee(status="resigned"), path=db)
    assert database.load_profiles(path=db)[1]["status"] == "Resigned"


def test_invalid_status_saves_nothing(db):
    with pytest.raises(ValueError):
        database.add_employees([make_employee(1), make_employee(2, status="Flying")], path=db)
    assert database.load_profiles(path=db) == {}


def test_invalid_email_is_rejected(db):
    for bad in ["no-at-sign", "a@b", "@example.com", "a b@example.com", "a@example."]:
        with pytest.raises(ValueError):
            database.add_employee(make_employee(email=bad), path=db)


def test_invalid_phone_is_rejected(db):
    for bad in ["12345", "abc1234567", "1" * 16]:
        with pytest.raises(ValueError):
            database.add_employee(make_employee(phone=bad), path=db)


def test_too_long_department_is_rejected(db):
    with pytest.raises(ValueError):
        database.add_employee(make_employee(department="x" * 61), path=db)


def test_update_field_changes_profile_fields(db):
    database.add_employee(make_employee(), path=db)
    database.update_field(1, "department", "  Finance  ", path=db)
    database.update_field(1, "status", "terminated", path=db)
    profile = database.load_profiles(path=db)[1]
    assert profile["department"] == "Finance"
    assert profile["status"] == "Terminated"


def test_update_field_rejects_bad_status(db):
    database.add_employee(make_employee(), path=db)
    with pytest.raises(ValueError):
        database.update_field(1, "status", "Gone", path=db)
    assert database.load_profiles(path=db)[1]["status"] == "Active"


def test_set_profile_changes_only_given_fields(db):
    database.add_employee(make_employee(department="Sales", designation="Clerk"), path=db)
    database.set_profile(1, {"designation": "Senior Clerk", "phone": "9876543210"}, path=db)
    profile = database.load_profiles(path=db)[1]
    assert profile["department"] == "Sales"
    assert profile["designation"] == "Senior Clerk"
    assert profile["phone"] == "9876543210"


def test_set_profile_changes_nothing_if_one_value_is_bad(db):
    database.add_employee(make_employee(department="Sales"), path=db)
    with pytest.raises(ValueError):
        database.set_profile(1, {"department": "HR", "email": "bad"}, path=db)
    assert database.load_profiles(path=db)[1]["department"] == "Sales"


def test_set_profile_unknown_field_and_unknown_employee(db):
    database.add_employee(make_employee(), path=db)
    with pytest.raises(ValueError):
        database.set_profile(1, {"salary": "100"}, path=db)
    with pytest.raises(ValueError):
        database.set_profile(99, {"department": "HR"}, path=db)


def test_old_database_is_upgraded_and_keeps_data(tmp_path):
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE companies (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
        INSERT INTO companies VALUES (1, 'My Company');
        CREATE TABLE employees (
            company_id INTEGER NOT NULL, id INTEGER NOT NULL, name TEXT NOT NULL,
            birthday TEXT, joining_date TEXT,
            color TEXT NOT NULL DEFAULT '', snack TEXT NOT NULL DEFAULT '',
            recognition TEXT NOT NULL DEFAULT '', PRIMARY KEY (company_id, id));
        INSERT INTO employees (company_id, id, name, birthday, joining_date)
            VALUES (1, 7, 'Old Person', '1985-01-02', '2010-06-07');
    """)
    conn.commit()
    conn.close()

    database.init_db(path)
    database.init_db(path)  # running twice must be safe

    employees, _, _ = database.load_all(path=path)
    assert employees[7]["name"] == "Old Person"
    assert database.load_profiles(path=path)[7]["status"] == "Active"


def test_profiles_are_separate_per_company(db):
    other = database.create_company("Other Co", path=db)
    database.add_employee(make_employee(1, department="Sales"), path=db)
    database.add_employee(make_employee(1, department="Ops"), company_id=other, path=db)
    assert database.load_profiles(path=db)[1]["department"] == "Sales"
    assert database.load_profiles(company_id=other, path=db)[1]["department"] == "Ops"


def test_load_all_keeps_its_old_shape(db):
    database.add_employee(make_employee(department="Sales"), path=db)
    employees, preferences, common = database.load_all(path=db)
    assert set(employees[1]) == {"name", "birthday", "joining_date"}
    assert set(preferences[1]) == {"color", "snack", "recognition"}
    assert set(common[1]) == {"name", "birthday", "joining_date",
                              "color", "snack", "recognition"}