import datetime

import database
import demo_data

TODAY = datetime.date(2026, 12, 28)


def test_every_demo_employee_has_a_valid_profile():
    for emp in demo_data.build_employees(TODAY):
        profile = {field: emp[field] for field in database.PROFILE_FIELDS}
        assert database.clean_profile(profile) == profile


def test_demo_departments_designations_and_emails_are_filled_in():
    employees = demo_data.build_employees(TODAY)
    assert all(e["department"] and e["designation"] for e in employees)
    assert all(e["email"].endswith("@example.com") for e in employees)
    assert len({e["department"] for e in employees}) > 1


def test_demo_has_some_people_on_leave_but_most_are_active():
    statuses = [e["status"] for e in demo_data.build_employees(TODAY)]
    assert 0 < statuses.count("On leave") < len(statuses) / 2
    assert set(statuses) <= set(database.STATUSES)


def test_demo_profiles_are_saved_to_the_database(tmp_path):
    path = str(tmp_path / "demo.db")
    database.init_db(path)
    employees = demo_data.build_employees(TODAY)
    database.add_employees(employees, path=path)
    saved = database.load_profiles(path=path)
    assert len(saved) == len(employees)
    assert saved[1]["department"] == employees[0]["department"]