import datetime
from collections import Counter
from helpers import clean_pref, print_table, years_between
from reports import offer_export

MIN_WORK_AGE = 16
MAX_EMPLOYEE_AGE = 80
VALID_RECOGNITION = {"public", "private"}

def quality_rating(percent):
    if percent >= 95:
        return "Excellent"
    if percent >= 85:
        return "Good"
    if percent >= 70:
        return "Fair"
    return "Needs attention"

def find_record_issues(data, today):
    """Check every employee. Returns {emp_id: [(category, message), ...]}."""
    issues = {}

    def add(emp_id, category, message):
        issues.setdefault(emp_id, []).append((category, message))

    by_name = {}

    for emp_id, d in data.items():
        name = (d["name"] or "").strip()
        birthday = d["birthday"]
        joined = d["joining_date"]

        # ----- Missing data -----
        if not name:
            add(emp_id, "Missing data", "Name is blank")
        else:
            by_name.setdefault(name.lower(), []).append(emp_id)

        if birthday is None:
            add(emp_id, "Missing data", "Birthday is missing")

        if joined is None:
            add(emp_id, "Missing data", "Joining date is missing")

        for label, key in (("Color", "color"), ("Snack", "snack"),
                           ("Recognition", "recognition")):
            if clean_pref(d[key]) == "Not provided":
                add(emp_id, "Missing data", f"{label} is missing")

        # ----- Suspicious dates -----
        if birthday:
            if birthday > today:
                add(emp_id, "Suspicious date", "Birthday is in the future")
            else:
                age = years_between(birthday, today)

                if age < MIN_WORK_AGE:
                    add(emp_id, "Suspicious date",
                        f"Birthday gives age {age} (under {MIN_WORK_AGE})")
                elif age > MAX_EMPLOYEE_AGE:
                    add(emp_id, "Suspicious date",
                        f"Birthday gives age {age} (over {MAX_EMPLOYEE_AGE})")

        if joined and joined > today:
            add(emp_id, "Suspicious date", "Joining date is in the future")

        if birthday and joined:
            if joined < birthday:
                add(emp_id, "Suspicious date", "Joining date is before the birthday")
            else:
                age_at_joining = years_between(birthday, joined)

                if age_at_joining < MIN_WORK_AGE:
                    add(emp_id, "Suspicious date",
                        f"Joined at age {age_at_joining} (under {MIN_WORK_AGE})")

        # ----- Invalid values -----
        recognition = (d["recognition"] or "").strip()

        if (recognition and recognition.lower() != "not provided"
                and recognition.lower() not in VALID_RECOGNITION):
            add(emp_id, "Invalid value",
                f"Recognition '{recognition}' is not Public or Private")

    # ----- Possible duplicates -----
    for ids in by_name.values():

        if len(ids) < 2:
            continue

        for emp_id in ids:
            others = [i for i in sorted(ids) if i != emp_id]
            same_birthday = [
                i for i in others
                if data[emp_id]["birthday"]
                and data[i]["birthday"] == data[emp_id]["birthday"]
            ]
            other_text = ", ".join(str(i) for i in others)

            if same_birthday:
                add(emp_id, "Possible duplicate",
                    f"Same name and birthday as ID {other_text} (likely duplicate)")
            else:
                add(emp_id, "Possible duplicate", f"Same name as ID {other_text}")

    return issues

def find_spelling_variants(data):
    """Preference values spelled or capitalised differently, e.g. 'pizza' and 'Pizza'."""
    found = []

    for label, key in (("Snack", "snack"), ("Color", "color"),
                       ("Recognition", "recognition")):
        groups = {}

        for d in data.values():
            raw = (d[key] or "").strip()

            if not raw or raw.lower() == "not provided":
                continue

            groups.setdefault(raw.lower(), Counter())[raw] += 1

        for variants in groups.values():
            if len(variants) > 1:
                found.append((label, dict(variants)))

    return found

def categorize_load_error(error):
    """Group a logged load-time error by what went wrong."""
    reason = error["Reason"].lower()

    if "duplicate id" in reason:
        return "Duplicate ID (row skipped)"
    if "missing or non-numeric id" in reason:
        return "Missing or invalid ID (row skipped)"
    if "invalid date" in reason:
        return "Invalid or missing date"
    if "included without preferences" in reason:
        return "Employee without a preference record"
    if "preference ignored" in reason:
        return "Preference with no matching employee"

    return "Other"

def build_quality_report(data, errors, today):
    """Collect every data quality statistic into one dictionary."""
    total = len(data)

    field_tests = [
        ("Name", lambda d: bool((d["name"] or "").strip())),
        ("Birthday", lambda d: d["birthday"] is not None),
        ("Joining date", lambda d: d["joining_date"] is not None),
        ("Color", lambda d: clean_pref(d["color"]) != "Not provided"),
        ("Snack", lambda d: clean_pref(d["snack"]) != "Not provided"),
        ("Recognition", lambda d: clean_pref(d["recognition"]) != "Not provided"),
    ]

    completeness = []

    for label, test in field_tests:
        filled = sum(1 for d in data.values() if test(d))
        completeness.append((label, filled, total - filled))

    filled_cells = sum(filled for _, filled, _ in completeness)
    completeness_pct = filled_cells / (total * len(field_tests)) * 100 if total else 0.0

    issues = find_record_issues(data, today)
    category_counts = Counter(cat for items in issues.values() for cat, _ in items)

    with_issues = len(issues)
    clean = total - with_issues
    clean_pct = clean / total * 100 if total else 0.0

    load_categories = Counter(categorize_load_error(e) for e in errors)

    return {
        "total": total,
        "completeness": completeness,
        "completeness_pct": completeness_pct,
        "issues": issues,
        "category_counts": category_counts,
        "clean": clean,
        "with_issues": with_issues,
        "clean_pct": clean_pct,
        "rating": quality_rating(clean_pct) if total else "No data",
        "variants": find_spelling_variants(data),
        "load_categories": load_categories,
        "load_total": len(errors),
    }

def data_quality_summary(data, errors):
    print("\n===== DATA QUALITY SUMMARY =====")

    if not data:
        print("No employees found.")
        return

    today = datetime.date.today()
    report = build_quality_report(data, errors, today)
    total = report["total"]

    # ----- Overall -----
    print("\n--- Overall ---")
    print(f"Employees checked:       {total}")
    print(f"Records with no issues:  {report['clean']} ({report['clean_pct']:.1f}%)")
    print(f"Records with issues:     {report['with_issues']}")
    print(f"Data completeness:       {report['completeness_pct']:.1f}%")
    print(f"Overall rating:          {report['rating']}")

    # ----- Completeness -----
    print("\n--- Completeness by Field ---")
    print(f"{'Field':<16}{'Filled':<9}{'Missing':<9}{'Complete':<10}Chart")
    print("-" * 62)

    for label, filled, missing in report["completeness"]:
        pct = filled / total * 100
        bar = "#" * round(pct / 5)
        print(f"{label:<16}{filled:<9}{missing:<9}{pct:>5.1f}%    {bar}")

    print("-" * 62)

    # ----- Issues by category -----
    print("\n--- Issues Found in the Current Data ---")

    issue_rows = []

    if not report["issues"]:
        print("No issues found.")
    else:
        for category, count in sorted(report["category_counts"].items(),
                                      key=lambda x: (-x[1], x[0])):
            print(f"  {category:<22}{count}")

        print("\nRecords needing attention (most issues first):")

        ranked = sorted(report["issues"].items(),
                        key=lambda item: (-len(item[1]), item[0]))

        show_limit = 15
        display_rows = [
            [emp_id, data[emp_id]["name"], "; ".join(msg for _, msg in items)]
            for emp_id, items in ranked[:show_limit]
        ]

        print_table(["ID", "Name", "Issues"], display_rows, [6, 20, 74])

        if len(ranked) > show_limit:
            print(f"... and {len(ranked) - show_limit} more. Export to see them all.")

        for emp_id in sorted(report["issues"]):
            for category, message in report["issues"][emp_id]:
                issue_rows.append([emp_id, data[emp_id]["name"], category, message])

    # ----- Spelling variants -----
    print("\n--- Inconsistent Spelling in Preferences ---")

    if report["variants"]:
        for label, variants in report["variants"]:
            text = ", ".join(f"'{v}' x{c}" for v, c in variants.items())
            print(f"  {label + ':':<14}{text}")

        print("These are counted together in reports, but tidying the CSV keeps it clean.")
    else:
        print("None found.")

    # ----- Load-time log -----
    print("\n--- Load-time Log (recorded when the program started) ---")

    if report["load_categories"]:
        for category, count in sorted(report["load_categories"].items(),
                                      key=lambda x: (-x[1], x[0])):
            print(f"  {category:<42}{count}")

        print(f"  {'Total':<42}{report['load_total']}")

        if any("row skipped" in c.lower() for c in report["load_categories"]):
            print("Skipped rows never reach the data above. Fix them in the CSV and restart.")
    else:
        print("No problems were logged.")

    offer_export(f"data_quality_{today.isoformat()}",
                 ["ID", "Name", "Category", "Issue"], issue_rows, "C00000")             


