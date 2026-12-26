import calendar
import datetime
from collections import Counter
from events import build_event_rows
from helpers import clean_pref, print_table
from reports import ask_period, offer_export, period_label

def preference_rows(data):
    headers = ["ID", "Name", "Color", "Snack", "Recognition"]
    rows = [
        [emp_id, d["name"], clean_pref(d["color"]),
         clean_pref(d["snack"]), clean_pref(d["recognition"])]
        for emp_id, d in sorted(data.items())
    ]
    return headers, rows

def preference_counts(data, key):
    return Counter(clean_pref(d[key]) for d in data.values())

def preference_summary_rows(data):
    headers = ["Category", "Preference", "Employees", "Percent"]
    total = len(data)
    rows = []

    for label, key in (("Snack", "snack"), ("Color", "color"),
                       ("Recognition", "recognition")):
        counts = preference_counts(data, key)

        for value, count in sorted(counts.items(), key=lambda x: (-x[1], x[0])):
            rows.append([label, value, count, f"{count / total * 100:.1f}%"])

    return headers, rows

def preference_group_rows(data, key):
    headers = ["Preference", "Employees With It", "ID", "Name"]
    counts = preference_counts(data, key)
    rows = []

    for emp_id, d in data.items():
        value = clean_pref(d[key])
        rows.append([value, counts[value], emp_id, d["name"]])

    rows.sort(key=lambda r: (-r[1], r[0], r[3].lower()))
    return headers, rows


def celebration_plan_rows(data, months, year):
    headers = ["Month", "Day", "ID", "Name", "Event",
               "Snack", "Color", "Recognition"]
    rows = []

    for month in months:
        for day, event, note in build_event_rows(data, month, year):
            rows.append([
                calendar.month_name[month], day, event["ID"], event["Name"],
                event["Event"], clean_pref(event["Snack"]),
                clean_pref(event["Color"]), clean_pref(event["Recognition"])
            ])

    return headers, rows


def missing_preference_rows(data):
    headers = ["ID", "Name", "Missing Fields"]
    rows = []

    for emp_id, d in sorted(data.items()):
        missing = [label for label, key in (("Color", "color"),
                                            ("Snack", "snack"),
                                            ("Recognition", "recognition"))
                   if clean_pref(d[key]) == "Not provided"]

        if missing:
            rows.append([emp_id, d["name"], ", ".join(missing)])

    return headers, rows





def employee_preference_report(data):
    """Menu for the employee preference reports."""
    print("\n===== EMPLOYEE PREFERENCE REPORT =====")
    print("1. All employee preferences")
    print("2. Preference summary (counts)")
    print("3. Group employees by a preference")
    print("4. Celebration planner (preferences of people with events)")
    print("5. Missing preferences")
    print("6. Back")

    choice = input("\nEnter choice: ").strip()

    if choice == "6":
        return

    if choice not in ("1", "2", "3", "4", "5"):
        print("Invalid choice.")
        return

    if not data:
        print("No employees found.")
        return

    today = datetime.date.today()

    # ----- 1. All preferences -----
    if choice == "1":
        headers, rows = preference_rows(data)

        print("\n--- All Employee Preferences ---")
        print_table(headers, rows, [6, 20, 14, 14, 14])
        print(f"Total employees: {len(rows)}")

        offer_export(f"preferences_all_{today.isoformat()}", headers, rows, "1F4E78")

    # ----- 2. Summary -----
    elif choice == "2":
        total = len(data)
        print(f"\n--- Preference Summary ({total} employees) ---")

        for label, key in (("Snacks", "snack"), ("Colors", "color"),
                           ("Recognition", "recognition")):
            counts = preference_counts(data, key)
            biggest = max(counts.values())

            print(f"\n{label}:")

            for value, count in sorted(counts.items(), key=lambda x: (-x[1], x[0])):
                bar = "#" * max(1, round(count / biggest * 20))
                print(f"  {value:<16}{count:<5}{count / total * 100:5.1f}%  {bar}")

        headers, rows = preference_summary_rows(data)
        offer_export(f"preference_summary_{today.isoformat()}", headers, rows, "2E7D32")

    # ----- 3. Group by a preference -----
    elif choice == "3":
        print("\nGroup by which preference?")
        print("1. Snack")
        print("2. Color")
        print("3. Recognition")

        pick = input("Enter choice: ").strip()
        options = {"1": ("Snack", "snack"), "2": ("Color", "color"),
                   "3": ("Recognition", "recognition")}

        if pick not in options:
            print("Invalid choice.")
            return

        label, key = options[pick]
        groups = {}

        for d in data.values():
            groups.setdefault(clean_pref(d[key]), []).append(d["name"])

        print(f"\n--- Employees Grouped by {label} ---")

        for value, names in sorted(groups.items(), key=lambda g: (-len(g[1]), g[0])):
            print(f"\n{value} ({len(names)})")
            print("   " + ", ".join(sorted(names, key=str.lower)))

        headers, rows = preference_group_rows(data, key)
        offer_export(f"preferences_by_{label.lower()}_{today.isoformat()}",
                     headers, rows, "C55A11")

    # ----- 4. Celebration planner -----
    elif choice == "4":
        months = ask_period()

        if months is None:
            return

        headers, rows = celebration_plan_rows(data, months, today.year)

        print(f"\n--- Celebration Planner ({period_label(months).replace('_', ' ')}) ---")

        if not rows:
            print("No birthdays or work anniversaries in this period.")
            return

        print_table(headers, rows, [12, 6, 6, 20, 20, 14, 12, 14])
        print(f"Total events: {len(rows)}")

        # Column positions in each row: Snack = 5, Recognition = 7
        snack_counts = Counter(r[5] for r in rows)
        recognition_counts = Counter(r[7] for r in rows)

        print("\nSnack shopping list (one per event):")

        for snack, count in sorted(snack_counts.items(), key=lambda x: (-x[1], x[0])):
            name = snack if snack != "Not provided" else "(no preference given)"
            print(f"  {name:<24}x {count}")

        print("\nRecognition style:")
        print(f"  Public   {recognition_counts.get('Public', 0):<4}announce in a meeting or on a team channel")
        print(f"  Private  {recognition_counts.get('Private', 0):<4}personal message or one-to-one wish")

        unknown = recognition_counts.get("Not provided", 0)
        if unknown:
            print(f"  Unknown  {unknown:<4}ask before announcing")

        offer_export(f"celebration_plan_{period_label(months)}_{today.year}",
                     headers, rows, "7030A0")

    # ----- 5. Missing preferences -----
    elif choice == "5":
        headers, rows = missing_preference_rows(data)

        print("\n--- Employees With Missing Preferences ---")

        if not rows:
            print("Everyone has all three preferences filled in.")
            return

        print_table(headers, rows, [6, 20, 40])
        print(f"{len(rows)} of {len(data)} employee(s) have missing preferences.")

        offer_export(f"missing_preferences_{today.isoformat()}", headers, rows, "C00000")   



