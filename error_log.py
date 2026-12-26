import csv

# Other modules import this list. Only ever add to it; never reassign it.
data_errors = []


def log_error(source, line, emp_id, name, field, raw_value, reason):
    """Print a warning and record the problem in data_errors."""
    print(f"WARNING: {source} line {line} - Employee {emp_id or '?'} ({name or '?'}) - {field}: {reason}")
    data_errors.append({
        "Source": source,
        "Line": line,
        "ID": emp_id,
        "Name": name,
        "Field": field,
        "Raw Value": raw_value,
        "Reason": reason
    })


def save_error_log(path="data_errors.csv"):
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=["Source", "Line", "ID", "Name", "Field", "Raw Value", "Reason"]
        )
        writer.writeheader()
        writer.writerows(data_errors)

with open("data_errors.csv", "w", newline="") as file:
    writer = csv.DictWriter(
        file, fieldnames=["Source", "Line", "ID", "Name", "Field", "Raw Value", "Reason"]
    )
    writer.writeheader()
    writer.writerows(data_errors)

print(f"\n{len(data_errors)} data error(s) found. See data_errors.csv")        