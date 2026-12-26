import csv
import sys


def load_csv(path, required_columns):
    """Read a CSV and return a list of (line_number, row).
    Exits with a clear message if the file is missing, empty,
    or lacks any required column."""
    try:
        with open(path, "r", newline="", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)

            if reader.fieldnames is None:
                sys.exit(f"ERROR: '{path}' is empty.")

            # Tolerate stray spaces around header names
            reader.fieldnames = [name.strip() for name in reader.fieldnames]

            missing = [c for c in required_columns if c not in reader.fieldnames]
            if missing:
                sys.exit(
                    f"ERROR: '{path}' is missing required column(s): {', '.join(missing)}.\n"
                    f"       Found columns: {', '.join(reader.fieldnames)}"
                )

            return [(reader.line_num, row) for row in reader]

    except FileNotFoundError:
        sys.exit(f"ERROR: File '{path}' not found. Check the name and location.")
    except PermissionError:
        sys.exit(f"ERROR: No permission to read '{path}'.")

        
from config import (EMPLOYEE_COLUMNS, EMPLOYEE_FILE,
                    PREFERENCE_COLUMNS, PREFERENCE_FILE)
from error_log import log_error
from helpers import get, parse_date, parse_id


# >>> paste your existing load_csv(path, required_columns) here, unchanged <<<


def load_employees():
    employees = {}

    for line, row in load_csv(EMPLOYEE_FILE, EMPLOYEE_COLUMNS):
        raw_id = get(row, "ID")
        name = get(row, "Name")
        emp_id = parse_id(raw_id)

        if emp_id is None:
            log_error(EMPLOYEE_FILE, line, None, name, "ID", raw_id,
                      "Missing or non-numeric ID. Row skipped.")
            continue

        if emp_id in employees:
            log_error(EMPLOYEE_FILE, line, emp_id, name, "ID", raw_id,
                      f"Duplicate ID (already used by {employees[emp_id]['name']}). "
                      "Row skipped, first record kept.")
            continue

        employees[emp_id] = {
            "name": name,
            "birthday": parse_date(get(row, "Birthday"), EMPLOYEE_FILE, line, emp_id, name, "Birthday"),
            "joining_date": parse_date(get(row, "Joining_Date"), EMPLOYEE_FILE, line, emp_id, name, "Joining_Date")
        }

    return employees


def load_preferences():
    preferences = {}

    for line, row in load_csv(PREFERENCE_FILE, PREFERENCE_COLUMNS):
        raw_id = get(row, "ID")
        emp_id = parse_id(raw_id)

        if emp_id is None:
            log_error(PREFERENCE_FILE, line, None, None, "ID", raw_id,
                      "Missing or non-numeric ID. Row skipped.")
            continue

        if emp_id in preferences:
            log_error(PREFERENCE_FILE, line, emp_id, None, "ID", raw_id,
                      "Duplicate ID. Row skipped, first record kept.")
            continue

        preferences[emp_id] = {
            "color": get(row, "Color"),
            "snack": get(row, "Snack"),
            "recognition": get(row, "Recognition")
        }

    return preferences


def merge_data(employees, preferences):
    common = {}

    for emp_id in employees:
        if emp_id in preferences:
            common[emp_id] = {**employees[emp_id], **preferences[emp_id]}
        else:
            common[emp_id] = {
                **employees[emp_id],
                "color": "Not provided",
                "snack": "Not provided",
                "recognition": "Not provided"
            }
            log_error(EMPLOYEE_FILE, "-", emp_id, employees[emp_id]["name"], "ID", emp_id,
                      f"No matching record in {PREFERENCE_FILE}. "
                      "Employee included without preferences.")

    for emp_id in preferences:
        if emp_id not in employees:
            log_error(PREFERENCE_FILE, "-", emp_id, None, "ID", emp_id,
                      f"No matching record in {EMPLOYEE_FILE}. Preference ignored.")

    return common