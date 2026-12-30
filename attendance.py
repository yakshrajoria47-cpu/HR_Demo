"""Daily attendance: one record per employee per day.

HR marks a whole day at once. Days nobody marked count as 'Not recorded' in the
monthly summary (weekly-off days are never counted as working days).
"""
import calendar
import datetime
import sqlite3

import database

STATUSES = ("Present", "Absent", "Late", "Half day", "On leave")
ROSTER_STATUSES = ("Active", "On leave")      # who appears on the daily sheet
WEEKLY_OFF = (6,)                             # Monday is 0, so 6 is Sunday
MAX_DAYS_BACK = 400
MAX_LATE_MINUTES = 720
MAX_NOTE = 100


def _check_day(day, today):
    if not isinstance(day, datetime.date) or isinstance(day, datetime.datetime):
        raise ValueError("The date is not valid.")

    if day > today:
        raise ValueError("Attendance cannot be marked for a future date.")

    if day < today - datetime.timedelta(days=MAX_DAYS_BACK):
        raise ValueError(f"Attendance older than {MAX_DAYS_BACK} days cannot be changed.")


def _clean_entry(entry):
    status = entry.get("status")

    if status not in STATUSES:
        raise ValueError(f"Status must be one of: {', '.join(STATUSES)}.")

    late = entry.get("late_minutes", 0) or 0

    if isinstance(late, bool) or not isinstance(late, int) or not 0 <= late <= MAX_LATE_MINUTES:
        raise ValueError(f"Late minutes must be a whole number from 0 to {MAX_LATE_MINUTES}.")

    note = (entry.get("note") or "").strip()

    if len(note) > MAX_NOTE:
        raise ValueError(f"A note can be at most {MAX_NOTE} characters.")

    return status, late if status == "Late" else 0, note


def working_days(first, last, weekly_off=WEEKLY_OFF):
    """Number of days from first to last (both included) that are not weekly off."""
    if last < first:
        return 0

    return sum(1 for n in range((last - first).days + 1)
               if (first + datetime.timedelta(days=n)).weekday() not in weekly_off)


def roster(company_id, path=None):
    """[(employee id, name)] of people who should appear on the daily sheet."""
    marks = ",".join("?" * len(ROSTER_STATUSES))

    with database.connect(path) as conn:
        rows = conn.execute(
            f"SELECT id, name FROM employees WHERE company_id = ? AND status IN ({marks}) "
            "ORDER BY id", (company_id, *ROSTER_STATUSES)).fetchall()

    return [(r["id"], r["name"]) for r in rows]


def load_day(company_id, day, path=None):
    """{employee id: {'status', 'late_minutes', 'note'}} for one day."""
    with database.connect(path) as conn:
        rows = conn.execute(
            "SELECT employee_id, status, late_minutes, note FROM attendance "
            "WHERE company_id = ? AND day = ?", (company_id, day.isoformat())).fetchall()

    return {r["employee_id"]: {"status": r["status"], "late_minutes": r["late_minutes"],
                               "note": r["note"]} for r in rows}


def save_day(company_id, day, entries, today=None, path=None):
    """Save (or overwrite) one day. entries: [{'employee_id', 'status',
    'late_minutes', 'note'}]. Either everything is saved or nothing is."""
    today = today or datetime.date.today()
    _check_day(day, today)

    if not entries:
        raise ValueError("Nothing to save.")

    ids = [e.get("employee_id") for e in entries]

    if len(set(ids)) != len(ids):
        raise ValueError("An employee appears twice in the list.")

    rows = []

    for entry in entries:
        status, late, note = _clean_entry(entry)
        rows.append((company_id, entry["employee_id"], day.isoformat(), status, late, note))

    try:
        with database.connect(path) as conn:
            conn.executemany(
                "INSERT INTO attendance (company_id, employee_id, day, status, "
                "late_minutes, note) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (company_id, employee_id, day) DO UPDATE SET "
                "status = excluded.status, late_minutes = excluded.late_minutes, "
                "note = excluded.note", rows)
    except sqlite3.IntegrityError as error:
        raise ValueError("One of the employees does not exist. Nothing was saved.") from error


def month_summary(company_id, year, month, today=None, weekly_off=WEEKLY_OFF, path=None):
    """One row per employee: counts of each status, working days so far, and the
    working days nobody marked ('not_recorded')."""
    today = today or datetime.date.today()

    if not 1 <= month <= 12 or not 1900 <= year <= 3000:
        raise ValueError("That month is not valid.")

    first = datetime.date(year, month, 1)
    last = datetime.date(year, month, calendar.monthrange(year, month)[1])
    up_to = min(last, today)

    with database.connect(path) as conn:
        people = conn.execute(
            "SELECT id, name, joining_date, status FROM employees WHERE company_id = ? "
            "ORDER BY id", (company_id,)).fetchall()
        records = conn.execute(
            "SELECT employee_id, day, status FROM attendance WHERE company_id = ? "
            "AND day >= ? AND day <= ?",
            (company_id, first.isoformat(), last.isoformat())).fetchall()

    by_employee = {}

    for r in records:
        by_employee.setdefault(r["employee_id"], []).append(
            (datetime.date.fromisoformat(r["day"]), r["status"]))

    rows = []

    for person in people:
        marked = by_employee.get(person["id"], [])

        if person["status"] not in ROSTER_STATUSES and not marked:
            continue            # people who left and have nothing this month

        start = first
        joined = database._to_date(person["joining_date"])

        if joined and joined > first:
            start = joined

        possible = working_days(start, up_to, weekly_off)
        counted = sum(1 for day, _ in marked
                      if start <= day <= up_to and day.weekday() not in weekly_off)
        statuses = [status for _, status in marked]

        rows.append({
            "id": person["id"], "name": person["name"], "working_days": possible,
            "present": statuses.count("Present"), "late": statuses.count("Late"),
            "half_day": statuses.count("Half day"), "absent": statuses.count("Absent"),
            "on_leave": statuses.count("On leave"),
            "not_recorded": max(possible - counted, 0),
        })

    return rows