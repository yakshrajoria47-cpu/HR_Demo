import datetime
import io

from openpyxl import Workbook

import database
import employee_import

TODAY = datetime.date(2026, 12, 28)


def csv_file(*lines):
    return "\n".join(lines).encode("utf-8")


def make_xlsx(rows):
    wb = Workbook()
    ws = wb.active

    for row in rows:
        ws.append(row)

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


HEADER = "ID,Name,Birthday,Joining_Date,Department,Designation,Phone,Email,Status"


def test_profile_columns_are_accepted_and_kept():
    raw = csv_file(HEADER,
                   "1,Asha Rao,1990-05-17,2020-03-02,Sales,Manager,+91 98765 43210,"
                   "asha@example.com,On leave")
    result = employee_import.analyse_import(raw, set(), TODAY)
    assert result["fatal"] is None
    emp = result["accepted"][0]
    assert emp["department"] == "Sales"
    assert emp["designation"] == "Manager"
    assert emp["phone"] == "+91 98765 43210"
    assert emp["email"] == "asha@example.com"
    assert emp["status"] == "On leave"
    assert result["ignored_columns"] == []


def test_column_aliases_are_understood():
    raw = csv_file("Employee ID,Full Name,DOB,Date of Joining,Dept,Job Title,Mobile,"
                   "Email Address,Employment Status",
                   "2,Bilal Khan,1988-01-02,2015-06-01,HR,Lead,9876543210,"
                   "b@example.com,active")
    emp = employee_import.analyse_import(raw, set(), TODAY)["accepted"][0]
    assert (emp["department"], emp["designation"]) == ("HR", "Lead")
    assert emp["phone"] == "9876543210"
    assert emp["status"] == "Active"


def test_empty_profile_cells_are_left_out():
    raw = csv_file(HEADER, "3,Chitra Nair,1991-02-03,2019-04-05,,,,,")
    emp = employee_import.analyse_import(raw, set(), TODAY)["accepted"][0]
    for field in database.PROFILE_FIELDS:
        assert field not in emp


def test_file_without_profile_columns_still_works():
    raw = csv_file("ID,Name,Birthday,Joining_Date", "4,Dev Patel,1985-07-08,2010-09-10")
    result = employee_import.analyse_import(raw, set(), TODAY)
    assert len(result["accepted"]) == 1
    assert "department" not in result["accepted"][0]


def test_bad_email_rejects_only_that_row():
    raw = csv_file(HEADER,
                   "5,Esha Das,1990-01-01,2020-01-01,IT,Dev,,esha@example.com,",
                   "6,Farid Ali,1990-01-01,2020-01-01,IT,Dev,,not-an-email,")
    result = employee_import.analyse_import(raw, set(), TODAY)
    assert [e["id"] for e in result["accepted"]] == [5]
    assert len(result["rejected"]) == 1
    assert "Email" in result["rejected"][0]["Problems"]


def test_bad_status_and_bad_phone_are_reported():
    raw = csv_file(HEADER, "7,Gita Rao,1990-01-01,2020-01-01,IT,Dev,123,,Flying")
    rejected = employee_import.analyse_import(raw, set(), TODAY)["rejected"][0]
    assert "Phone" in rejected["Problems"]
    assert "Status" in rejected["Problems"]


def test_template_has_profile_columns_and_imports_cleanly():
    raw = employee_import.template_csv_bytes()
    header = raw.decode("utf-8-sig").splitlines()[0]
    assert "Department" in header and "Status" in header
    result = employee_import.analyse_import(raw, set(), TODAY)
    assert result["fatal"] is None
    assert len(result["accepted"]) == 1 and not result["rejected"]


def test_xlsx_file_is_imported():
    raw = make_xlsx([
        ["ID", "Name", "Birthday", "Joining_Date", "Department", "Phone", "Status"],
        [1, "Asha Rao", datetime.datetime(1990, 5, 17), datetime.datetime(2020, 3, 2),
         "Sales", 9876543210, "Active"],
        [2, "Bilal Khan", "27/03/1992", "01/06/2018", "HR", None, None],
    ])
    result = employee_import.analyse_upload(raw, "team.xlsx", set(), TODAY)
    assert result["fatal"] is None
    first, second = result["accepted"]
    assert first["id"] == 1 and first["birthday"] == datetime.date(1990, 5, 17)
    assert first["phone"] == "9876543210"
    assert second["birthday"] == datetime.date(1992, 3, 27)
    assert "phone" not in second


def test_xlsx_line_numbers_match_excel_rows():
    raw = make_xlsx([
        ["ID", "Name", "Birthday", "Joining_Date"],
        [1, "Asha Rao", "1990-05-17", "2020-03-02"],
        [None, None, None, None],
        [3, "Chitra Nair", "not a date", "2020-03-02"],
    ])
    result = employee_import.analyse_upload(raw, "team.xlsx", set(), TODAY)
    assert result["rejected"][0]["Line"] == 4


def test_broken_xlsx_gives_a_clear_message_not_a_crash():
    result = employee_import.analyse_upload(b"this is not a zip", "team.xlsx", set(), TODAY)
    assert "could not be read" in result["fatal"]


def test_old_xls_files_are_refused_politely():
    result = employee_import.analyse_upload(b"x", "team.xls", set(), TODAY)
    assert ".xlsx" in result["fatal"]


def test_csv_through_analyse_upload_matches_analyse_import():
    raw = csv_file("ID,Name,Birthday,Joining_Date", "4,Dev Patel,1985-07-08,2010-09-10")
    assert (employee_import.analyse_upload(raw, "team.csv", set(), TODAY)
            == employee_import.analyse_import(raw, set(), TODAY))


def test_imported_profiles_are_saved_to_the_database(tmp_path):
    path = str(tmp_path / "import.db")
    database.init_db(path)
    raw = csv_file(HEADER,
                   "1,Asha Rao,1990-05-17,2020-03-02,Sales,Manager,,,On leave",
                   "2,Bilal Khan,1988-01-02,2015-06-01,,,,,")
    accepted = employee_import.analyse_import(raw, set(), TODAY)["accepted"]
    database.add_employees(accepted, path=path)
    saved = database.load_profiles(path=path)
    assert saved[1]["department"] == "Sales" and saved[1]["status"] == "On leave"
    assert saved[2]["department"] == "" and saved[2]["status"] == "Active"
    