import datetime

import attendance
import database
import demo_data

TODAY = datetime.date(2026, 12, 30)


def test_demo_attendance_covers_working_days_only_and_is_repeatable():
    employees = demo_data.build_employees(TODAY)
    plans = demo_data.build_attendance(TODAY, employees)
    assert all(day.weekday() not in attendance.WEEKLY_OFF for day in plans)
    assert max(plans) == TODAY and len(plans) >= 24
    assert plans == demo_data.build_attendance(TODAY, employees)


def test_demo_attendance_has_a_realistic_mix():
    employees = demo_data.build_employees(TODAY)
    statuses = [e["status"] for entries in demo_data.build_attendance(TODAY, employees).values()
                for e in entries]
    assert statuses.count("Present") > len(statuses) / 2
    for status in ("Late", "Absent", "Half day", "On leave"):
        assert status in statuses


def test_people_on_leave_are_marked_on_leave_every_day():
    employees = demo_data.build_employees(TODAY)
    on_leave = {e["id"] for e in employees if e["status"] == "On leave"}
    assert on_leave
    for entries in demo_data.build_attendance(TODAY, employees).values():
        for e in entries:
            assert (e["status"] == "On leave") == (e["employee_id"] in on_leave)


def test_demo_attendance_can_be_saved_and_summarised(tmp_path):
    path = str(tmp_path / "demo.db")
    database.init_db(path)
    employees = demo_data.build_employees(TODAY)
    database.add_employees(employees, path=path)

    for day, entries in demo_data.build_attendance(TODAY, employees).items():
        attendance.save_day(1, day, entries, TODAY, path=path)

    rows = attendance.month_summary(1, 2026, 12, TODAY, path=path)
    assert len(rows) == len(employees)
    assert all(r["present"] + r["late"] + r["absent"] + r["half_day"] + r["on_leave"] > 0
               for r in rows)