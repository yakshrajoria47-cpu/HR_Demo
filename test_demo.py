import datetime
import documents
import pytest

import auth
import database as db
import demo_data
import employee_store
from events import get_upcoming_events

TODAY = datetime.date(2026, 12, 26)


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    monkeypatch.setattr(auth, "ITERATIONS", 1000)


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "demo.db")


def test_fake_employees_pass_every_real_validation_rule():
    emps = demo_data.build_employees(TODAY)

    assert len(emps) == demo_data.DEMO_COUNT
    assert len({e["id"] for e in emps}) == len(emps)
    assert len({e["name"] for e in emps}) == len(emps)

    for e in emps:
        assert employee_store.validate_new_employee(e, set(), TODAY) == []


@pytest.mark.parametrize("day", [datetime.date(2024, 2, 29), datetime.date(2027, 12, 31),
                                 datetime.date(2030, 6, 15)])
def test_valid_on_awkward_dates_too(day):
    for e in demo_data.build_employees(day):
        assert employee_store.validate_new_employee(e, set(), day) == []


def test_demo_always_has_upcoming_events(path):
    company_id = demo_data.ensure_demo(path, TODAY)
    common = db.load_all(company_id, path)[2]

    assert len(get_upcoming_events(common, TODAY, 30)) >= 12


def test_demo_login_works(path):
    demo_data.ensure_demo(path, TODAY)
    user = auth.authenticate(demo_data.DEMO_EMAIL, demo_data.DEMO_PASSWORD, path)

    assert user["company_name"] == demo_data.DEMO_COMPANY


def test_running_twice_does_not_duplicate_anything(path):
    first = demo_data.ensure_demo(path, TODAY)
    second = demo_data.ensure_demo(path, TODAY + datetime.timedelta(days=1))

    assert first == second
    assert len(db.load_all(first, path)[2]) == demo_data.DEMO_COUNT

    with db.connect(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


def test_other_companies_are_never_touched(path):
    db.init_db(path)
    other = auth.create_account("Real Co", "boss@real.com", "a-long-password", "basic", path)
    db.add_employee({"id": 1, "name": "Real Person", "birthday": datetime.date(1990, 5, 17),
                     "joining_date": datetime.date(2015, 3, 1), "color": "Blue",
                     "snack": "Pizza", "recognition": "Public"}, other["company_id"], path)

    demo_data.ensure_demo(path, TODAY)
    demo_data.ensure_demo(path, TODAY)

    assert db.load_all(other["company_id"], path)[2][1]["name"] == "Real Person"

def test_demo_has_expiring_documents(path):
    company_id = demo_data.ensure_demo(path, TODAY)
    due = documents.due_documents(documents.list_documents(company_id, path), TODAY, 30)

    assert len(due) >= 4
    assert any(d["status"] == "Expired" for d in due)    