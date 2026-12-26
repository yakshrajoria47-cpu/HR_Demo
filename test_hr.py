import reports
import io
from openpyxl import load_workbook

from event_views import (event_summary, view_custom_month,
                         view_multiple_months, view_upcoming)
from events import build_event_summary
from excel_report import build_hr_workbook, export_full_workbook
from helpers import has_employees
from preferences import (celebration_plan_rows, employee_preference_report,
                         missing_preference_rows, preference_summary_rows)
from quality import build_quality_report, data_quality_summary
from reports import birthday_report_rows, generate_separate_reports,rows_to_csv_bytes, rows_to_xlsx_bytes

import database
from employee_actions import add_employee, update_employee
from employee_store import birthday_limits, check_preference, joining_limits
import datetime

import pytest

import data_loader
from error_log import data_errors
from events import get_monthly_events, get_upcoming_events, next_occurrence
from helpers import (InputCancelled, ask_choice, ask_date, ask_int, ask_text,
                     ask_yes_no, clean_pref, days_away_label, parse_date,
                     parse_month_input, parse_month_list, validate_name,
                     years_between)
from quality import find_record_issues, quality_rating

D = datetime.date


# ---------- Setup helpers ----------
@pytest.fixture(autouse=True)
def clear_error_log():
    """Start every test with an empty error list."""
    data_errors.clear()


def make_employee(name="Test", birthday=None, joining=None,
                  color="Blue", snack="Pizza", recognition="Public"):
    """One fake employee, shaped like the entries in `common`."""
    return {
        "name": name,
        "birthday": birthday,
        "joining_date": joining,
        "color": color,
        "snack": snack,
        "recognition": recognition,
    }


# ---------- Month parsing ----------
def test_month_input_number_and_names():
    assert parse_month_input("5") == 5
    assert parse_month_input("may") == 5
    assert parse_month_input("MAY") == 5
    assert parse_month_input("dec") == 12


@pytest.mark.parametrize("bad", ["0", "13", "", "foo"])
def test_month_input_rejects_bad_values(bad):
    assert parse_month_input(bad) is None


def test_month_list_simple_and_range():
    assert parse_month_list("1,3,5") == ([1, 3, 5], [])
    assert parse_month_list("jan-mar") == ([1, 2, 3], [])


def test_month_list_wraps_around_the_year():
    assert parse_month_list("nov-feb")[0] == [11, 12, 1, 2]


def test_month_list_all_and_no_duplicates():
    assert parse_month_list("all")[0] == list(range(1, 13))
    assert parse_month_list("1,1-3,feb")[0] == [1, 2, 3]


def test_month_list_reports_invalid_parts():
    months, invalid = parse_month_list("jan, foo, mar")
    assert months == [1, 3]
    assert invalid == ["foo"]


# ---------- Small helpers ----------
def test_parse_date_valid():
    assert parse_date("2000-05-17", "f.csv", 2, 1, "A", "Birthday") == D(2000, 5, 17)
    assert data_errors == []


@pytest.mark.parametrize("bad", ["2000-13-45", "17/05/2000", ""])
def test_parse_date_invalid_returns_none_and_logs(bad):
    assert parse_date(bad, "f.csv", 2, 1, "A", "Birthday") is None
    assert len(data_errors) == 1


def test_years_between_counts_completed_years():
    assert years_between(D(2000, 5, 17), D(2026, 5, 16)) == 25
    assert years_between(D(2000, 5, 17), D(2026, 5, 17)) == 26


def test_clean_pref():
    assert clean_pref("pizza") == "Pizza"
    assert clean_pref("  PIZZA ") == "Pizza"
    assert clean_pref("") == "Not provided"
    assert clean_pref(None) == "Not provided"
    assert clean_pref("not provided") == "Not provided"


def test_days_away_label():
    assert days_away_label(0) == "Today"
    assert days_away_label(1) == "Tomorrow"
    assert days_away_label(5) == "In 5 days"


# ---------- Events ----------
def test_monthly_events_finds_birthday_and_anniversary():
    data = {1: make_employee("Aarav", birthday=D(1990, 3, 10), joining=D(2015, 3, 20))}

    march = get_monthly_events(data, 3)

    assert sorted(e["Event"] for e in march) == ["Birthday", "Work Anniversary"]
    assert get_monthly_events(data, 4) == []


def test_next_occurrence():
    original = D(1990, 12, 25)

    assert next_occurrence(original, D(2026, 12, 22)) == D(2026, 12, 25)
    assert next_occurrence(original, D(2026, 12, 25)) == D(2026, 12, 25)   # today counts
    assert next_occurrence(original, D(2026, 12, 26)) == D(2027, 12, 25)   # next year


def test_next_occurrence_leap_day_in_non_leap_year():
    assert next_occurrence(D(2000, 2, 29), D(2027, 1, 1)) == D(2027, 2, 28)


def test_upcoming_events_cross_the_new_year():
    data = {1: make_employee("Diya", birthday=D(1990, 1, 5))}

    events = get_upcoming_events(data, D(2026, 12, 22), 30)

    assert len(events) == 1
    assert events[0]["Date"] == D(2027, 1, 5)
    assert events[0]["Days Away"] == 14


def test_upcoming_events_respect_the_window():
    data = {1: make_employee(birthday=D(1990, 3, 1))}

    assert get_upcoming_events(data, D(2026, 12, 22), 30) == []


def test_anniversary_needs_a_completed_year():
    data = {
        1: make_employee("New", joining=D(2026, 12, 25)),       # joins this year
        2: make_employee("Old", joining=D(2020, 12, 25)),       # 6 years
    }

    events = get_upcoming_events(data, D(2026, 12, 22), 30)

    assert [e["Name"] for e in events] == ["Old"]
    assert events[0]["Years"] == 6


# ---------- Data quality ----------
@pytest.mark.parametrize("percent, rating", [
    (100, "Excellent"), (95, "Excellent"),
    (90, "Good"), (85, "Good"),
    (75, "Fair"), (70, "Fair"),
    (69.9, "Needs attention"),
])
def test_quality_rating(percent, rating):
    assert quality_rating(percent) == rating


def test_clean_record_has_no_issues():
    data = {1: make_employee(birthday=D(1990, 5, 17), joining=D(2015, 3, 1))}

    assert find_record_issues(data, D(2026, 12, 22)) == {}


def test_future_birthday_is_flagged():
    data = {1: make_employee(birthday=D(2030, 1, 1), joining=D(2015, 3, 1))}

    issues = find_record_issues(data, D(2026, 12, 22))

    assert ("Suspicious date", "Birthday is in the future") in issues[1]


def test_duplicate_name_and_birthday_is_flagged():
    data = {
        1: make_employee("Sam", birthday=D(1990, 5, 17), joining=D(2015, 3, 1)),
        2: make_employee("Sam", birthday=D(1990, 5, 17), joining=D(2018, 3, 1)),
    }

    issues = find_record_issues(data, D(2026, 12, 22))

    assert any(category == "Possible duplicate" for category, _ in issues[1])


def test_invalid_recognition_is_flagged():
    data = {1: make_employee(birthday=D(1990, 5, 17), joining=D(2015, 3, 1),
                             recognition="Everyone")}

    issues = find_record_issues(data, D(2026, 12, 22))

    assert any(category == "Invalid value" for category, _ in issues[1])


# ---------- Loading CSV files ----------
def test_duplicate_id_keeps_first_record_and_logs(tmp_path, monkeypatch):
    csv_file = tmp_path / "employee.csv"
    csv_file.write_text(
        "ID,Name,Birthday,Joining_Date\n"
        "1,Aarav,1990-05-17,2015-03-01\n"
        "1,Copy,1991-01-01,2016-01-01\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(data_loader, "EMPLOYEE_FILE", str(csv_file))

    employees = data_loader.load_employees()

    assert list(employees) == [1]
    assert employees[1]["name"] == "Aarav"
    assert any("Duplicate ID" in e["Reason"] for e in data_errors)


def test_missing_and_non_numeric_id_rows_are_skipped(tmp_path, monkeypatch):
    csv_file = tmp_path / "employee.csv"
    csv_file.write_text(
        "ID,Name,Birthday,Joining_Date\n"
        ",NoId,1990-05-17,2015-03-01\n"
        "abc,BadId,1990-05-17,2015-03-01\n"
        "2,Good,1990-05-17,2015-03-01\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(data_loader, "EMPLOYEE_FILE", str(csv_file))

    employees = data_loader.load_employees()

    assert list(employees) == [2]
    assert len(data_errors) == 2


def test_missing_file_exits_with_a_message(tmp_path, monkeypatch):
    monkeypatch.setattr(data_loader, "EMPLOYEE_FILE", str(tmp_path / "nope.csv"))

    with pytest.raises(SystemExit):
        data_loader.load_employees()


def test_renamed_column_exits_with_a_message(tmp_path, monkeypatch):
    csv_file = tmp_path / "employee.csv"
    csv_file.write_text("ID,Name,DOB,Joining_Date\n1,A,1990-05-17,2015-03-01\n",
                        encoding="utf-8")
    monkeypatch.setattr(data_loader, "EMPLOYEE_FILE", str(csv_file))

    with pytest.raises(SystemExit):
        data_loader.load_employees()

# ---------- Validated input ----------
def feed(monkeypatch, *answers):
    """Pretend the user typed these answers, one per prompt."""
    replies = iter(answers)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(replies))


def test_ask_int_reprompts_until_valid(monkeypatch):
    feed(monkeypatch, "abc", "", "1_0", "42")
    assert ask_int("ID: ") == 42


def test_ask_int_enforces_range(monkeypatch):
    feed(monkeypatch, "0", "101", "50")
    assert ask_int("Days: ", minimum=1, maximum=100) == 50


@pytest.mark.parametrize("word", ["cancel", "CANCEL", "  Cancel  "])
def test_cancel_works_in_any_case(monkeypatch, word):
    feed(monkeypatch, word)

    with pytest.raises(InputCancelled):
        ask_int("ID: ")


def test_cancel_works_for_every_helper(monkeypatch):
    askers = [
        lambda: ask_text("x"),
        lambda: ask_date("x"),
        lambda: ask_yes_no("x"),
        lambda: ask_choice("x", ["A", "B"]),
    ]

    for asker in askers:
        feed(monkeypatch, "cancel")

        with pytest.raises(InputCancelled):
            asker()


def test_ask_date_reprompts_until_valid(monkeypatch):
    feed(monkeypatch, "17/05/2000", "2000-5-7", "2000-13-01", "2000-05-07")
    assert ask_date("Birthday: ") == D(2000, 5, 7)


def test_ask_date_enforces_limits(monkeypatch):
    feed(monkeypatch, "2030-01-01", "1900-01-01", "2020-01-01")

    result = ask_date("Date: ", earliest=D(1950, 1, 1), latest=D(2026, 12, 23))

    assert result == D(2020, 1, 1)


def test_ask_yes_no(monkeypatch):
    feed(monkeypatch, "maybe", "Y")
    assert ask_yes_no("Save? ") is True

    feed(monkeypatch, "NO")
    assert ask_yes_no("Save? ") is False


def test_ask_yes_no_uses_default_on_blank(monkeypatch):
    feed(monkeypatch, "")
    assert ask_yes_no("Save? ", default=False) is False


def test_ask_choice_ignores_case_and_returns_canonical(monkeypatch):
    feed(monkeypatch, "everyone", "PRIVATE")
    assert ask_choice("Recognition: ", ["Public", "Private"]) == "Private"


def test_ask_text_rejects_blank(monkeypatch):
    feed(monkeypatch, "", "   ", "Sam")
    assert ask_text("Name: ") == "Sam"


def test_ask_text_allows_blank_when_asked(monkeypatch):
    feed(monkeypatch, "")
    assert ask_text("Color: ", allow_blank=True) == ""


def test_ask_text_max_length(monkeypatch):
    feed(monkeypatch, "x" * 31, "ok")
    assert ask_text("Snack: ", max_length=30) == "ok"


def test_ask_text_uses_validator(monkeypatch):
    feed(monkeypatch, "R2D2", "Rita")
    assert ask_text("Name: ", validator=validate_name) == "Rita"


@pytest.mark.parametrize("name", ["Aarav", "Mary-Ann O'Neil", "विवेक"])
def test_validate_name_accepts(name):
    assert validate_name(name) is None


@pytest.mark.parametrize("name", ["A", "R2D2", "Bob@", "x" * 51, "---"])
def test_validate_name_rejects(name):
    assert validate_name(name) is not None

# ---------- Add / Update with the validated prompts ----------


def test_birthday_limits():
    today = D(2026, 12, 23)

    assert birthday_limits(today) == (D(1945, 12, 24), D(2010, 12, 23))
    # joined 2015-03-01, so must have been born by 1999-03-01 to be 16 at joining
    assert birthday_limits(today, D(2015, 3, 1))[1] == D(1999, 3, 1)


def test_joining_limits():
    today = D(2026, 12, 23)

    assert joining_limits(today, D(2000, 5, 17)) == (D(2016, 5, 17), today)
    assert joining_limits(today) == (None, today)


@pytest.mark.parametrize("text, ok", [("Blue", True), ("Dark green", True),
                                      ("=SUM(A1)", False), ("@cmd", False)])
def test_validate_preference(text, ok):
    assert (check_preference(text, "Color") is None) is ok






# ---------- Empty data: nothing may crash ----------
def test_has_employees_prints_a_reason(capsys):
    assert has_employees({}) is False
    assert "No employees are loaded" in capsys.readouterr().out
    assert has_employees({1: make_employee()}) is True


def test_logic_functions_handle_no_employees():
    today = D(2026, 12, 23)

    assert get_monthly_events({}, 3) == []
    assert get_upcoming_events({}, today, 30) == []
    assert build_event_summary({}, 2026)["totals_by_month"] == [0] * 12
    assert build_event_summary({}, 2026)["busiest"] == []
    assert birthday_report_rows({}, [12], 2026)[1] == []
    assert celebration_plan_rows({}, [12], 2026)[1] == []
    assert missing_preference_rows({})[1] == []
    assert preference_summary_rows({})[1] == []


def test_quality_report_with_no_employees():
    report = build_quality_report({}, [], D(2026, 12, 23))

    assert report["total"] == 0
    assert report["rating"] == "No data"
    assert report["clean_pct"] == 0


def test_workbook_builds_with_no_employees():
    wb = build_hr_workbook({}, [], D(2026, 12, 23))

    assert wb.sheetnames[:3] == ["Summary", "December Events", "Upcoming 30 Days"]


def test_empty_sheets_show_a_message():
    wb = build_hr_workbook({}, [], D(2026, 12, 23))

    assert "No birthdays" in wb["December Events"]["A2"].value
    assert "No events" in wb["Upcoming 30 Days"]["A2"].value


def test_export_full_workbook_creates_no_file_without_employees(tmp_path, capsys):
    target = tmp_path / "out.xlsx"

    export_full_workbook({}, [], path=str(target))

    assert not target.exists()
    assert "No employees" in capsys.readouterr().out


@pytest.mark.parametrize("view", [view_custom_month, view_multiple_months,
                                  view_upcoming, event_summary])
def test_event_views_with_no_employees(view, capsys):
    view({})     # no input is faked: a view that asks for input first would fail here

    assert "No employees" in capsys.readouterr().out


def test_data_quality_summary_with_no_employees(capsys):
    data_quality_summary({}, [])

    assert "No employees" in capsys.readouterr().out


def test_preference_report_with_no_employees(monkeypatch, capsys):
    feed(monkeypatch, "2")
    employee_preference_report({})

    assert "No employees" in capsys.readouterr().out


def test_separate_reports_with_no_employees(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(reports, "REPORT_FOLDER", str(tmp_path / "reports"))

    feed(monkeypatch, "1")          # birthday report, and nothing else is asked
    generate_separate_reports({}, [])

    assert "No employees" in capsys.readouterr().out
    assert not (tmp_path / "reports").exists()


def test_separate_reports_all_with_nothing_to_report(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(reports, "REPORT_FOLDER", str(tmp_path / "reports"))

    feed(monkeypatch, "5")          # no format question is asked when nothing is saved
    generate_separate_reports({}, [])

    assert "nothing to report" in capsys.readouterr().out
    assert not (tmp_path / "reports").exists()


def test_separate_reports_with_only_errors_creates_only_the_error_file(tmp_path, monkeypatch):
    monkeypatch.setattr(reports, "REPORT_FOLDER", str(tmp_path / "reports"))
    errors = [{"Source": "employee.csv", "Line": 2, "ID": None, "Name": "x",
               "Field": "ID", "Raw Value": "abc",
               "Reason": "Missing or non-numeric ID. Row skipped."}]

    feed(monkeypatch, "5", "1")     # all reports, CSV format
    generate_separate_reports({}, errors)

    files = list((tmp_path / "reports").iterdir())

    assert len(files) == 1
    assert files[0].name.startswith("data_errors_")    

def test_rows_to_csv_bytes_has_header_and_bom():
    data = rows_to_csv_bytes(["ID", "Name"], [[1, "विवेक"]])

    assert data.startswith(b"\xef\xbb\xbf")
    assert "1,विवेक" in data.decode("utf-8-sig")


def test_rows_to_xlsx_bytes_is_a_real_workbook():
    data = rows_to_xlsx_bytes(["ID", "Name"], [[1, "Aarav"]], "1F4E78")
    ws = load_workbook(io.BytesIO(data)).active

    assert [c.value for c in ws[1]] == ["ID", "Name"]
    assert [c.value for c in ws[2]] == [1, "Aarav"]
@pytest.fixture
def dbfile(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "test.db"))
    database.init_db()


def stored(emp_id=1, name="Aarav"):
    return {"id": emp_id, "name": name, "birthday": D(1990, 5, 17),
            "joining_date": D(2015, 3, 1), "color": "Blue", "snack": "Pizza",
            "recognition": "Public"}


def one_employee(dbfile):
    database.add_employee(stored())
    return database.load_all()          # employees, preferences, common


def test_add_employee_saves_to_database_and_memory(dbfile, monkeypatch):
    employees, preferences, common = {}, {}, {}

    feed(monkeypatch, "5", "Sam Lee", "1990-05-17", "2015-03-01",
         "Blue", "Pizza", "public", "yes")
    add_employee(employees, preferences, common)

    assert common[5]["recognition"] == "Public"
    assert database.load_all()[2][5]["birthday"] == D(1990, 5, 17)
    assert database.load_all()[2][5]["name"] == "Sam Lee"


def test_add_employee_reasks_until_every_answer_is_valid(dbfile, monkeypatch):
    employees, preferences, common = {1: {}}, {1: {}}, {}

    feed(monkeypatch,
         "1",                         # ID already exists
         "2",
         "R2D2", "Rita",              # digits in name
         "2015-01-01", "2000-01-01",  # too young, then fine
         "2010-01-01", "2020-01-01",  # joined at age 10, then fine
         "Blue", "Pizza",
         "Everyone", "Private",       # invalid recognition, then fine
         "yes")
    add_employee(employees, preferences, common)

    assert common[2]["name"] == "Rita"
    assert database.load_all()[2][2]["recognition"] == "Private"


def test_add_employee_cancel_saves_nothing(dbfile, monkeypatch):
    employees, preferences, common = {}, {}, {}

    feed(monkeypatch, "7", "cancel")
    add_employee(employees, preferences, common)

    assert common == {} and database.load_all()[2] == {}


def test_add_employee_answering_no_saves_nothing(dbfile, monkeypatch):
    employees, preferences, common = {}, {}, {}

    feed(monkeypatch, "7", "Sam Lee", "1990-05-17", "2015-03-01",
         "Blue", "Pizza", "Public", "no")
    add_employee(employees, preferences, common)

    assert common == {} and database.load_all()[2] == {}


def test_update_snack(dbfile, monkeypatch):
    employees, preferences, common = one_employee(dbfile)

    feed(monkeypatch, "1", "5", "Cake", "yes")
    update_employee(employees, preferences, common)

    assert database.load_all()[2][1]["snack"] == "Cake"
    assert preferences[1]["snack"] == "Cake"
    assert common[1]["snack"] == "Cake"


def test_update_recognition_reasks_until_valid(dbfile, monkeypatch):
    employees, preferences, common = one_employee(dbfile)

    feed(monkeypatch, "1", "6", "Everyone", "private", "yes")
    update_employee(employees, preferences, common)

    assert common[1]["recognition"] == "Private"
    assert database.load_all()[2][1]["recognition"] == "Private"


def test_update_birthday_must_leave_the_employee_16_at_joining(dbfile, monkeypatch):
    employees, preferences, common = one_employee(dbfile)

    # joined 2015-03-01: 2005-01-01 is rejected, 1995-01-01 accepted
    feed(monkeypatch, "1", "2", "2005-01-01", "1995-01-01", "yes")
    update_employee(employees, preferences, common)

    assert common[1]["birthday"] == D(1995, 1, 1)
    assert employees[1]["birthday"] == D(1995, 1, 1)
    assert database.load_all()[2][1]["birthday"] == D(1995, 1, 1)


def test_update_unknown_id_changes_nothing(dbfile, monkeypatch):
    employees, preferences, common = one_employee(dbfile)

    feed(monkeypatch, "99")
    update_employee(employees, preferences, common)

    assert database.load_all()[2][1]["name"] == "Aarav"
