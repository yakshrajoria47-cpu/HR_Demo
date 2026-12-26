import calendar
import csv
import datetime
import os
import io

from openpyxl import Workbook
from excel_style import put, style_sheet
from events import get_upcoming_events
from helpers import days_away_label, parse_month_list

REPORT_FOLDER = "reports"

def period_label(months):
    """Short text for file names: 'December', 'Jan_Feb_Mar', 'Full_Year'."""
    if len(months) == 12:
        return "Full_Year"
    if len(months) <= 3:
        return "_".join(calendar.month_name[m] for m in months)
    return "Multiple_Months"

def ask_period():
    """Ask which months to report on. Returns a list of months, or None."""
    print("\nWhich period?")
    print("1. Current month")
    print("2. Custom month(s)   e.g. 3  |  jan-mar  |  1,6,12")
    print("3. Whole year")

    choice = input("Enter choice: ").strip()

    if choice == "1":
        return [datetime.date.today().month]

    if choice == "2":
        months, invalid = parse_month_list(input("Enter month(s): "))

        if invalid:
            print("Could not understand:", ", ".join(invalid))
            return None
        if not months:
            print("No months entered.")
            return None
        return months

    if choice == "3":
        return list(range(1, 13))

    print("Invalid choice.")
    return None

def ask_formats():
    """Ask for the output format. Returns a list like ['csv', 'xlsx'], or None."""
    print("\nFile format?")
    print("1. CSV")
    print("2. Excel (.xlsx)")
    print("3. Both")

    choice = input("Enter choice: ").strip()

    if choice == "1":
        return ["csv"]
    if choice == "2":
        return ["xlsx"]
    if choice == "3":
        return ["csv", "xlsx"]

    print("Invalid choice.")
    return None

def write_report_files(base_name, headers, rows, formats, header_color):
    """Write one report as CSV and/or Excel inside REPORT_FOLDER.
    Returns the list of saved file paths."""
    os.makedirs(REPORT_FOLDER, exist_ok=True)
    saved = []

    if "csv" in formats:
        path = os.path.join(REPORT_FOLDER, base_name + ".csv")

        with open(path, "w", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            writer.writerow(headers)
            writer.writerows(rows)

        saved.append(path)

    if "xlsx" in formats:
        path = os.path.join(REPORT_FOLDER, base_name + ".xlsx")

        wb = Workbook()
        ws = wb.active
        ws.title = "Report"

        ws.append(headers)
        for row in rows:
            put(ws, row)

        style_sheet(ws, header_color)

        wb.save(path)
        saved.append(path)

    return saved

def birthday_report_rows(data, months, year):
    headers = ["Month", "Day", "ID", "Name", "Date of Birth",
               "Turning", "Color", "Snack", "Recognition"]
    rows = []

    for month in months:
        month_rows = []

        for emp_id, d in data.items():
            b = d["birthday"]

            if b and b.month == month:
                month_rows.append([
                    calendar.month_name[month], b.day, emp_id, d["name"],
                    b.strftime("%d %b %Y"), year - b.year,
                    d["color"], d["snack"], d["recognition"]
                ])

        month_rows.sort(key=lambda r: (r[1], r[3].lower()))
        rows.extend(month_rows)

    return headers, rows

def anniversary_report_rows(data, months, year):
    headers = ["Month", "Day", "ID", "Name", "Joining Date",
               "Years of Service", "Milestone", "Color", "Snack", "Recognition"]
    rows = []

    for month in months:
        month_rows = []

        for emp_id, d in data.items():
            j = d["joining_date"]

            if not j or j.month != month:
                continue

            years = year - j.year

            if years < 0:           # joining date in the future: not an anniversary
                continue

            month_rows.append([
                calendar.month_name[month], j.day, emp_id, d["name"],
                j.strftime("%d %b %Y"), years,
                "Yes" if years > 0 and years % 5 == 0 else "No",
                d["color"], d["snack"], d["recognition"]
            ])

        month_rows.sort(key=lambda r: (r[1], r[3].lower()))
        rows.extend(month_rows)

    return headers, rows

def upcoming_report_rows(data, today, days):
    headers = ["Date", "When", "ID", "Name", "Event", "Years",
               "Color", "Snack", "Recognition"]
    rows = []

    for e in get_upcoming_events(data, today, days):
        rows.append([
            e["Date"].strftime("%d %b %Y"), days_away_label(e["Days Away"]),
            e["ID"], e["Name"], e["Event"], e["Years"] or "",
            e["Color"], e["Snack"], e["Recognition"]
        ])

    return headers, rows

def error_report_rows(errors):
    headers = ["Source", "Line", "ID", "Name", "Field", "Raw Value", "Reason"]
    rows = [
        [e["Source"], e["Line"], e["ID"], e["Name"],
         e["Field"], e["Raw Value"], e["Reason"]]
        for e in errors
    ]
    return headers, rows

def generate_separate_reports(data, errors):
    """Menu for creating one file per report type."""
    print("\n===== SEPARATE REPORTS =====")
    print("1. Birthday report")
    print("2. Work anniversary report")
    print("3. Upcoming events report")
    print("4. Data errors report")
    print("5. All of the above")
    print("6. Back")

    choice = input("\nEnter choice: ").strip()

    if choice == "6":
        return

    if choice not in ("1", "2", "3", "4", "5"):
        print("Invalid choice.")
        return

    wanted = ["1", "2", "3", "4"] if choice == "5" else [choice]

    if not data:
        wanted = [w for w in wanted if w == "4"]

        if not wanted:
            print("No employees are loaded, so there is nothing to report. "
                  "Add employees first.")
            return

        print("No employees are loaded, so only the data errors report can be created.")

    today = datetime.date.today()
    year = today.year

    # Ask only for what the chosen reports need
    months = None
    if "1" in wanted or "2" in wanted:
        months = ask_period()
        if months is None:
            return

    look_ahead = 30
    if "3" in wanted:
        days_text = input("Upcoming events: look ahead how many days? (1-365, Enter for 30): ").strip()

        if days_text:
            if days_text.isdigit() and 1 <= int(days_text) <= 365:
                look_ahead = int(days_text)
            else:
                print("Please enter a whole number between 1 and 365.")
                return

    if months is None:
        period_text = ""
    elif len(months) == 12:
        period_text = "the whole year"
    else:
        period_text = period_label(months).replace("_", " ")

    # (title, file name, headers, rows, header color, reason shown if empty)
    built = []

    if "1" in wanted:
        headers, rows = birthday_report_rows(data, months, year)
        built.append(("Birthday report", f"birthdays_{period_label(months)}_{year}",
                      headers, rows, "1F4E78",
                      f"no employee has a birthday in {period_text}"))

    if "2" in wanted:
        headers, rows = anniversary_report_rows(data, months, year)
        built.append(("Work anniversary report", f"anniversaries_{period_label(months)}_{year}",
                      headers, rows, "2E7D32",
                      f"no work anniversaries in {period_text}"))

    if "3" in wanted:
        headers, rows = upcoming_report_rows(data, today, look_ahead)
        built.append(("Upcoming events report", f"upcoming_{look_ahead}_days_{today.isoformat()}",
                      headers, rows, "C55A11",
                      f"no events in the next {look_ahead} days"))

    if "4" in wanted:
        headers, rows = error_report_rows(errors)
        built.append(("Data errors report", f"data_errors_{today.isoformat()}",
                      headers, rows, "C00000",
                      "no data errors were logged"))

    print()
    to_write = []

    for title, base_name, headers, rows, color, reason in built:
        if rows:
            to_write.append((title, base_name, headers, rows, color))
        else:
            print(f"{title}: nothing to report ({reason}). No file created.")

    if not to_write:
        return

    formats = ask_formats()
    if formats is None:
        return

    all_saved = []

    for title, base_name, headers, rows, color in to_write:

        try:
            saved = write_report_files(base_name, headers, rows, formats, color)

        except PermissionError:
            print(f"{title}: could not save. Close the file if it is open in Excel and try again.")
            continue

        except OSError as error:
            print(f"{title}: could not save ({error}).")
            continue

        all_saved.extend(saved)
        print(f"{title}: {len(rows)} row(s)")

        for path in saved:
            print(f"    saved to {path}")

    if all_saved:
        print(f"\n{len(all_saved)} file(s) saved in the '{REPORT_FOLDER}' folder.")

def offer_export(base_name, headers, rows, header_color):
    """Ask whether to save the report just shown, then save it."""
    if not rows:
        return

    if input("\nExport this report? (yes/no): ").strip().lower() != "yes":
        return

    formats = ask_formats()
    if formats is None:
        return

    try:
        saved = write_report_files(base_name, headers, rows, formats, header_color)

    except PermissionError:
        print("Could not save. Close the file if it is open in Excel and try again.")

    except OSError as error:
        print(f"Could not save ({error}).")

    else:
        for path in saved:
            print(f"Saved to {path}")


def rows_to_csv_bytes(headers, rows):
    """CSV as bytes. The BOM (utf-8-sig) makes Excel show non-English names correctly."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


def rows_to_xlsx_bytes(headers, rows, header_color):
    """A styled one-sheet Excel file as bytes, for download buttons."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Report"

    ws.append(headers)
    for row in rows:
        put(ws, row)

    style_sheet(ws, header_color)

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()