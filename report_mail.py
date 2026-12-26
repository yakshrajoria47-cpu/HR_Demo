import datetime
import os
import smtplib

import digest
from helpers import (InputCancelled, ask_choice, ask_int, ask_text, ask_yes_no,
                     clean_pref, has_employees, parse_id_list, parse_month_list,
                     years_between)
from preferences import missing_preference_rows, preference_summary_rows
from quality import build_quality_report
from reports import (anniversary_report_rows, birthday_report_rows,
                     error_report_rows, period_label, rows_to_csv_bytes,
                     rows_to_xlsx_bytes, upcoming_report_rows)

XLSX_TYPE = "vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# key: (label, extra input needed)
REPORT_KINDS = {
    "employee": ("One employee's details", "employee"),
    "selected": ("Selected employees", "employees"),
    "birthdays": ("Birthdays", "months"),
    "anniversaries": ("Work anniversaries", "months"),
    "upcoming": ("Upcoming events", "days"),
    "all": ("All employees", None),
    "prefs_summary": ("Preference summary", None),
    "missing_prefs": ("Missing preferences", None),
    "quality": ("Data quality issues", None),
    "errors": ("Data errors from loading", None),
}


def _date_text(value):
    return value.isoformat() if value else "Not provided"

EMPLOYEE_HEADERS = ["ID", "Name", "Birthday", "Joining Date",
                    "Years of Service", "Color", "Snack", "Recognition"]


def _employee_table_rows(data, ids, today):
    rows = []

    for emp in ids:
        d = data[emp]
        joined = d["joining_date"]
        years = years_between(joined, today) if joined and joined <= today else ""
        rows.append([emp, d["name"], _date_text(d["birthday"]), _date_text(joined),
                     years, clean_pref(d["color"]), clean_pref(d["snack"]),
                     clean_pref(d["recognition"])])

    return rows

def build_report(kind, data, errors, today, months=None, days=30, emp_id=None,
                 emp_ids=None):
    """Return {"title", "filename", "headers", "rows", "color", "empty"}.
    Raises ValueError for an unknown employee or missing months."""
    stamp = today.isoformat()

    if kind == "employee":
        if emp_id not in data:
            raise ValueError("Employee not found.")

        d = data[emp_id]
        joined = d["joining_date"]
        years = years_between(joined, today) if joined and joined <= today else ""

        return {
            "title": f"Employee details (ID {emp_id})",
            "filename": f"employee_{emp_id}_{stamp}",
            "headers": ["Field", "Value"],
            "rows": [
                ["ID", str(emp_id)], ["Name", d["name"]],
                ["Birthday", _date_text(d["birthday"])],
                ["Joining date", _date_text(joined)],
                ["Years of service", str(years)],
                ["Color", clean_pref(d["color"])],
                ["Snack", clean_pref(d["snack"])],
                ["Recognition", clean_pref(d["recognition"])],
            ],
            "color": "1F4E78", "empty": "",
        }

    if kind in ("birthdays", "anniversaries"):
        if not months:
            raise ValueError("Choose at least one month.")

        label = period_label(months)

        if kind == "birthdays":
            headers, rows = birthday_report_rows(data, months, today.year)
            return {"title": f"Birthdays ({label.replace('_', ' ')})",
                    "filename": f"birthdays_{label}_{today.year}",
                    "headers": headers, "rows": rows, "color": "1F4E78",
                    "empty": "No birthdays in the chosen period."}

        headers, rows = anniversary_report_rows(data, months, today.year)
        return {"title": f"Work anniversaries ({label.replace('_', ' ')})",
                "filename": f"anniversaries_{label}_{today.year}",
                "headers": headers, "rows": rows, "color": "2E7D32",
                "empty": "No work anniversaries in the chosen period."}

    if kind == "upcoming":
        headers, rows = upcoming_report_rows(data, today, days)
        return {"title": f"Upcoming events (next {days} days)",
                "filename": f"upcoming_{days}_days_{stamp}",
                "headers": headers, "rows": rows, "color": "C55A11",
                "empty": f"No events in the next {days} days."}

    if kind == "selected":
        if not emp_ids:
            raise ValueError("Choose at least one employee.")

        missing = [i for i in emp_ids if i not in data]

        if missing:
            raise ValueError("Employee ID(s) not found: "
                             + ", ".join(str(i) for i in missing))

        return {"title": f"Selected employees ({len(emp_ids)})",
                "filename": f"selected_employees_{stamp}",
                "headers": EMPLOYEE_HEADERS,
                "rows": _employee_table_rows(data, sorted(emp_ids), today),
                "color": "1F4E78", "empty": ""}

    if kind == "all":
        return {"title": "All employees", "filename": f"all_employees_{stamp}",
                "headers": EMPLOYEE_HEADERS,
                "rows": _employee_table_rows(data, sorted(data), today),
                "color": "2E7D32", "empty": "No employees."}

    if kind == "prefs_summary":
        headers, rows = preference_summary_rows(data)
        return {"title": "Preference summary", "filename": f"preference_summary_{stamp}",
                "headers": headers, "rows": rows, "color": "7030A0",
                "empty": "No preference data."}

    if kind == "missing_prefs":
        headers, rows = missing_preference_rows(data)
        return {"title": "Missing preferences", "filename": f"missing_preferences_{stamp}",
                "headers": headers, "rows": rows, "color": "C00000",
                "empty": "Everyone has all three preferences filled in."}

    if kind == "quality":
        issues = build_quality_report(data, errors, today)["issues"]
        rows = [[emp, data[emp]["name"], category, message]
                for emp in sorted(issues) for category, message in issues[emp]]
        return {"title": "Data quality issues", "filename": f"data_quality_{stamp}",
                "headers": ["ID", "Name", "Category", "Issue"], "rows": rows,
                "color": "C00000", "empty": "No data quality issues found."}

    if kind == "errors":
        headers, rows = error_report_rows(errors)
        return {"title": "Data errors from loading", "filename": f"data_errors_{stamp}",
                "headers": headers, "rows": rows, "color": "C00000",
                "empty": "No problems were logged when the files were loaded."}

    raise ValueError(f"Unknown report: {kind}")


def format_text_table(headers, rows, max_rows=40, max_width=28):
    """Plain-text table for an email body. Long cells are shortened."""
    def cell(value):
        text = "" if value is None else str(value)
        return text if len(text) <= max_width else text[:max_width - 3] + "..."

    shown = rows[:max_rows]
    widths = [max([len(h)] + [len(cell(r[i])) for r in shown])
              for i, h in enumerate(headers)]

    def line(values):
        return "  ".join(v.ljust(w) for v, w in zip(values, widths)).rstrip()

    out = [line(headers), line(["-" * w for w in widths])]
    out += [line([cell(v) for v in row]) for row in shown]

    if len(rows) > max_rows:
        out.append(f"... and {len(rows) - max_rows} more row(s)")

    return "\n".join(out)


def build_report_email(report, formats, today):
    """formats: any of 'csv', 'xlsx'. Returns {"subject", "body", "attachments"}."""
    attachments = []

    if "csv" in formats:
        attachments.append((report["filename"] + ".csv",
                            rows_to_csv_bytes(report["headers"], report["rows"]),
                            "text", "csv"))

    if "xlsx" in formats:
        attachments.append((report["filename"] + ".xlsx",
                            rows_to_xlsx_bytes(report["headers"], report["rows"],
                                               report["color"]),
                            "application", XLSX_TYPE))

    count = len(report["rows"])
    lines = [report["title"], f"Generated {today:%d %b %Y}", "",
             f"{count} row(s)", "",
             format_text_table(report["headers"], report["rows"]), ""]

    if attachments:
        lines.append("The full data is attached.")

    lines.append("This email contains personal data. Please do not forward it.")

    return {"subject": f"HR report: {report['title']}",
            "body": "\n".join(lines) + "\n",
            "attachments": attachments}


# ---------- Menu ----------
FORMAT_CHOICES = {"none": [], "csv": ["csv"], "excel": ["xlsx"], "both": ["csv", "xlsx"]}


def report_mail_menu(common, errors):
    print("\n===== EMAIL A REPORT =====")

    if not has_employees(common):
        return

    print("(Type 'cancel' at any prompt to go back.)")
    today = datetime.date.today()
    kinds = list(REPORT_KINDS)

    for number, key in enumerate(kinds, start=1):
        print(f"{number}. {REPORT_KINDS[key][0]}")

    try:
        kind = kinds[ask_int("Choose a report: ", minimum=1, maximum=len(kinds)) - 1]
        need = REPORT_KINDS[kind][1]
        months, days, emp_id, emp_ids = None, 30, None, None

        if need == "months":
            while True:
                months, invalid = parse_month_list(
                    ask_text("Months (e.g. 3, jan-mar, 1,6,12, all): "))

                if invalid or not months:
                    print("Could not understand:", ", ".join(invalid) or "nothing entered")
                    continue
                break

        elif need == "days":
            days = ask_int("Days ahead (1-365): ", minimum=1, maximum=365)

        elif need == "employee":
            emp_id = ask_int("Employee ID: ", minimum=1)

        elif need == "employees":
            while True:
                emp_ids, invalid = parse_id_list(
                    ask_text("Employee IDs (e.g. 101, 105, 110-115): "))

                if invalid or not emp_ids:
                    print("Could not understand:", ", ".join(invalid) or "nothing entered")
                    continue
                break    

        try:
            report = build_report(kind, common, errors, today, months, days,emp_id, emp_ids)                        
        except ValueError as error:
            print(error)
            return

        if not report["rows"]:
            print(report["empty"])
            return

        print(f"\n{report['title']} - {len(report['rows'])} row(s)\n")
        print(format_text_table(report["headers"], report["rows"], max_rows=15))

        formats = FORMAT_CHOICES[ask_choice(
            "\nAttach the full data? (none/csv/excel/both): ", list(FORMAT_CHOICES))]

        settings = digest.load_smtp_settings(os.environ)

        if settings is None:
            print("Email is not set up. Set SMTP_USER and SMTP_PASSWORD first.")
            return

        recipients, invalid = digest.parse_recipients(
            ask_text("Send to (comma-separated emails): "))

        if invalid or not recipients:
            print("Not sent. Check these addresses:", ", ".join(invalid) or "none given")
            return

        print("Will send to:", ", ".join(recipients))

        if not ask_yes_no("Send now? (yes/no): "):
            print("Not sent.")
            return

    except InputCancelled:
        print("Cancelled. Nothing was sent.")
        return

    email = build_report_email(report, formats, today)

    try:
        digest.send_email(email["subject"], email["body"], recipients, settings,
                          attachments=email["attachments"])
    except (smtplib.SMTPException, OSError) as error:
        print(f"Could not send the email: {error}")
    else:
        print("Email sent.")