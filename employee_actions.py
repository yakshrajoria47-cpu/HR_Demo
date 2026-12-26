import datetime
import sqlite3

import database

import config
import employee_store as store
from error_log import data_errors
from helpers import (InputCancelled, ask_choice, ask_date, ask_int, ask_text,
                     ask_yes_no, validate_name)


# ---------- Prompts (the rules themselves live in employee_store.py) ----------
def ask_name():
    return ask_text("Employee Name: ", validator=validate_name)


def ask_color():
    return ask_text("Favorite Color: ", max_length=30,
                    validator=lambda t: store.check_preference(t, "Color"))


def ask_snack():
    return ask_text("Favorite Snack: ", max_length=30,
                    validator=lambda t: store.check_preference(t, "Snack"))


def ask_recognition():
    return ask_choice("Preferred Recognition (Public/Private): ",
                      store.RECOGNITION_CHOICES)


def ask_new_value(dict_field, details, today):
    """Ask for a new value for one field. Returns the value, or None if it can't be changed."""
    if dict_field == "name":
        return ask_name()

    if dict_field == "birthday":
        earliest, latest = store.birthday_limits(today, details["joining_date"])

        if earliest > latest:
            print("No birthday is possible with the current joining date. Fix that first.")
            return None

        return ask_date("New birthday (YYYY-MM-DD): ", earliest, latest)

    if dict_field == "joining_date":
        earliest, latest = store.joining_limits(today, details["birthday"])
        return ask_date("New joining date (YYYY-MM-DD): ", earliest, latest)

    if dict_field == "color":
        return ask_color()

    if dict_field == "snack":
        return ask_snack()

    return ask_recognition()


# ---------- Option 1 ----------
def search_by_id(common):

    try:
        lookup_id = ask_int("\nEnter Employee ID: ", minimum=1)
    except InputCancelled:
        return

    if lookup_id in common:

        details = common[lookup_id]

        print("\n===== EMPLOYEE INFORMATION =====")

        print("Name:", details["name"])

        print(
            "Birthday:",
            details["birthday"].strftime("%d %B %Y")
            if details["birthday"] else "Not provided"
        )

        print(
            "Joining Date:",
            details["joining_date"].strftime("%d %B %Y")
            if details["joining_date"] else "Not provided"
        )

        print("Color:", details["color"])
        print("Snack:", details["snack"])
        print("Recognition:", details["recognition"])

        issues = [e for e in data_errors if e["ID"] == lookup_id]

        if issues:
            print("\nData issues:")

            for e in issues:
                print(
                    f"- {e['Source']} line {e['Line']} | "
                    f"{e['Field']}: {e['Reason']}"
                )

    else:
        print("Employee not found.")


# ---------- Option 2 ----------
def add_employee(employees, preferences, common):

    print("\n===== ADD NEW EMPLOYEE =====")
    print("(Type 'cancel' at any prompt to go back.)")

    today = datetime.date.today()

    try:
        while True:
            new_id = ask_int("Employee ID: ", minimum=1, maximum=999999)

            if new_id in employees or new_id in preferences:
                print("This Employee ID already exists. Try another.")
                continue

            break

        name = ask_name()

        earliest, latest = store.birthday_limits(today)
        birthday = ask_date("Birthday (YYYY-MM-DD): ", earliest, latest)

        earliest, latest = store.joining_limits(today, birthday)
        joining_date = ask_date("Joining Date (YYYY-MM-DD): ", earliest, latest)

        color = ask_color()
        snack = ask_snack()
        recognition = ask_recognition()

        print("\n--- Please check ---")
        print("ID:          ", new_id)
        print("Name:        ", name)
        print("Birthday:    ", birthday.isoformat())
        print("Joining Date:", joining_date.isoformat())
        print("Color:       ", color)
        print("Snack:       ", snack)
        print("Recognition: ", recognition)

        if not ask_yes_no("\nSave this employee? (yes/no): "):
            print("Employee addition cancelled.")
            return

    except InputCancelled:
        print("Cancelled. Nothing was saved.")
        return

    emp = {"id": new_id, "name": name, "birthday": birthday,
           "joining_date": joining_date, "color": color,
           "snack": snack, "recognition": recognition}

    # Final safety net: the same full check the web app uses
    problems = store.validate_new_employee(emp, set(employees) | set(preferences), today)

    if problems:
        for problem in problems:
            print("Not saved:", problem)
        return

    try:
        database.add_employee(emp)

    except (ValueError, sqlite3.Error) as error:
        print(f"Error saving employee: {error}")
        return

    employees[new_id] = {"name": name, "birthday": birthday,
                         "joining_date": joining_date}
    preferences[new_id] = {"color": color, "snack": snack,
                           "recognition": recognition}
    common[new_id] = {**employees[new_id], **preferences[new_id]}

    print("\nEmployee added successfully!")
    print("Employee ID:", new_id)
    print("Employee Name:", name)


# ---------- Option 3 ----------
def update_employee(employees, preferences, common):

    print("\n===== UPDATE EMPLOYEE =====")
    print("(Type 'cancel' at any prompt to go back.)")

    today = datetime.date.today()

    # Built here so the file paths are read at call time
    fields = {
        "1": ("Name", "name", config.EMPLOYEE_FILE),
        "2": ("Birthday", "birthday", config.EMPLOYEE_FILE),
        "3": ("Joining_Date", "joining_date", config.EMPLOYEE_FILE),
        "4": ("Color", "color", config.PREFERENCE_FILE),
        "5": ("Snack", "snack", config.PREFERENCE_FILE),
        "6": ("Recognition", "recognition", config.PREFERENCE_FILE),
    }

    try:
        update_id = ask_int("Enter Employee ID: ", minimum=1)

        if update_id not in employees:
            print("Employee not found.")
            return

        details = common[update_id]

        print("\nEmployee:", details["name"])

        print("\nWhat would you like to update?")
        print("1. Name")
        print("2. Birthday")
        print("3. Joining Date")
        print("4. Favorite Color")
        print("5. Favorite Snack")
        print("6. Preferred Recognition")
        print("7. Cancel")

        field_choice = ask_choice("\nEnter choice: ", ["1", "2", "3", "4", "5", "6", "7"])

        if field_choice == "7":
            print("Update cancelled.")
            return

        csv_field, dict_field, file_path = fields[field_choice]

        current = details[dict_field]

        if isinstance(current, datetime.date):
            current = current.isoformat()

        print("Current value:", current or "Not provided")

        new_value = ask_new_value(dict_field, details, today)

        if new_value is None:
            return

        if not ask_yes_no("\nConfirm update? (yes/no): "):
            print("Update cancelled.")
            return

    except InputCancelled:
        print("Cancelled. Nothing was changed.")
        return

    try:
        database.update_field(update_id, dict_field, new_value)

    except (ValueError, sqlite3.Error) as error:
        print("Update failed:", error)
        return    

    details[dict_field] = new_value

    if file_path == config.EMPLOYEE_FILE:
        employees[update_id][dict_field] = new_value
    else:
        preferences[update_id][dict_field] = new_value

    print("\nEmployee updated successfully!")


# ---------- Option 4 ----------
def delete_employee(employees, preferences, common):

    print("\n===== DELETE EMPLOYEE =====")
    print("(Type 'cancel' at any prompt to go back.)")

    try:
        delete_id = ask_int("Enter Employee ID: ", minimum=1)

        if delete_id not in employees:
            print("Employee not found.")
            return

        details = common[delete_id]

        print("\nEmployee found!")
        print("ID:", delete_id)
        print("Name:", details["name"])

        print("\nWARNING: This employee will be permanently deleted.")

        confirm = ask_text("Type DELETE to confirm: ", allow_blank=True)

    except InputCancelled:
        print("Cancelled. Nothing was deleted.")
        return

    if confirm != "DELETE":
        print("Deletion cancelled.")
        return

    try:
        database.backup_database()
        database.delete_employee(delete_id)

    except (OSError, ValueError, sqlite3.Error) as error:
        print("Deletion failed:", error)
        return

    employees.pop(delete_id, None)
    preferences.pop(delete_id, None)
    common.pop(delete_id, None)

    print("\nEmployee deleted successfully!")
    print("Deleted Employee ID:", delete_id)


# ---------- Option 5 ----------
def search_by_name(common):

    print("\n===== SEARCH EMPLOYEE BY NAME =====")

    search_name = input("Enter employee name: ").strip().lower()

    if not search_name:
        print("Please enter a name.")
        return

    matches = [(emp_id, d) for emp_id, d in common.items()
               if search_name in d["name"].lower()]

    if not matches:
        print("No matching employees found.")
        return

    print(f"\nFound {len(matches)} matching employee(s):")

    for emp_id, details in matches:

        print("\n------------------------")
        print("Employee ID:", emp_id)
        print("Name:", details["name"])

        print(
            "Birthday:",
            details["birthday"].strftime("%d %B %Y")
            if details["birthday"] else "Not provided"
        )

        print(
            "Joining Date:",
            details["joining_date"].strftime("%d %B %Y")
            if details["joining_date"] else "Not provided"
        )

        print("Color:", details["color"])
        print("Snack:", details["snack"])
        print("Recognition:", details["recognition"])


# ---------- Option 6 ----------
def display_all(common):

    print("\n===== ALL EMPLOYEES =====")

    if not common:
        print("No employees found.")
        return

    print(
        f"{'ID':<6}{'Name':<20}{'Birthday':<14}"
        f"{'Joining Date':<14}{'Color':<10}"
        f"{'Snack':<12}{'Recognition':<12}"
    )
    print("-" * 88)

    for emp_id in sorted(common):

        d = common[emp_id]

        birthday = (d["birthday"].strftime("%d %b %Y")
                    if d["birthday"] else "Not provided")
        joining = (d["joining_date"].strftime("%d %b %Y")
                   if d["joining_date"] else "Not provided")

        print(
            f"{emp_id:<6}{d['name'][:18]:<20}{birthday:<14}"
            f"{joining:<14}{d['color'][:8]:<10}"
            f"{d['snack'][:10]:<12}{d['recognition'][:10]:<12}"
        )

    print("-" * 88)
    print(f"Total employees: {len(common)}")