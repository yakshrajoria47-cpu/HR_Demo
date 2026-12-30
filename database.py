import contextlib
import datetime
import sqlite3
import os


from data_loader import load_employees, load_preferences
from error_log import data_errors

DB_FILE = os.environ.get("HR_DB_FILE") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "hr.db")
DEFAULT_COMPANY = 1
DEFAULT_COMPANY_NAME = "My Company"
NOT_PROVIDED = "Not provided"

# Only these fields can be changed through update_field (keeps SQL safe)
FIELD_COLUMNS = {
    "name": "name", "birthday": "birthday", "joining_date": "joining_date",
    "color": "color", "snack": "snack", "recognition": "recognition",
    "department": "department", "designation": "designation",
    "phone": "phone", "email": "email", "status": "status",
}

# Profile details kept for every employee (all optional except status)
PROFILE_FIELDS = ("department", "designation", "phone", "email", "status")
STATUSES = ("Active", "On leave", "Resigned", "Terminated")
DEFAULT_STATUS = "Active"
PROFILE_COLUMNS = {
    "department":  "TEXT NOT NULL DEFAULT ''",
    "designation": "TEXT NOT NULL DEFAULT ''",
    "phone":       "TEXT NOT NULL DEFAULT ''",
    "email":       "TEXT NOT NULL DEFAULT ''",
    "status":      "TEXT NOT NULL DEFAULT 'Active'",
}
MAX_TEXT_LENGTH = 60
PHONE_CHARACTERS = set("0123456789+-() ")

SCHEMA = """

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id    INTEGER NOT NULL REFERENCES companies(id),
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS change_requests (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id       INTEGER NOT NULL REFERENCES companies(id),
    user_id          INTEGER NOT NULL REFERENCES users(id),
    subject          TEXT NOT NULL,
    details          TEXT NOT NULL,
    size             TEXT NOT NULL,
    billing          TEXT NOT NULL,
    discount_percent INTEGER NOT NULL DEFAULT 0,
    priority         INTEGER NOT NULL DEFAULT 0,
    status           TEXT NOT NULL DEFAULT 'open',
    created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS companies (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS employees (
    company_id   INTEGER NOT NULL REFERENCES companies(id),
    id           INTEGER NOT NULL,
    name         TEXT NOT NULL,
    birthday     TEXT,
    joining_date TEXT,
    color        TEXT NOT NULL DEFAULT '',
    snack        TEXT NOT NULL DEFAULT '',
    recognition  TEXT NOT NULL DEFAULT '',
    department   TEXT NOT NULL DEFAULT '',
    designation  TEXT NOT NULL DEFAULT '',
    phone        TEXT NOT NULL DEFAULT '',
    email        TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'Active',
    PRIMARY KEY (company_id, id)
);

CREATE TABLE IF NOT EXISTS login_failures (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    email        TEXT NOT NULL,
    attempted_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id  INTEGER NOT NULL,
    employee_id INTEGER NOT NULL,
    doc_type    TEXT NOT NULL,
    expiry_date TEXT NOT NULL,
    note        TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (company_id, employee_id)
        REFERENCES employees (company_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS digest_settings (
    company_id        INTEGER PRIMARY KEY REFERENCES companies(id),
    recipients        TEXT NOT NULL,
    days_ahead        INTEGER NOT NULL DEFAULT 7,
    include_greetings INTEGER NOT NULL DEFAULT 1,
    tone              TEXT NOT NULL DEFAULT 'warm',
    sign_off          TEXT NOT NULL DEFAULT '',
    send_when_empty   INTEGER NOT NULL DEFAULT 0,
    document_days     INTEGER NOT NULL DEFAULT 30,
    enabled           INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS attendance (
    company_id   INTEGER NOT NULL,
    employee_id  INTEGER NOT NULL,
    day          TEXT NOT NULL,
    status       TEXT NOT NULL,
    late_minutes INTEGER NOT NULL DEFAULT 0,
    note         TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (company_id, employee_id, day),
    FOREIGN KEY (company_id, employee_id)
        REFERENCES employees (company_id, id) ON DELETE CASCADE
);

"""

INSERT_SQL = ("INSERT INTO employees (company_id, id, name, birthday, joining_date, "
              "color, snack, recognition, department, designation, phone, email, status) "
              "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")


@contextlib.contextmanager
def connect(path=None):
    """Open the database. Commits on success, rolls back on any error."""
    conn = sqlite3.connect(path or DB_FILE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db(path=None):
    """Create the tables if they don't exist. Safe to call every time."""
    with connect(path) as conn:
        conn.executescript(SCHEMA)

        columns = [r["name"] for r in conn.execute("PRAGMA table_info(companies)")]

        if "plan" not in columns:
            conn.execute("ALTER TABLE companies ADD COLUMN plan TEXT NOT NULL DEFAULT 'basic'")

        # Older databases get the profile columns added, existing rows are kept
        employee_columns = [r["name"] for r in conn.execute("PRAGMA table_info(employees)")]

        for column, definition in PROFILE_COLUMNS.items():
            if column not in employee_columns:
                conn.execute(f"ALTER TABLE employees ADD COLUMN {column} {definition}")

        conn.execute("INSERT OR IGNORE INTO companies (id, name) VALUES (?, ?)",
                     (DEFAULT_COMPANY, DEFAULT_COMPANY_NAME))


def create_company(name, path=None):
    name = (name or "").strip()

    if not name:
        raise ValueError("Company name cannot be empty.")

    with connect(path) as conn:
        return conn.execute("INSERT INTO companies (name) VALUES (?)", (name,)).lastrowid


def _to_text(value):
    return value.isoformat() if isinstance(value, datetime.date) else None


def _to_date(text):
    try:
        return datetime.date.fromisoformat(text) if text else None
    except ValueError:
        return None


# ---------- Profile checks ----------
def clean_profile_value(field, value):
    """Return the cleaned value for a profile field, or raise ValueError."""
    text = "" if value is None else str(value).strip()

    if field == "status":
        if not text:
            return DEFAULT_STATUS

        for status in STATUSES:
            if text.lower() == status.lower():
                return status

        raise ValueError(f"Status must be one of: {', '.join(STATUSES)}.")

    if len(text) > MAX_TEXT_LENGTH:
        raise ValueError(f"{field.capitalize()} is too long (maximum {MAX_TEXT_LENGTH}).")

    if field == "email" and text:
        name, _, domain = text.partition("@")

        if not name or "." not in domain or " " in text or domain.startswith(".") \
                or domain.endswith("."):
            raise ValueError("Email address is not valid.")

    if field == "phone" and text:
        digits = [c for c in text if c.isdigit()]

        if not set(text) <= PHONE_CHARACTERS or not 7 <= len(digits) <= 15:
            raise ValueError("Phone number must have 7 to 15 digits "
                             "(only digits, spaces, + - and brackets are allowed).")

    return text


def clean_profile(values):
    """Clean a dict of profile fields. Missing fields get their defaults."""
    values = values or {}
    unknown = set(values) - set(PROFILE_FIELDS)

    if unknown:
        raise ValueError(f"Unknown profile field: {sorted(unknown)[0]}")

    return {field: clean_profile_value(field, values.get(field)) for field in PROFILE_FIELDS}


# ---------- Reading ----------
def load_all(company_id=DEFAULT_COMPANY, path=None):
    """Returns (employees, preferences, common), the same shapes the CSV loader gives."""
    employees, preferences, common = {}, {}, {}

    with connect(path) as conn:
        rows = conn.execute("SELECT * FROM employees WHERE company_id = ? ORDER BY id",
                            (company_id,)).fetchall()

    for row in rows:
        employees[row["id"]] = {
            "name": row["name"],
            "birthday": _to_date(row["birthday"]),
            "joining_date": _to_date(row["joining_date"]),
        }
        preferences[row["id"]] = {
            "color": row["color"] or NOT_PROVIDED,
            "snack": row["snack"] or NOT_PROVIDED,
            "recognition": row["recognition"] or NOT_PROVIDED,
        }
        common[row["id"]] = {**employees[row["id"]], **preferences[row["id"]]}

    return employees, preferences, common


def load_profiles(company_id=DEFAULT_COMPANY, path=None):
    """Returns {employee id: {department, designation, phone, email, status}}."""
    with connect(path) as conn:
        rows = conn.execute("SELECT * FROM employees WHERE company_id = ? ORDER BY id",
                            (company_id,)).fetchall()

    return {row["id"]: {field: row[field] for field in PROFILE_FIELDS} for row in rows}


# ---------- Writing ----------
def add_employees(emps, company_id=DEFAULT_COMPANY, path=None):
    """Add many employees in one step: either all are saved, or none."""
    rows = []

    for e in emps:
        profile = clean_profile({f: e.get(f) for f in PROFILE_FIELDS if f in e})
        rows.append((company_id, e["id"], e["name"], _to_text(e["birthday"]),
                     _to_text(e["joining_date"]), e["color"], e["snack"], e["recognition"],
                     *(profile[f] for f in PROFILE_FIELDS)))

    try:
        with connect(path) as conn:
            conn.executemany(INSERT_SQL, rows)
    except sqlite3.IntegrityError as error:
        raise ValueError("An employee ID already exists, or the company does not "
                         "exist. Nothing was saved.") from error


def add_employee(emp, company_id=DEFAULT_COMPANY, path=None):
    add_employees([emp], company_id, path)


def update_field(emp_id, field, value, company_id=DEFAULT_COMPANY, path=None):
    column = FIELD_COLUMNS.get(field)

    if column is None:
        raise ValueError(f"Unknown field: {field}")

    if isinstance(value, datetime.date):
        value = value.isoformat()

    if field in PROFILE_FIELDS:
        value = clean_profile_value(field, value)

    with connect(path) as conn:
        cursor = conn.execute(
            f"UPDATE employees SET {column} = ? WHERE company_id = ? AND id = ?",
            (value, company_id, emp_id))

        if cursor.rowcount == 0:
            raise ValueError("Employee not found.")


def set_profile(emp_id, values, company_id=DEFAULT_COMPANY, path=None):
    """Change several profile fields at once. Only the fields given are changed.
    If any value is invalid, nothing is changed."""
    cleaned = {field: clean_profile_value(field, value) for field, value in values.items()
               if field in PROFILE_FIELDS}
    unknown = set(values) - set(PROFILE_FIELDS)

    if unknown:
        raise ValueError(f"Unknown profile field: {sorted(unknown)[0]}")

    if not cleaned:
        return

    assignments = ", ".join(f"{field} = ?" for field in cleaned)

    with connect(path) as conn:
        cursor = conn.execute(
            f"UPDATE employees SET {assignments} WHERE company_id = ? AND id = ?",
            (*cleaned.values(), company_id, emp_id))

        if cursor.rowcount == 0:
            raise ValueError("Employee not found.")


def update_employees(changes, company_id=DEFAULT_COMPANY, path=None):
    """Change several fields of several existing employees at once.
    changes: [{'id': 1, 'values': {'color': 'Blue', 'department': 'Sales'}}].
    Either every change is saved or none is. Returns how many employees changed."""
    prepared = []

    for change in changes:
        values = change["values"]

        if not values:
            continue

        assignments, params = [], []

        for field, value in values.items():
            column = FIELD_COLUMNS.get(field)

            if column is None:
                raise ValueError(f"Unknown field: {field}")

            if isinstance(value, datetime.date):
                value = value.isoformat()

            if field in PROFILE_FIELDS:
                value = clean_profile_value(field, value)

            assignments.append(f"{column} = ?")
            params.append(value)

        prepared.append((f"UPDATE employees SET {', '.join(assignments)} "
                         "WHERE company_id = ? AND id = ?",
                         (*params, company_id, change["id"])))

    with connect(path) as conn:
        for sql, params in prepared:
            if conn.execute(sql, params).rowcount == 0:
                raise ValueError(f"Employee {params[-1]} was not found. "
                                 "Nothing was changed.")

    return len(prepared)


def delete_employee(emp_id, company_id=DEFAULT_COMPANY, path=None):
    with connect(path) as conn:
        cursor = conn.execute("DELETE FROM employees WHERE company_id = ? AND id = ?",
                              (company_id, emp_id))

        if cursor.rowcount == 0:
            raise ValueError("Employee not found.")


def backup_database(path=None):
    """Copy the database to <name>.bak (replacing the previous backup)."""
    path = path or DB_FILE
    target = path + ".bak"
    source, destination = sqlite3.connect(path), sqlite3.connect(target)

    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()

    return target


# ---------- One-time copy from the CSV files ----------
def migrate_from_csv(company_id=DEFAULT_COMPANY, path=None):
    """Copy employee.csv and preference.csv into the database. The CSV files are
    only read. Refuses to run if the company already has employees."""
    init_db(path)

    with connect(path) as conn:
        existing = conn.execute("SELECT COUNT(*) FROM employees WHERE company_id = ?",
                                (company_id,)).fetchone()[0]

    if existing:
        raise ValueError(f"The database already holds {existing} employee(s). "
                         "Nothing was copied.")

    errors_before = len(data_errors)
    employees = load_employees()          # exits with a message if a file is missing
    preferences = load_preferences()
    load_problems = len(data_errors) - errors_before

    rows = []

    for emp_id, e in employees.items():
        p = preferences.get(emp_id, {})
        rows.append({"id": emp_id, "name": e["name"], "birthday": e["birthday"],
                     "joining_date": e["joining_date"], "color": p.get("color", ""),
                     "snack": p.get("snack", ""), "recognition": p.get("recognition", "")})

    add_employees(rows, company_id, path)

    return {
        "employees": len(employees),
        "without_preferences": sum(1 for i in employees if i not in preferences),
        "ignored_preferences": sum(1 for i in preferences if i not in employees),
        "invalid_dates": sum(1 for e in employees.values()
                             if e["birthday"] is None or e["joining_date"] is None),
        "load_problems": load_problems,
    }