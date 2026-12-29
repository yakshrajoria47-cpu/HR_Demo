"""Rows for the 'All Employees' Excel sheet. Pure function, easy to test."""
import database
from helpers import clean_pref, years_between

OLD_HEADERS = ["ID", "Name", "Birthday", "Joining Date", "Years of Service",
               "Color", "Snack", "Recognition"]
HEADERS = ["ID", "Name", "Department", "Designation", "Status", "Birthday",
           "Joining Date", "Years of Service", "Phone", "Email",
           "Color", "Snack", "Recognition"]


def sheet_rows(data, profiles, today):
    """Returns (headers, rows, date_columns). With profiles=None the original
    8-column layout is kept; with profiles the profile columns are added."""
    rows = []

    for emp_id, d in sorted(data.items()):
        joined = d["joining_date"]
        years = years_between(joined, today) if joined and joined <= today else ""
        color, snack = clean_pref(d["color"]), clean_pref(d["snack"])
        recognition = clean_pref(d["recognition"])

        if profiles is None:
            rows.append([emp_id, d["name"], d["birthday"], joined, years,
                         color, snack, recognition])
            continue

        p = profiles.get(emp_id, {})
        rows.append([emp_id, d["name"], p.get("department", ""), p.get("designation", ""),
                     p.get("status") or database.DEFAULT_STATUS, d["birthday"], joined,
                     years, p.get("phone", ""), p.get("email", ""),
                     color, snack, recognition])

    if profiles is None:
        return OLD_HEADERS, rows, (3, 4)

    return HEADERS, rows, (6, 7)