import datetime

import pytest

import config
import employee_import as imp
import employee_store as store
import report_mail
from helpers import parse_id_list

D = datetime.date
TODAY = D(2026, 12, 25)
HEADER = "ID,Name,Birthday,Joining_Date,Color,Snack,Recognition\n"


def run(text, existing=()):
    return imp.analyse_import(text.encode("utf-8"), set(existing), TODAY)


def person(name, birthday=None, joining=None):
    return {"name": name, "birthday": birthday, "joining_date": joining,
            "color": "Blue", "snack": "Cake", "recognition": "Public"}


# ---------- Selected employees ----------
def test_parse_id_list_ranges_and_duplicates():
    assert parse_id_list("101, 105, 110-112, 101") == ([101, 105, 110, 111, 112], [])


def test_parse_id_list_reports_invalid_parts():
    ids, invalid = parse_id_list("5, x, 9-3, -4, 1_0")

    assert ids == [5]
    assert invalid == ["x", "9-3", "-4", "1_0"]


def test_parse_id_list_rejects_huge_ranges():
    assert parse_id_list("1-100000") == ([], ["1-100000"])


def test_selected_report_is_sorted_and_filtered():
    data = {1: person("Sam"), 2: person("Priya"), 3: person("Ravi")}
    report = report_mail.build_report("selected", data, [], TODAY, emp_ids=[3, 1])

    assert [r[0] for r in report["rows"]] == [1, 3]
    assert report["title"] == "Selected employees (2)"


def test_selected_report_rejects_unknown_or_empty():
    data = {1: person("Sam")}

    with pytest.raises(ValueError):
        report_mail.build_report("selected", data, [], TODAY, emp_ids=[99])

    with pytest.raises(ValueError):
        report_mail.build_report("selected", data, [], TODAY, emp_ids=[])


# ---------- Import analysis ----------
def test_valid_rows_are_accepted_and_normalised():
    result = run(HEADER + "1,Sam Lee,1990-05-17,2015-03-01,Blue,Pizza,public\n"
                          "2,Priya Rao,1992-01-10,2018-07-01,Red,Cake,PRIVATE\n")

    assert len(result["accepted"]) == 2
    assert result["rejected"] == []
    assert [e["recognition"] for e in result["accepted"]] == ["Public", "Private"]


def test_day_first_dates_are_understood():
    result = run("ID,Name,Birthday,Joining_Date\n1,Sam Lee,17/05/1990,01-03-2015\n")

    assert result["accepted"][0]["birthday"] == D(1990, 5, 17)
    assert result["accepted"][0]["joining_date"] == D(2015, 3, 1)


def test_bad_rows_are_rejected_with_reasons():
    text = HEADER + (
        "1,Sam Lee,1990-05-17,2015-03-01,Blue,Pizza,Public\n"
        "1,Copy Cat,1990-05-17,2015-03-01,,,\n"
        "7,Existing One,1990-05-17,2015-03-01,,,\n"
        "8,R2D2,1990-05-17,2015-03-01,,,\n"
        "9,Bad Date,31/02/1990,2015-03-01,,,\n"
        "10,Too Young,2015-01-01,2026-01-01,,,\n"
        "11,Early Joiner,1990-05-17,2000-01-01,,,\n"
        "12,Odd Recognition,1990-05-17,2015-03-01,Blue,Pizza,Everyone\n"
    )
    result = run(text, existing={7})
    problems = {r["ID"]: r["Problems"] for r in result["rejected"]}

    assert len(result["accepted"]) == 1
    assert len(result["rejected"]) == 7
    assert "earlier in this file" in problems["1"]
    assert "already exists" in problems["7"]
    assert "letters" in problems["8"]
    assert "not a valid date" in problems["9"]
    assert "Birthday cannot be after" in problems["10"]
    assert "Joining date cannot be before" in problems["11"]
    assert "Public or Private" in problems["12"]


def test_missing_required_column_is_fatal():
    result = run("ID,Name,Birthday\n1,Sam Lee,1990-05-17\n")

    assert "Joining_Date" in result["fatal"]


def test_aliases_and_semicolon_delimiter():
    result = run("ID;Name;DOB;DOJ\n1;Sam Lee;1990-05-17;2015-03-01\n")

    assert len(result["accepted"]) == 1


def test_blank_preferences_are_allowed():
    result = run("ID,Name,Birthday,Joining_Date\n1,Sam Lee,1990-05-17,2015-03-01\n")

    assert result["accepted"][0]["color"] == ""
    assert result["accepted"][0]["recognition"] == ""


@pytest.mark.parametrize("text", ["", "   \n"])
def test_empty_file_is_fatal(text):
    assert run(text)["fatal"] == "The file is empty."


def test_too_many_rows_is_fatal():
    rows = "".join(f"{i},Sam Lee,1990-05-17,2015-03-01\n" for i in range(1, 2002))
    result = run("ID,Name,Birthday,Joining_Date\n" + rows)

    assert "more than" in result["fatal"]
    assert result["accepted"] == []


def test_windows_excel_encoding():
    raw = (HEADER + "1,Jos\xe9 Lee,1990-05-17,2015-03-01,,,\n").encode("cp1252")
    result = imp.analyse_import(raw, set(), TODAY)

    assert result["accepted"][0]["name"] == "José Lee"


def test_template_is_importable():
    result = imp.analyse_import(imp.template_csv_bytes(), set(), TODAY)

    assert len(result["accepted"]) == 1
    assert result["rejected"] == []


# ---------- Saving the batch ----------
@pytest.fixture
def files(tmp_path, monkeypatch):
    emp = tmp_path / "employee.csv"
    pref = tmp_path / "preference.csv"
    emp.write_text("ID,Name,Birthday,Joining_Date\n1,Aarav,1990-05-17,2015-03-01\n",
                   encoding="utf-8")
    pref.write_text("ID,Color,Snack,Recognition\n1,Blue,Pizza,Public\n", encoding="utf-8")
    monkeypatch.setattr(config, "EMPLOYEE_FILE", str(emp))
    monkeypatch.setattr(config, "PREFERENCE_FILE", str(pref))
    return emp, pref


def employee(emp_id, name):
    return {"id": emp_id, "name": name, "birthday": D(1990, 5, 17),
            "joining_date": D(2015, 3, 1), "color": "Blue", "snack": "Pizza",
            "recognition": "Public"}


def test_append_employees_writes_both_files_with_backups(files):
    emp, pref = files
    store.append_employees([employee(5, "Sam Lee"), employee(6, "Priya Rao")])

    assert "5,Sam Lee,1990-05-17,2015-03-01" in emp.read_text(encoding="utf-8")
    assert "6,Blue,Pizza,Public" in pref.read_text(encoding="utf-8")
    assert "Sam" not in (emp.parent / "employee.csv.bak").read_text(encoding="utf-8")
    assert not (emp.parent / "employee.csv.tmp").exists()


def test_append_employees_handles_missing_final_newline(files):
    emp, pref = files
    emp.write_text("ID,Name,Birthday,Joining_Date\n1,Aarav,1990-05-17,2015-03-01",
                   encoding="utf-8")

    store.append_employees([employee(5, "Sam Lee")])
    lines = emp.read_text(encoding="utf-8").splitlines()

    assert "1,Aarav,1990-05-17,2015-03-01" in lines
    assert "5,Sam Lee,1990-05-17,2015-03-01" in lines


def test_append_employees_failure_changes_nothing(files, tmp_path, monkeypatch):
    emp, pref = files
    before = emp.read_text(encoding="utf-8")
    monkeypatch.setattr(config, "PREFERENCE_FILE", str(tmp_path / "missing.csv"))

    with pytest.raises(OSError):
        store.append_employees([employee(5, "Sam Lee")])

    assert emp.read_text(encoding="utf-8") == before
    assert not (tmp_path / "employee.csv.tmp").exists()