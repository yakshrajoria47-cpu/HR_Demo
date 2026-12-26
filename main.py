import csv
import datetime
import database

from greetings import greetings_menu
from report_mail import report_mail_menu
from employee_import import import_menu
from digest import digest_menu
from error_log import data_errors, save_error_log
from event_views import (event_summary, view_custom_month,
                         view_multiple_months, view_upcoming)
from employee_actions import (add_employee, delete_employee, display_all,
                              search_by_id, search_by_name, update_employee)
from events import get_monthly_events
from excel_report import export_full_workbook
from preferences import employee_preference_report
from quality import data_quality_summary
from reports import generate_separate_reports

MONTHLY_FIELDS = ["ID", "Name", "Event", "Month", "Color", "Snack", "Recognition"]


def write_monthly_csv(events, path="report.csv"):
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=MONTHLY_FIELDS)
        writer.writeheader()
        writer.writerows(events)


def build_menu(employees, preferences, common):
    """Each entry is (label, action). The numbers are generated from the order."""
    return [
        ("Search Employee by ID",          lambda: search_by_id(common)),
        ("Add New Employee",               lambda: add_employee(employees, preferences, common)),
        ("Update Employee",                lambda: update_employee(employees, preferences, common)),
        ("Delete Employee",                lambda: delete_employee(employees, preferences, common)),
        ("Search Employee by Name",        lambda: search_by_name(common)),
        ("Display All Employees",          lambda: display_all(common)),
        ("View Events for a Custom Month", lambda: view_custom_month(common)),
        ("View Events for Multiple Months", lambda: view_multiple_months(common)),
        ("View Upcoming Events",           lambda: view_upcoming(common)),
        ("Event Summary",                  lambda: event_summary(common)),
        ("Generate Separate Reports",      lambda: generate_separate_reports(common, data_errors)),
        ("Employee Preference Report",     lambda: employee_preference_report(common)),
        ("Data Quality Summary",           lambda: data_quality_summary(common, data_errors)),
        ("Export Full Excel Workbook",     lambda: export_full_workbook(common, data_errors)),
        ("Celebration Digest (preview / email)", lambda: digest_menu(common)),
        ("Email a Report", lambda: report_mail_menu(common, data_errors)),
        ("Import Employees from CSV", lambda: import_menu(employees, preferences, common)),
        ("Greeting Messages", lambda: greetings_menu(common)),
    ]


def main():
    # ---------- Load ----------
    database.init_db()
    employees, preferences, common = database.load_all()

    # ---------- Start-up report ----------
    current_month = datetime.datetime.now().month
    monthly_events = get_monthly_events(common, current_month)

    if not common:
        print("\nNo employees are loaded. Use 'Add New Employee' or check employee.csv.")

    print("\n--- Events this month ---")

    if not monthly_events:
        print("No birthdays or work anniversaries this month.")

    for event in monthly_events:
        print(event["Name"], "-", event["Event"], "-", event["Month"])
        
    write_monthly_csv(monthly_events)
    save_error_log()
    print(f"\n{len(data_errors)} data error(s) found. See data_errors.csv")
    # ---------- Menu loop ----------
    menu = build_menu(employees, preferences, common)
    exit_number = len(menu) + 1

    while True:
        print("\n===== HR MANAGEMENT SYSTEM =====")

        for number, (label, _) in enumerate(menu, start=1):
            print(f"{number}. {label}")

        print(f"{exit_number}. Exit")

        choice = input("\nEnter your choice: ").strip()

        if choice == str(exit_number):
            print("\nExiting HR Management System...")
            break

        if choice.isdigit() and 1 <= int(choice) <= len(menu):
            menu[int(choice) - 1][1]()
        else:
            print(f"Invalid choice. Please select 1 to {exit_number}.")

    # ---------- Final reports (data may have changed) ----------
    write_monthly_csv(get_monthly_events(common, current_month))
    export_full_workbook(common, data_errors)


if __name__ == "__main__":
    main()