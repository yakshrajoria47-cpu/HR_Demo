import datetime
from collections import Counter
from helpers import month_name

def get_monthly_events(employees, month):

    events = []

    for emp_id, details in employees.items():

        # Check birthdays
        if details["birthday"] and details["birthday"].month == month:

            events.append({
                "ID": emp_id,
                "Name": details["name"],
                "Event": "Birthday",
                "Month": month_name(details["birthday"].month),
                "Color": details["color"],
                "Snack": details["snack"],
                "Recognition": details["recognition"]
            })

        # Check work anniversaries
        if details["joining_date"] and details["joining_date"].month == month:

            events.append({
                "ID": emp_id,
                "Name": details["name"],
                "Event": "Work Anniversary",
                "Month": month_name(details["joining_date"].month),
                "Color": details["color"],
                "Snack": details["snack"],
                "Recognition": details["recognition"]
            })
    return events

def build_event_rows(data, month, year):
    """Return a list of (day, event, service_note) for one month, sorted by day."""
    rows = []

    for event in get_monthly_events(data, month):
        d = data[event["ID"]]

        if event["Event"] == "Birthday":
            day = d["birthday"].day
            note = ""
        else:
            day = d["joining_date"].day
            years = year - d["joining_date"].year
            note = f"{years} year(s)" if years > 0 else "Joined this year"

        rows.append((day, event, note))

    rows.sort(key=lambda r: (r[0], r[1]["Name"].lower()))
    return rows

def next_occurrence(original, today):
    """Next date (today or later) that falls on the same month/day as `original`.
    Feb 29 dates are treated as Feb 28 in non-leap years."""
    for year in (today.year, today.year + 1):
        try:
            occurrence = original.replace(year=year)
        except ValueError:                      # Feb 29 in a non-leap year
            occurrence = datetime.date(year, 2, 28)

        if occurrence >= today:
            return occurrence

def get_upcoming_events(data, today, days):
    """Birthdays and work anniversaries from today up to `days` days ahead,
    sorted by date, then name."""
    last_day = today + datetime.timedelta(days=days)
    events = []

    for emp_id, details in data.items():

        for event_type, key in (("Birthday", "birthday"),
                                ("Work Anniversary", "joining_date")):

            original = details[key]

            if not original:
                continue

            occurrence = next_occurrence(original, today)

            if occurrence > last_day:
                continue

            years = occurrence.year - original.year

            # A "work anniversary" needs at least one completed year
            if event_type == "Work Anniversary" and years < 1:
                continue

            events.append({
                "ID": emp_id,
                "Name": details["name"],
                "Event": event_type,
                "Date": occurrence,
                "Days Away": (occurrence - today).days,
                "Years": years if event_type == "Work Anniversary" else None,
                "Color": details["color"],
                "Snack": details["snack"],
                "Recognition": details["recognition"]
            })

    events.sort(key=lambda e: (e["Date"], e["Name"].lower()))
    return events

def top_choices(data, key, limit=3):
    """Most common values for a preference field, ignoring blanks and 'Not provided'."""
    counter = Counter(
        d[key].strip().title()
        for d in data.values()
        if d[key] and d[key].strip() and d[key] != "Not provided"
    )
    return counter.most_common(limit)

def build_event_summary(data, year):
    """Collect yearly statistics from the merged employee data."""
    birthdays_by_month = [0] * 12
    anniversaries_by_month = [0] * 12
    missing_birthday = 0
    missing_joining = 0
    milestones = []

    for emp_id, details in data.items():

        birthday = details["birthday"]
        joined = details["joining_date"]

        if birthday:
            birthdays_by_month[birthday.month - 1] += 1
        else:
            missing_birthday += 1

        if joined:
            anniversaries_by_month[joined.month - 1] += 1

            years = year - joined.year

            # Milestones: every 5 completed years
            if years > 0 and years % 5 == 0:
                milestones.append({
                    "ID": emp_id,
                    "Name": details["name"],
                    "Years": years,
                    "Month": joined.month,
                    "Day": joined.day
                })
        else:
            missing_joining += 1

    totals = [b + a for b, a in zip(birthdays_by_month, anniversaries_by_month)]
    milestones.sort(key=lambda m: (m["Month"], m["Day"], m["Name"].lower()))

    busiest = [i + 1 for i, t in enumerate(totals) if t == max(totals)] if max(totals) > 0 else []
    quietest = [i + 1 for i, t in enumerate(totals) if t == min(totals)]

    return {
        "year": year,
        "total_employees": len(data),
        "birthdays_by_month": birthdays_by_month,
        "anniversaries_by_month": anniversaries_by_month,
        "totals_by_month": totals,
        "total_birthdays": sum(birthdays_by_month),
        "total_anniversaries": sum(anniversaries_by_month),
        "busiest": busiest,
        "quietest": quietest,
        "milestones": milestones,
        "missing_birthday": missing_birthday,
        "missing_joining": missing_joining,
        "top_snacks": top_choices(data, "snack"),
        "top_colors": top_choices(data, "color"),
        "top_recognition": top_choices(data, "recognition"),
    }



