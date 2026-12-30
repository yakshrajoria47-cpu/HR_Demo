import datetime

import pytest

import attendance
import database

TODAY = datetime.date(2026, 12, 30)       # a Wednesday
MONDAY = datetime.date(2026, 12, 28)
SUNDAY = datetime.date(2026, 12, 27)


def make_employee(emp_id, name, status="Active", joined=datetime.date(2020, 1, 1)):
    return {"id": emp_id, "name": name, "birthday": datetime.date(1990, 5, 17),
            "joining_date": joined, "color": "", "snack": "", "recognition": "",
            "status": status}


def entry(emp_id, status="Present", late=0, note=""):
    return {"employee_id": emp_id, "status": status, "late_minutes": late, "note": note}


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "att.db")
    database.init_db(path)
    database.add_employees([make_employee(1, "Asha Rao"), make_employee(2, "Bilal Khan"),
                            make_employee(3, "Chitra Nair", status="Resigned"),
                            make_employee(4, "Dev Patel", status="On leave")], path=path)
    return path


def test_day_is_saved_and_loaded(db):
    attendance.save_day(1, MONDAY, [entry(1), entry(2, "Late", 25, "bus")], TODAY, path=db)
    saved = attendance.load_day(1, MONDAY, path=db)
    assert saved[1] == {"status": "Present", "late_minutes": 0, "note": ""}
    assert saved[2] == {"status": "Late", "late_minutes": 25, "note": "bus"}


def test_saving_again_overwrites_instead_of_duplicating(db):
    attendance.save_day(1, MONDAY, [entry(1, "Absent")], TODAY, path=db)
    attendance.save_day(1, MONDAY, [entry(1, "Present")], TODAY, path=db)
    assert attendance.load_day(1, MONDAY, path=db)[1]["status"] == "Present"


def test_one_bad_entry_saves_nothing(db):
    with pytest.raises(ValueError):
        attendance.save_day(1, MONDAY, [entry(1), entry(2, "Flying")], TODAY, path=db)
    assert attendance.load_day(1, MONDAY, path=db) == {}


def test_future_and_too_old_dates_are_refused(db):
    with pytest.raises(ValueError):
        attendance.save_day(1, TODAY + datetime.timedelta(days=1), [entry(1)], TODAY, path=db)
    with pytest.raises(ValueError):
        attendance.save_day(1, TODAY - datetime.timedelta(days=401), [entry(1)], TODAY, path=db)
    with pytest.raises(ValueError):
        attendance.save_day(1, "2026-12-28", [entry(1)], TODAY, path=db)


def test_late_minutes_are_checked_and_only_kept_for_late(db):
    for bad in (-1, 721, 2.5, "10", True):
        with pytest.raises(ValueError):
            attendance.save_day(1, MONDAY, [entry(1, "Late", bad)], TODAY, path=db)

    attendance.save_day(1, MONDAY, [entry(1, "Present", 30)], TODAY, path=db)
    assert attendance.load_day(1, MONDAY, path=db)[1]["late_minutes"] == 0


def test_long_note_unknown_employee_duplicates_and_empty_list(db):
    with pytest.raises(ValueError):
        attendance.save_day(1, MONDAY, [entry(1, note="x" * 101)], TODAY, path=db)
    with pytest.raises(ValueError):
        attendance.save_day(1, MONDAY, [entry(1), entry(99)], TODAY, path=db)
    assert attendance.load_day(1, MONDAY, path=db) == {}
    with pytest.raises(ValueError):
        attendance.save_day(1, MONDAY, [entry(1), entry(1)], TODAY, path=db)
    with pytest.raises(ValueError):
        attendance.save_day(1, MONDAY, [], TODAY, path=db)


def test_companies_are_separate(db):
    other = database.create_company("Other Co", path=db)
    database.add_employee(make_employee(1, "Other Person"), company_id=other, path=db)
    attendance.save_day(1, MONDAY, [entry(1, "Absent")], TODAY, path=db)
    attendance.save_day(other, MONDAY, [entry(1, "Present")], TODAY, path=db)
    assert attendance.load_day(1, MONDAY, path=db)[1]["status"] == "Absent"
    assert attendance.load_day(other, MONDAY, path=db)[1]["status"] == "Present"


def test_company_cannot_mark_another_companys_employee(db):
    other = database.create_company("Other Co", path=db)
    with pytest.raises(ValueError):
        attendance.save_day(other, MONDAY, [entry(1)], TODAY, path=db)


def test_roster_has_active_and_on_leave_but_not_people_who_left(db):
    assert attendance.roster(1, path=db) == [(1, "Asha Rao"), (2, "Bilal Khan"),
                                             (4, "Dev Patel")]


def test_deleting_an_employee_deletes_their_attendance(db):
    attendance.save_day(1, MONDAY, [entry(1), entry(2)], TODAY, path=db)
    database.delete_employee(1, path=db)
    assert list(attendance.load_day(1, MONDAY, path=db)) == [2]


def test_working_days_skip_sundays():
    assert attendance.working_days(datetime.date(2026, 12, 1), datetime.date(2026, 12, 31)) == 27
    assert attendance.working_days(SUNDAY, SUNDAY) == 0
    assert attendance.working_days(MONDAY, SUNDAY) == 0
    assert attendance.working_days(datetime.date(2026, 12, 1), datetime.date(2026, 12, 31),
                                   weekly_off=(5, 6)) == 23


def test_month_summary_counts_each_status(db):
    attendance.save_day(1, datetime.date(2026, 12, 28), [entry(1, "Present")], TODAY, path=db)
    attendance.save_day(1, datetime.date(2026, 12, 29), [entry(1, "Late", 10)], TODAY, path=db)
    attendance.save_day(1, datetime.date(2026, 12, 30), [entry(1, "Absent")], TODAY, path=db)
    attendance.save_day(1, datetime.date(2026, 12, 26), [entry(1, "Half day")], TODAY, path=db)
    row = [r for r in attendance.month_summary(1, 2026, 12, TODAY, path=db) if r["id"] == 1][0]
    assert (row["present"], row["late"], row["absent"], row["half_day"]) == (1, 1, 1, 1)


def test_not_recorded_counts_only_working_days_so_far(db):
    attendance.save_day(1, MONDAY, [entry(1)], TODAY, path=db)
    attendance.save_day(1, SUNDAY, [entry(1)], TODAY, path=db)        # weekly off
    row = [r for r in attendance.month_summary(1, 2026, 12, TODAY, path=db) if r["id"] == 1][0]
    # 1 to 30 December has 4 Sundays, so 26 working days; only Monday counts as recorded
    assert row["working_days"] == 26
    assert row["not_recorded"] == 25
    assert row["present"] == 2          # the Sunday mark is still counted as a status


def test_months_in_the_future_have_no_working_days_yet(db):
    row = attendance.month_summary(1, 2027, 3, TODAY, path=db)[0]
    assert row["working_days"] == 0 and row["not_recorded"] == 0


def test_past_months_count_the_whole_month(db):
    row = attendance.month_summary(1, 2026, 11, TODAY, path=db)[0]
    assert row["working_days"] == 25      # November 2026 has 5 Sundays


def test_people_who_joined_mid_month_are_not_blamed_for_earlier_days(db):
    database.add_employee(make_employee(5, "New Joiner", joined=datetime.date(2026, 12, 21)),
                          path=db)
    row = [r for r in attendance.month_summary(1, 2026, 12, TODAY, path=db) if r["id"] == 5][0]
    assert row["working_days"] == 9        # 21 to 30 Dec is 10 days, minus Sunday the 27th