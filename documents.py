import datetime
import sqlite3

from database import DEFAULT_COMPANY, connect
from helpers import date_in_year

DOC_TYPES = ["Contract", "ID proof", "Licence", "Certificate",
             "Visa/Permit", "Medical", "Other"]
EARLIEST = datetime.date(2000, 1, 1)
MAX_YEARS_AHEAD = 20


def check_expiry(expiry, today):
    if not isinstance(expiry, datetime.date):
        return "The expiry date is not valid."
    if expiry < EARLIEST:
        return f"The expiry date cannot be before {EARLIEST.isoformat()}."
    if expiry > date_in_year(today, today.year + MAX_YEARS_AHEAD):
        return f"The expiry date cannot be more than {MAX_YEARS_AHEAD} years away."
    return None


def check_document(doc_type, expiry, note, today):
    """Error message, or None when fine."""
    if doc_type not in DOC_TYPES:
        return "Choose a document type from the list."

    problem = check_expiry(expiry, today)

    if problem:
        return problem

    note = (note or "").strip()

    if len(note) > 100:
        return "The note must be 100 characters or fewer."
    if note and note[0] in "=+-@":
        return "The note must start with a letter or a number."
    return None


def add_document(company_id, employee_id, doc_type, expiry, note, today, path=None):
    problem = check_document(doc_type, expiry, note, today)

    if problem:
        raise ValueError(problem)

    try:
        with connect(path) as conn:
            return conn.execute(
                "INSERT INTO documents (company_id, employee_id, doc_type, expiry_date, note) "
                "VALUES (?, ?, ?, ?, ?)",
                (company_id, employee_id, doc_type, expiry.isoformat(),
                 (note or "").strip())).lastrowid
    except sqlite3.IntegrityError as error:
        raise ValueError("That employee was not found in this company.") from error


def list_documents(company_id=DEFAULT_COMPANY, path=None):
    with connect(path) as conn:
        rows = conn.execute(
            "SELECT d.id, d.employee_id, e.name, d.doc_type, d.expiry_date, d.note "
            "FROM documents d JOIN employees e "
            "ON e.company_id = d.company_id AND e.id = d.employee_id "
            "WHERE d.company_id = ? ORDER BY d.expiry_date, e.name",
            (company_id,)).fetchall()

    return [{"id": r["id"], "employee_id": r["employee_id"], "name": r["name"],
             "doc_type": r["doc_type"], "note": r["note"],
             "expiry": datetime.date.fromisoformat(r["expiry_date"])} for r in rows]


def renew_document(company_id, doc_id, new_expiry, today, path=None):
    problem = check_expiry(new_expiry, today)

    if problem:
        raise ValueError(problem)

    with connect(path) as conn:
        cursor = conn.execute(
            "UPDATE documents SET expiry_date = ? WHERE company_id = ? AND id = ?",
            (new_expiry.isoformat(), company_id, doc_id))

        if cursor.rowcount == 0:
            raise ValueError("Document not found.")


def delete_document(company_id, doc_id, path=None):
    with connect(path) as conn:
        cursor = conn.execute("DELETE FROM documents WHERE company_id = ? AND id = ?",
                              (company_id, doc_id))

        if cursor.rowcount == 0:
            raise ValueError("Document not found.")


def due_documents(docs, today, days):
    """Documents already expired, or expiring within `days`. Soonest first.
    Expired ones stay listed until renewed or removed."""
    due = []

    for d in docs:
        left = (d["expiry"] - today).days

        if left <= days:
            status = "Expired" if left < 0 else "Expires today" if left == 0 else "Expiring soon"
            due.append({**d, "days_left": left, "status": status})

    due.sort(key=lambda d: (d["expiry"], d["name"].lower()))
    return due


def _when(d):
    left = d["days_left"]

    if left < 0:
        return f"expired {-left} day(s) ago ({d['expiry']:%d %b %Y})"
    if left == 0:
        return "expires today"
    return f"expires in {left} day(s) ({d['expiry']:%d %b %Y})"


def format_due(due):
    """Plain-text section for the digest email."""
    lines = ["DOCUMENTS NEEDING ATTENTION", "---------------------------", ""]

    for d in due:
        line = f"- {d['name']}: {d['doc_type']} {_when(d)}"
        lines.append(line + (f" [{d['note']}]" if d["note"] else ""))

    return "\n".join(lines) + "\n"