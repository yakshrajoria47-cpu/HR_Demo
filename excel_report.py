import calendar
import datetime
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import DataBarRule, FormulaRule
from openpyxl.styles import Alignment, Font
from excel_style import BORDER, HEADER_COLOR, add_table_sheet, color_event_column, save_workbook_safely, solid, style_header
from events import build_event_summary, get_monthly_events, get_upcoming_events
from helpers import clean_pref, date_in_year, days_away_label, years_between
from preferences import preference_counts
from quality import build_quality_report

def build_hr_workbook(data, errors, today):
    """Build the full multi-sheet HR workbook and return it (not saved yet)."""
    year = today.year
    month_label = calendar.month_name[today.month]

    summary = build_event_summary(data, year)
    quality = build_quality_report(data, errors, today)
    month_events = get_monthly_events(data, today.month)
    upcoming = get_upcoming_events(data, today, 30)

    wb = Workbook()

    # =============== SHEET 1: SUMMARY ===============
    ws = wb.active
    ws.title = "Summary"

    ws["A1"] = "HR Report Summary"
    ws["A1"].font = Font(bold=True, size=16, color=HEADER_COLOR)
    ws["A2"] = f"Generated on {today.strftime('%d %B %Y')}"
    ws["A2"].font = Font(italic=True, color="595959")

    metrics = [
        ("Total employees", summary["total_employees"]),
        ("Birthdays on file", summary["total_birthdays"]),
        ("Work anniversaries on file", summary["total_anniversaries"]),
        (f"Events in {month_label}", len(month_events)),
        ("Events in the next 30 days", len(upcoming)),
        ("Records with no issues", f"{quality['clean_pct']:.1f}%"),
        ("Data quality rating", quality["rating"]),
        ("Problems logged at start-up", len(errors)),
    ]

    rating_colors = {"Excellent": "C6EFCE", "Good": "C6EFCE",
                     "Fair": "FFEB9C", "Needs attention": "FFC7CE"}

    for row_number, (label, value) in enumerate(metrics, start=4):
        label_cell = ws.cell(row=row_number, column=1, value=label)
        value_cell = ws.cell(row=row_number, column=2, value=value)

        label_cell.font = Font(bold=True)
        label_cell.border = BORDER
        value_cell.border = BORDER
        value_cell.alignment = Alignment(horizontal="left")

        if label == "Data quality rating":
            value_cell.fill = solid(rating_colors.get(value, "FFFFFF"))
            value_cell.font = Font(bold=True)

    table_header = 4 + len(metrics) + 1

    for column, text in enumerate(["Month", "Birthdays", "Anniversaries", "Total"], start=1):
        ws.cell(row=table_header, column=column, value=text)

    style_header(ws[table_header][:4], HEADER_COLOR)

    for i in range(12):
        row_number = table_header + 1 + i
        values = [
            calendar.month_name[i + 1],
            summary["birthdays_by_month"][i],
            summary["anniversaries_by_month"][i],
            summary["totals_by_month"][i],
        ]

        for column, value in enumerate(values, start=1):
            cell = ws.cell(row=row_number, column=column, value=value)
            cell.border = BORDER

            if column > 1:
                cell.alignment = Alignment(horizontal="center")

    first_data = table_header + 1
    last_data = table_header + 12

    ws.conditional_formatting.add(
        f"D{first_data}:D{last_data}",
        DataBarRule(start_type="num", start_value=0, end_type="max", color="5B9BD5"))

    chart = BarChart()
    chart.type = "col"
    chart.grouping = "stacked"
    chart.overlap = 100
    chart.title = f"Events by Month ({year})"
    chart.y_axis.title = "Events"
    chart.x_axis.delete = False      # keeps the axes visible in newer Excel versions
    chart.y_axis.delete = False
    chart.add_data(Reference(ws, min_col=2, max_col=3,
                             min_row=table_header, max_row=last_data),
                   titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=1, min_row=first_data, max_row=last_data))
    chart.width = 20
    chart.height = 9
    ws.add_chart(chart, "F3")

    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 18
    ws.column_dimensions["C"].width = 16
    ws.column_dimensions["D"].width = 10

    # =============== SHEET 2: THIS MONTH ===============
    month_rows = []

    for e in month_events:
        d = data[e["ID"]]
        original = d["birthday"] if e["Event"] == "Birthday" else d["joining_date"]
        occurrence = date_in_year(original, year)

        month_rows.append([
            occurrence, occurrence.strftime("%A"), e["ID"], e["Name"], e["Event"],
            year - original.year, e["Color"], e["Snack"], e["Recognition"]
        ])

    month_rows.sort(key=lambda r: (r[0], r[3].lower()))

    ws = add_table_sheet(
        wb, f"{month_label} Events",
        ["Date", "Day", "ID", "Name", "Event", "Age / Years",
         "Color", "Snack", "Recognition"],
        month_rows, "1F4E78", date_columns=(1,),
        empty_message=f"No birthdays or work anniversaries in {month_label}.")
        

    last = max(ws.max_row, 2)
    ws.conditional_formatting.add(
        f"A2:I{last}",
        FormulaRule(formula=["$A2=TODAY()"], fill=solid("FFF2CC")))
    ws.conditional_formatting.add(
        f"A2:I{last}",
        FormulaRule(formula=["$A2<TODAY()"], font=Font(color="808080")))
    color_event_column(ws, "E")

    # =============== SHEET 3: UPCOMING 30 DAYS ===============
    upcoming_rows = [
        [e["Date"], days_away_label(e["Days Away"]), e["ID"], e["Name"], e["Event"],
         e["Years"] or "", e["Color"], e["Snack"], e["Recognition"]]
        for e in upcoming
    ]

    ws = add_table_sheet(
        wb, "Upcoming 30 Days",
        ["Date", "When", "ID", "Name", "Event", "Years",
         "Color", "Snack", "Recognition"],
        upcoming_rows, "C55A11", date_columns=(1,),
        empty_message="No events in the next 30 days.")


    color_event_column(ws, "E")

    # =============== SHEET 4: ALL EMPLOYEES ===============
    employee_rows = []

    for emp_id, d in sorted(data.items()):
        joined = d["joining_date"]

        employee_rows.append([
            emp_id, d["name"], d["birthday"], joined,
            years_between(joined, today) if joined and joined <= today else "",
            clean_pref(d["color"]), clean_pref(d["snack"]), clean_pref(d["recognition"])
        ])

    add_table_sheet(
        wb, "All Employees",
        ["ID", "Name", "Birthday", "Joining Date", "Years of Service",
         "Color", "Snack", "Recognition"],
        employee_rows, "2E7D32", date_columns=(3, 4))

    # =============== SHEET 5: PREFERENCES ===============
    total = len(data)
    preference_rows_list = []

    for label, key in (("Snack", "snack"), ("Color", "color"),
                       ("Recognition", "recognition")):
        counts = preference_counts(data, key)

        for value, count in sorted(counts.items(), key=lambda x: (-x[1], x[0])):
            preference_rows_list.append([label, value, count, count / total])

    ws = add_table_sheet(
        wb, "Preferences", ["Category", "Preference", "Employees", "Share"],
        preference_rows_list, "7030A0")

    for row in ws.iter_rows(min_row=2, min_col=4, max_col=4):
        for cell in row:
            cell.number_format = "0.0%"

    if ws.max_row > 1:
        ws.conditional_formatting.add(
            f"D2:D{ws.max_row}",
            DataBarRule(start_type="num", start_value=0, end_type="num",
                        end_value=1, color="B48AD6"))

    # =============== SHEET 6: DATA QUALITY (only if there are issues) ===============
    quality_rows = [
        [emp_id, data[emp_id]["name"], category, message]
        for emp_id in sorted(quality["issues"])
        for category, message in quality["issues"][emp_id]
    ]

    if quality_rows:
        add_table_sheet(wb, "Data Quality", ["ID", "Name", "Category", "Issue"],
                        quality_rows, "C00000")

    # =============== SHEET 7: DATA ERRORS (only if there are any) ===============
    if errors:
        add_table_sheet(
            wb, "Data Errors",
            ["Source", "Line", "ID", "Name", "Field", "Raw Value", "Reason"],
            [[e["Source"], e["Line"], e["ID"], e["Name"],
              e["Field"], e["Raw Value"], e["Reason"]] for e in errors],
            "C00000")

    return wb

def export_full_workbook(data, errors, path="HR_Report.xlsx"):
    if not data:
        print("No employees to export, so HR_Report.xlsx was not changed.")
        return

    wb = build_hr_workbook(data, errors, datetime.date.today())

    try:
        saved = save_workbook_safely(wb, path)

    except OSError as error:
        print(f"Could not save the Excel workbook: {error}")
        return

    print(f"Excel workbook saved to {saved}")

    if saved != path:
        print(f"({path} is open in Excel, so a new file name was used.)")
