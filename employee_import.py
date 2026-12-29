import csv
import datetime
import io
import os
import re
import database
import sqlite3

from openpyxl import load_workbook

import employee_store as store
from helpers import InputCancelled, ask_text, ask_yes_no
from reports import rows_to_csv_bytes

MAX_IMPORT_ROWS = 2000
MAX_FILE_BYTES = 1_000_000
TEMPLATE_NAME = "employee_import_template.csv"

REQUIRED = {"id": "ID", "name": "Name", "birthday": "Birthday",
            "joining_date": "Joining_Date"}
OPTIONAL = ["color", "snack", "recognition"] + list(database.PROFILE_FIELDS)
XLSX_MAX_COLUMNS = 30

ALIASES = {
    "employee_id": "id", "emp_id": "id",
    "full_name": "name", "employee_name": "name",
    "dob": "birthday", "date_of_birth": "birthday", "birth_date": "birthday",
    "doj": "joining_date", "date_of_joining": "joining_date",
    "joining": "joining_date", "join_date": "joining_date",
    "favorite_color": "color", "favourite_color": "color",
    "favorite_snack": "snack", "favourite_snack": "snack",
    "preferred_recognition": "recognition",
    "dept": "department",
    "job_title": "designation", "title": "designation", "position": "designation",
    "role": "designation",
    "mobile": "phone", "mobile_number": "phone", "phone_number": "phone",
    "contact": "phone", "contact_number": "phone",
    "email_address": "email", "e_mail": "email", "mail": "email",
    "employment_status": "status", "employee_status": "status",
}


def template_csv_bytes():
    text = ("ID,Name,Birthday,Joining_Date,Color,Snack,Recognition,"
            "Department,Designation,Phone,Email,Status\r\n"
            "1,Aarav Sharma,1995-03-27,2022-06-01,Blue,Pizza,Public,"
            "Sales,Executive,+91 90000 00001,aarav@example.com,Active\r\n")
    return text.encode("utf-8-sig")


def decode_csv_bytes(raw):
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:              # files saved by Excel on Windows
        return raw.decode("cp1252", errors="replace")


def normalise_header(text):
    key = re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_")
    return ALIASES.get(key, key)


def parse_import_date(text):
    """YYYY-MM-DD, DD/MM/YYYY or DD-MM-YYYY (day first). Returns a date or None."""
    for form in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.datetime.strptime(text.strip(), form).date()
        except ValueError:
            continue
    return None


def _date_problem(label, text):
    if not text:
        return f"{label} is missing."
    return (f"{label} '{text}' is not a valid date "
            "(use YYYY-MM-DD or DD/MM/YYYY).")


def check_row(values, taken_ids, existing_ids, today):
    """Returns (employee dict, []) or (None, [problems])."""
    problems = []
    raw_id = values["id"]
    emp_id = None

    if raw_id.isascii() and raw_id.isdigit():
        emp_id = int(raw_id)

        if emp_id in existing_ids:
            problems.append("ID already exists in your data.")
        elif emp_id in taken_ids:
            problems.append("ID appears earlier in this file.")
        else:
            problem = store.check_id(emp_id, set())
            if problem:
                problems.append(problem)
    else:
        problems.append("ID is missing or not a whole number.")

    problem = store.check_name(values["name"])
    if problem:
        problems.append(problem)

    birthday = parse_import_date(values["birthday"])
    good_birthday = None

    if birthday is None:
        problems.append(_date_problem("Birthday", values["birthday"]))
    else:
        earliest, latest = store.birthday_limits(today)
        problem = store.check_date_in_range(birthday, earliest, latest, "Birthday")

        if problem:
            problems.append(problem)
        else:
            good_birthday = birthday

    joining = parse_import_date(values["joining_date"])

    if joining is None:
        problems.append(_date_problem("Joining date", values["joining_date"]))
    else:
        earliest, latest = store.joining_limits(today, good_birthday)
        problem = store.check_date_in_range(joining, earliest, latest, "Joining date")
        if problem:
            problems.append(problem)

    color, snack = values["color"], values["snack"]
    recognition = values["recognition"].capitalize()

    for text, label in ((color, "Color"), (snack, "Snack")):
        if text:
            problem = store.check_preference(text, label)
            if problem:
                problems.append(problem)

    if recognition:
        problem = store.check_recognition(recognition)
        if problem:
            problems.append(problem)

    # Profile columns are all optional. Only the ones that were filled in are kept.
    profile = {}

    for field in database.PROFILE_FIELDS:
        text = values.get(field, "")

        if not text.strip():
            continue

        try:
            profile[field] = database.clean_profile_value(field, text)
        except ValueError as error:
            problems.append(str(error))

    if problems:
        return None, problems

    return {"id": emp_id, "name": values["name"], "birthday": birthday,
            "joining_date": joining, "color": color, "snack": snack,
            "recognition": recognition, **profile}, []


def _cell_text(value):
    """One Excel cell as plain text for the CSV checker."""
    if value is None:
        return ""

    if isinstance(value, datetime.datetime):
        return value.date().isoformat()

    if isinstance(value, datetime.date):
        return value.isoformat()

    if isinstance(value, float) and value.is_integer():
        return str(int(value))

    return " ".join(str(value).split())


def xlsx_to_csv_text(raw):
    """Turn the first sheet of an .xlsx file into CSV text, one line per sheet row
    (so line numbers match the Excel row numbers). Raises ValueError."""
    try:
        workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as error:      # openpyxl raises many different error types
        raise ValueError("That file could not be read as an Excel (.xlsx) file. "
                         "Save it as .xlsx or CSV and try again.") from error

    try:
        if not workbook.worksheets:
            raise ValueError("The Excel file has no sheets.")

        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        sheet = workbook.worksheets[0]

        for count, row in enumerate(
                sheet.iter_rows(max_col=XLSX_MAX_COLUMNS, values_only=True), start=1):
            if count > MAX_IMPORT_ROWS + 100:      # never read an endless sheet
                break

            writer.writerow([_cell_text(value) for value in row])

        return out.getvalue()
    finally:
        workbook.close()


def analyse_upload(raw, filename, existing_ids, today):
    """Like analyse_import, but also accepts an .xlsx file (chosen by file name)."""
    name = (filename or "").lower()

    if name.endswith((".xlsx", ".xls")):
        try:
            if name.endswith(".xls"):
                raise ValueError("Old .xls files are not supported. "
                                 "Save the sheet as .xlsx or CSV and try again.")

            raw = xlsx_to_csv_text(raw)
        except ValueError as error:
            return {"fatal": str(error), "total": 0, "accepted": [], "rejected": [],
                    "ignored_columns": []}

    return analyse_import(raw, existing_ids, today)


def analyse_import(raw, existing_ids, today):
    """Check a whole file without saving anything.
    Returns {"fatal", "total", "accepted", "rejected", "ignored_columns"}."""
    result = {"fatal": None, "total": 0, "accepted": [], "rejected": [],
              "ignored_columns": []}
    text = decode_csv_bytes(raw) if isinstance(raw, bytes) else raw

    if not text.strip():
        result["fatal"] = "The file is empty."
        return result

    first_line = text.lstrip().splitlines()[0]
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","

    try:
        rows = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        header = next((r for r in rows if any(c.strip() for c in r)), None)

        columns = {}

        for index, name in enumerate(header or []):
            key = normalise_header(name)

            if (key in REQUIRED or key in OPTIONAL) and key not in columns:
                columns[key] = index
            elif name.strip():
                result["ignored_columns"].append(name.strip())

        missing = [label for key, label in REQUIRED.items() if key not in columns]

        if missing:
            found = ", ".join(h.strip() for h in (header or []) if h.strip())
            result["fatal"] = (f"Missing required column(s): {', '.join(missing)}. "
                               f"Found: {found}.")
            return result

        taken = set()

        for row in rows:
            if not any(c.strip() for c in row):
                continue

            result["total"] += 1

            if result["total"] > MAX_IMPORT_ROWS:
                result["fatal"] = (f"The file has more than {MAX_IMPORT_ROWS} rows. "
                                   "Split it into smaller files.")
                result["accepted"], result["rejected"] = [], []
                return result

            values = {key: "" for key in list(REQUIRED) + OPTIONAL}

            for key, index in columns.items():
                if index < len(row):
                    values[key] = row[index].strip()

            employee, problems = check_row(values, taken, existing_ids, today)

            if problems:
                result["rejected"].append({"Line": rows.line_num, "ID": values["id"],
                                           "Name": values["name"],
                                           "Problems": "; ".join(problems)})
            else:
                taken.add(employee["id"])
                result["accepted"].append(employee)

    except csv.Error as error:
        result["fatal"] = f"The file could not be read as CSV: {error}"

    return result


def rejected_rows(rejected):
    return (["Line", "ID", "Name", "Problems"],
            [[r["Line"], r["ID"], r["Name"], r["Problems"]] for r in rejected])


def add_to_memory(accepted, employees, preferences, common):
    for e in accepted:
        employees[e["id"]] = {"name": e["name"], "birthday": e["birthday"],
                              "joining_date": e["joining_date"]}
        preferences[e["id"]] = {"color": e["color"], "snack": e["snack"],
                                "recognition": e["recognition"]}
        common[e["id"]] = {**employees[e["id"]], **preferences[e["id"]]}


# ---------- Menu ----------
def import_menu(employees, preferences, common):
    print("\n===== IMPORT EMPLOYEES FROM CSV =====")
    print("Required columns: ID, Name, Birthday, Joining_Date")
    print("Optional columns: Color, Snack, Recognition, Department, Designation,")
    print("                  Phone, Email, Status")
    print("Dates: YYYY-MM-DD or DD/MM/YYYY.")
    print("Type 'template' to save an example file, or 'cancel' to go back.")

    today = datetime.date.today()

    try:
        path = ask_text("Path to the CSV file: ").strip('"').strip()

        if path.lower() == "template":
            try:
                with open(TEMPLATE_NAME, "wb") as file:
                    file.write(template_csv_bytes())
                print(f"Saved {TEMPLATE_NAME} in this folder.")
            except OSError as error:
                print(f"Could not save the template: {error}")
            return

        try:
            if os.path.getsize(path) > MAX_FILE_BYTES:
                print("That file is larger than 1 MB. Split it into smaller files.")
                return

            with open(path, "rb") as file:
                raw = file.read()
        except OSError as error:
            print(f"Could not read the file: {error}")
            return

        result = analyse_import(raw, set(employees) | set(preferences), today)

        if result["fatal"]:
            print("Cannot import:", result["fatal"])
            return

        accepted, rejected = result["accepted"], result["rejected"]

        print(f"\nRows in file:   {result['total']}")
        print(f"Ready to import: {len(accepted)}")
        print(f"Will be skipped: {len(rejected)}")

        if result["ignored_columns"]:
            print("Ignored columns:", ", ".join(result["ignored_columns"]))

        if rejected:
            print("\nSkipped rows:")

            for r in rejected[:10]:
                who = r["Name"] or r["ID"] or "(blank)"
                print(f"  line {r['Line']}: {who} - {r['Problems']}")

            if len(rejected) > 10:
                print(f"  ... and {len(rejected) - 10} more")

            if ask_yes_no("Save the full list of skipped rows to a file? (yes/no): ",
                          default=False):
                name = f"import_skipped_{today.isoformat()}.csv"
                headers, rows = rejected_rows(rejected)

                try:
                    with open(name, "wb") as file:
                        file.write(rows_to_csv_bytes(headers, rows))
                    print(f"Saved {name}")
                except OSError as error:
                    print(f"Could not save the file: {error}")

        if not accepted:
            print("\nNo valid rows to import.")
            return

        print("\nFirst rows to import:")

        for e in accepted[:5]:
            print(f"  {e['id']}  {e['name']}")

        if not ask_yes_no(f"\nImport {len(accepted)} employee(s)? (yes/no): ",
                          default=False):
            print("Nothing was imported.")
            return

    except InputCancelled:
        print("Cancelled. Nothing was imported.")
        return

    try:
        database.add_employees(accepted)
    except (ValueError, sqlite3.Error) as error:
        print(f"Import failed, nothing was saved: {error}")
        return

    add_to_memory(accepted, employees, preferences, common)
    print(f"\nImported {len(accepted)} employee(s).")