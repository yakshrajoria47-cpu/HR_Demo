import csv
import datetime
import os
import shutil

import config
from helpers import date_in_year, validate_name
from quality import MAX_EMPLOYEE_AGE, MIN_WORK_AGE

RECOGNITION_CHOICES = ["Public", "Private"]


# ---------- Validation: each returns an error message, or None if fine ----------
def check_id(value, existing_ids):
    if not isinstance(value, int) or not 1 <= value <= 999999:
        return "ID must be a whole number from 1 to 999999."
    if value in existing_ids:
        return "This Employee ID already exists."
    return None


def check_name(text):
    return validate_name((text or "").strip())


def check_preference(text, label):
    text = (text or "").strip()

    if not text:
        return f"{label} cannot be empty."
    if len(text) > 30:
        return f"{label} must be 30 characters or fewer."
    if text[0] in "=+-@":
        return f"{label} must start with a letter or a number."
    return None


def check_recognition(text):
    if text not in RECOGNITION_CHOICES:
        return "Recognition must be Public or Private."
    return None


def birthday_limits(today, joining_date=None):
    earliest = (date_in_year(today, today.year - MAX_EMPLOYEE_AGE - 1)
                + datetime.timedelta(days=1))
    latest = date_in_year(today, today.year - MIN_WORK_AGE)

    if joining_date:
        latest = min(latest, date_in_year(joining_date, joining_date.year - MIN_WORK_AGE))

    return earliest, latest


def joining_limits(today, birthday=None):
    earliest = date_in_year(birthday, birthday.year + MIN_WORK_AGE) if birthday else None
    return earliest, today


def check_date_in_range(value, earliest, latest, label):
    if not isinstance(value, datetime.date):
        return f"{label} is not a valid date."
    if earliest and value < earliest:
        return f"{label} cannot be before {earliest.isoformat()}."
    if latest and value > latest:
        return f"{label} cannot be after {latest.isoformat()}."
    return None


def validate_new_employee(emp, existing_ids, today):
    """Return a list of error messages (empty list means valid)."""
    errors = []

    for problem in (
        check_id(emp["id"], existing_ids),
        check_name(emp["name"]),
        check_preference(emp["color"], "Color"),
        check_preference(emp["snack"], "Snack"),
        check_recognition(emp["recognition"]),
    ):
        if problem:
            errors.append(problem)

    earliest, latest = birthday_limits(today)
    problem = check_date_in_range(emp["birthday"], earliest, latest, "Birthday")

    if problem:
        errors.append(problem)
    else:
        earliest, latest = joining_limits(today, emp["birthday"])
        problem = check_date_in_range(emp["joining_date"], earliest, latest, "Joining date")

        if problem:
            errors.append(problem)

    return errors


# ---------- Saving ----------
def append_employee(emp):
    """Append one employee to both CSV files."""
    with open(config.EMPLOYEE_FILE, "a", newline="", encoding="utf-8") as file:
        csv.writer(file).writerow([
            emp["id"], emp["name"],
            emp["birthday"].isoformat(), emp["joining_date"].isoformat()
        ])

    with open(config.PREFERENCE_FILE, "a", newline="", encoding="utf-8") as file:
        csv.writer(file).writerow([
            emp["id"], emp["color"], emp["snack"], emp["recognition"]
        ])


def rewrite_csv_field(file_path, csv_field, emp_id, new_value):
    """Change one cell in a CSV safely. Raises ValueError with a readable message."""
    with open(file_path, "r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        headers = reader.fieldnames
        rows = list(reader)

    if not headers or csv_field not in headers:
        raise ValueError("Required CSV column not found.")

    for row in rows:
        extra = row.pop(None, [])

        if any(str(value).strip() for value in extra):
            raise ValueError("Unexpected extra data in a CSV row.")

    for row in rows:
        if (row["ID"] or "").strip() == str(emp_id):
            row[csv_field] = new_value
            break
    else:
        raise ValueError("Employee record not found in the CSV file.")

    temp_path = file_path + ".tmp"

    with open(temp_path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)

    os.replace(temp_path, file_path)


def remove_employee_files(emp_id):
    """Remove an employee from both CSVs, keeping .bak backups.
    Raises ValueError or OSError on problems."""
    prepared = []

    for path in (config.EMPLOYEE_FILE, config.PREFERENCE_FILE):
        with open(path, "r", newline="", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)
            headers = reader.fieldnames

            if not headers or "ID" not in headers:
                raise ValueError(f"Invalid CSV headers in {path}")

            rows = []

            for row in reader:
                extra = row.pop(None, [])

                if any(str(v).strip() for v in extra):
                    raise ValueError(f"Unexpected extra data in {path}")

                if (row["ID"] or "").strip() != str(emp_id):
                    rows.append(row)

            prepared.append((path, headers, rows))

    for path, _, _ in prepared:
        shutil.copy2(path, path + ".bak")

    for path, headers, rows in prepared:
        temp_path = path + ".tmp"

        with open(temp_path, "w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)

        os.replace(temp_path, path)

def append_employees(emps):
    """Append many employees to both CSV files in one safe step.
    New files are built first, then swapped in. .bak backups are kept."""
    if not emps:
        return

    targets = [
        (config.EMPLOYEE_FILE,
         [[e["id"], e["name"], e["birthday"].isoformat(), e["joining_date"].isoformat()]
          for e in emps]),
        (config.PREFERENCE_FILE,
         [[e["id"], e["color"], e["snack"], e["recognition"]] for e in emps]),
    ]
    temps = []

    try:
        for path, new_rows in targets:
            with open(path, "r", newline="", encoding="utf-8-sig") as file:
                text = file.read()

            temp_path = path + ".tmp"
            temps.append(temp_path)

            with open(temp_path, "w", newline="", encoding="utf-8") as file:
                file.write(text)

                if text and not text.endswith(("\n", "\r")):
                    file.write("\r\n")

                csv.writer(file).writerows(new_rows)

        for path, _ in targets:
            shutil.copy2(path, path + ".bak")

        for (path, _), temp_path in zip(targets, temps):
            os.replace(temp_path, path)

    finally:
        for temp_path in temps:
            if os.path.exists(temp_path):
                os.remove(temp_path)        