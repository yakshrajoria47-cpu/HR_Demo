import calendar
import csv
import datetime

from error_log import data_errors
from events import (build_event_rows, build_event_summary,
                    get_monthly_events, get_upcoming_events)
from helpers import (days_away_label, has_employees, parse_month_input,
                     parse_month_list)


# ---------- Option 7 ----------
def view_custom_month(common):
    if not has_employees(common):
        return
    print("\n===== EVENTS FOR A CUSTOM MONTH =====")

    month_text = input("Enter month (1-12 or name, e.g. 5 or May): ")
    selected_month = parse_month_input(month_text)

    if selected_month is None:
        print("Invalid month. Enter a number 1-12 or a month name.")
        return

    month_label = calendar.month_name[selected_month]
    events = get_monthly_events(common, selected_month)

    if not events:
        print(f"\nNo birthdays or work anniversaries in {month_label}.")
        return

    this_year = datetime.date.today().year
    rows = []

    for event in events:
        d = common[event["ID"]]

        if event["Event"] == "Birthday":
            day = d["birthday"].day
            note = ""
        else:
            day = d["joining_date"].day
            years = this_year - d["joining_date"].year
            note = f"{years} year(s)" if years > 0 else "Joined this year"

        rows.append((day, event, note))

    # Sort by day of month, then name
    rows.sort(key=lambda r: (r[0], r[1]["Name"].lower()))

    print(f"\n--- Events in {month_label} ---")
    print(
        f"{'Day':<6}{'ID':<6}{'Name':<20}"
        f"{'Event':<20}{'Service':<18}"
    )
    print("-" * 70)

    for day, event, note in rows:
        print(
            f"{day:<6}{event['ID']:<6}{event['Name'][:18]:<20}"
            f"{event['Event']:<20}{note:<18}"
        )

    print("-" * 70)
    print(f"Total events: {len(rows)}")

    export = input("\nExport this list to CSV? (yes/no): ").strip().lower()

    if export == "yes":
        filename = f"report_{month_label}.csv"

        try:
            with open(filename, "w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(
                    file,
                    fieldnames=[
                        "ID", "Name", "Event", "Month",
                        "Color", "Snack", "Recognition"
                    ]
                )
                writer.writeheader()
                writer.writerows(events)

            print(f"Saved to {filename}")

        except OSError as error:
            print(f"Could not save file: {error}")


# ---------- Option 8 ----------
def view_multiple_months(common):
    if not has_employees(common):
        return
    print("\n===== EVENTS FOR MULTIPLE MONTHS =====")
    print("Examples:  1,3,5   |   jan-mar   |   nov-feb   |   all")

    month_text = input("Enter months: ")
    selected_months, invalid_parts = parse_month_list(month_text)

    if invalid_parts:
        print("Could not understand:", ", ".join(invalid_parts))
        print("Please try again.")
        return

    if not selected_months:
        print("No months entered.")
        return

    this_year = datetime.date.today().year
    all_events = []
    month_counts = []

    for month in selected_months:

        month_label = calendar.month_name[month]
        rows = build_event_rows(common, month, this_year)

        print(f"\n=== {month_label.upper()} ===")

        if not rows:
            print("No birthdays or work anniversaries.")
            month_counts.append((month_label, 0))
            continue        # stays continue: skips to the next month

        print(
            f"{'Day':<6}{'ID':<6}{'Name':<20}"
            f"{'Event':<20}{'Service':<18}"
        )
        print("-" * 70)

        for day, event, note in rows:
            print(
                f"{day:<6}{event['ID']:<6}{event['Name'][:18]:<20}"
                f"{event['Event']:<20}{note:<18}"
            )
            all_events.append(event)

        month_counts.append((month_label, len(rows)))

    # Summary
    print("\n===== SUMMARY =====")

    for label, count in month_counts:
        print(f"{label:<12}{count} event(s)")

    print("-" * 25)
    print(f"{'Total':<12}{len(all_events)} event(s)")

    if not all_events:
        return

    export = input("\nExport these events to CSV? (yes/no): ").strip().lower()

    if export == "yes":

        if len(selected_months) <= 4:
            names = "_".join(calendar.month_abbr[m] for m in selected_months)
            filename = f"report_{names}.csv"
        else:
            filename = "report_multiple_months.csv"

        try:
            with open(filename, "w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(
                    file,
                    fieldnames=[
                        "ID", "Name", "Event", "Month",
                        "Color", "Snack", "Recognition"
                    ]
                )
                writer.writeheader()
                writer.writerows(all_events)

            print(f"Saved to {filename}")

        except OSError as error:
            print(f"Could not save file: {error}")


# ---------- Option 9 ----------
def view_upcoming(common):
    if not has_employees(common):
        return
    print("\n===== UPCOMING EVENTS =====")

    days_text = input("Look ahead how many days? (1-365, Enter for 30): ").strip()

    if not days_text:
        look_ahead = 30
    elif days_text.isdigit() and 1 <= int(days_text) <= 365:
        look_ahead = int(days_text)
    else:
        print("Please enter a whole number between 1 and 365.")
        return

    today = datetime.date.today()
    upcoming = get_upcoming_events(common, today, look_ahead)

    print(
        f"\n--- Next {look_ahead} day(s): "
        f"{today.strftime('%d %b %Y')} to "
        f"{(today + datetime.timedelta(days=look_ahead)).strftime('%d %b %Y')} ---"
    )

    if not upcoming:
        print("No upcoming birthdays or work anniversaries.")
        return

    print(
        f"{'Date':<14}{'When':<14}{'ID':<6}{'Name':<20}"
        f"{'Event':<20}{'Service':<12}"
    )
    print("-" * 86)

    for e in upcoming:
        service = f"{e['Years']} year(s)" if e["Years"] else ""

        print(
            f"{e['Date'].strftime('%d %b %Y'):<14}"
            f"{days_away_label(e['Days Away']):<14}"
            f"{e['ID']:<6}{e['Name'][:18]:<20}"
            f"{e['Event']:<20}{service:<12}"
        )

    print("-" * 86)

    birthdays = sum(1 for e in upcoming if e["Event"] == "Birthday")
    anniversaries = len(upcoming) - birthdays

    print(
        f"Total: {len(upcoming)} event(s) "
        f"({birthdays} birthday(s), {anniversaries} anniversary(ies))"
    )

    export = input("\nExport this list to CSV? (yes/no): ").strip().lower()

    if export == "yes":
        filename = f"upcoming_events_{look_ahead}_days.csv"

        try:
            with open(filename, "w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(
                    file,
                    fieldnames=[
                        "ID", "Name", "Event", "Date", "Days Away",
                        "Years", "Color", "Snack", "Recognition"
                    ]
                )
                writer.writeheader()

                for e in upcoming:
                    row = dict(e)
                    row["Date"] = e["Date"].isoformat()
                    row["Years"] = e["Years"] if e["Years"] else ""
                    writer.writerow(row)

            print(f"Saved to {filename}")

        except OSError as error:
            print(f"Could not save file: {error}")


# ---------- Option 10 ----------
def event_summary(common):

    print("\n===== EVENT SUMMARY =====")

    if not has_employees(common):
        return

    today = datetime.date.today()
    summary = build_event_summary(common, today.year)

    def month_list(numbers):
        return ", ".join(calendar.month_name[m] for m in numbers)

    # ----- Overview -----
    print(f"\n--- Overview ({summary['year']}) ---")
    print(f"Total employees:       {summary['total_employees']}")
    print(f"Birthdays:             {summary['total_birthdays']}")
    print(f"Work anniversaries:    {summary['total_anniversaries']}")

    this_month_count = len(get_monthly_events(common, today.month))
    next_30_count = len(get_upcoming_events(common, today, 30))

    print(f"This month ({calendar.month_name[today.month]}): {this_month_count} event(s)")
    print(f"Next 30 days:          {next_30_count} event(s)")  

    
    # ----- Month by month -----
    print("\n--- Events by Month ---")
    print(f"{'Month':<12}{'Bdays':<7}{'Annivs':<8}{'Total':<7}Chart")
    print("-" * 60)

    max_total = max(summary["totals_by_month"])

    for i in range(12):
        b = summary["birthdays_by_month"][i]
        a = summary["anniversaries_by_month"][i]
        t = summary["totals_by_month"][i]
        bar = "#" * (round(t / max_total * 25) if max_total else 0)

        print(f"{calendar.month_name[i + 1]:<12}{b:<7}{a:<8}{t:<7}{bar}")

    print("-" * 60)

    if summary["busiest"]:
        print(f"Busiest month(s):  {month_list(summary['busiest'])} ({max_total} events)")
    print(f"Quietest month(s): {month_list(summary['quietest'])} ({min(summary['totals_by_month'])} events)")

    # ----- Milestones -----
    print(f"\n--- Milestone Anniversaries in {summary['year']} (every 5 years) ---")

    if summary["milestones"]:
        for m in summary["milestones"]:
            print(
                f"{calendar.month_abbr[m['Month']]} {m['Day']:<4}"
                f"{m['Name']:<20}{m['Years']} years  (ID {m['ID']})"
            )
    else:
        print("None this year.")

    # ----- Preferences -----
    print("\n--- Most Popular Preferences ---")

    for label, items in (("Snacks", summary["top_snacks"]),
                         ("Colors", summary["top_colors"]),
                         ("Recognition", summary["top_recognition"])):
        if items:
            text = ", ".join(f"{name} ({count})" for name, count in items)
        else:
            text = "No data"
        print(f"{label + ':':<14}{text}")

    # ----- Data quality -----
    print("\n--- Data Quality ---")
    print(f"Data errors logged:        {len(data_errors)}")
    print(f"Employees without birthday: {summary['missing_birthday']}")
    print(f"Employees without joining date: {summary['missing_joining']}")

    # ----- Export -----
    export = input("\nExport the month-by-month table to CSV? (yes/no): ").strip().lower()

    if export == "yes":
        filename = f"event_summary_{summary['year']}.csv"

        try:
            with open(filename, "w", newline="", encoding="utf-8") as file:
                writer = csv.writer(file)
                writer.writerow(["Month", "Birthdays", "Work Anniversaries", "Total"])

                for i in range(12):
                    writer.writerow([
                        calendar.month_name[i + 1],
                        summary["birthdays_by_month"][i],
                        summary["anniversaries_by_month"][i],
                        summary["totals_by_month"][i]
                    ])

            print(f"Saved to {filename}")

        except OSError as error:
            print(f"Could not save file: {error}") 