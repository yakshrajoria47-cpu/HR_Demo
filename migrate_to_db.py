import database


def main():
    try:
        summary = database.migrate_from_csv()
    except (ValueError, SystemExit) as problem:
        print("Not copied:", problem)
        return 1

    print(f"Copied {summary['employees']} employee(s) into {database.DB_FILE}.")
    print(f"  Without a preference row: {summary['without_preferences']}")
    print(f"  Preference rows ignored (no matching employee): {summary['ignored_preferences']}")
    print(f"  Employees with an unreadable date (left empty): {summary['invalid_dates']}")
    print(f"  Problems logged while reading the CSVs: {summary['load_problems']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())