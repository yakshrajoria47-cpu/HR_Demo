import unicodedata
import calendar
import datetime
from error_log import log_error

def get(row, column):
    """Safely read a cell as a stripped string (handles missing/short rows)."""
    return (row.get(column) or "").strip()

def parse_id(raw_value):
    """Return an int ID, or None if missing/invalid."""
    try:
        return int(raw_value)
    except (ValueError, TypeError):
        return None


def parse_date(raw_value, source, line, emp_id, name, field):
    """Return a date object, or None if missing/invalid."""
    try:
        return datetime.datetime.strptime(raw_value, "%Y-%m-%d").date()

    except (ValueError, TypeError):
        log_error(
            source, line, emp_id, name, field, raw_value,
            f"Invalid date: {raw_value!r}. Expected YYYY-MM-DD"
        )
        return None   

def month_name(month):
    if month is None:
        return "Not provided"

    return calendar.month_name[month]     


def parse_month_input(text):
    """Accept '5', 'may' or 'May'. Return month number 1-12, or None."""
    text = text.strip().lower()

    if not text:
        return None

    if text.isdigit():
        month = int(text)
        return month if 1 <= month <= 12 else None

    for i in range(1, 13):
        if text in (calendar.month_name[i].lower(),
                    calendar.month_abbr[i].lower()):
            return i

    return None


def parse_month_list(text):
    """Parse '1,3', 'jan-mar', 'nov-feb', 'all' etc.
    Returns (months, invalid_parts). months keeps the order entered, no duplicates."""
    text = text.strip().lower()

    if text == "all":
        return list(range(1, 13)), []

    months = []
    invalid = []

    for part in text.split(","):
        part = part.strip()

        if not part:
            continue

        if "-" in part:
            start_text, _, end_text = part.partition("-")
            start = parse_month_input(start_text)
            end = parse_month_input(end_text)

            if start is None or end is None:
                invalid.append(part)
                continue

            m = start
            while True:
                if m not in months:
                    months.append(m)
                if m == end:
                    break
                m = m % 12 + 1          # wraps December -> January

        else:
            m = parse_month_input(part)

            if m is None:
                invalid.append(part)
            elif m not in months:
                months.append(m)

    return months, invalid



def clean_pref(value):
    """Tidy a preference value for display and counting.
    Blank or 'Not provided' becomes 'Not provided'; 'pizza' and 'PIZZA' become 'Pizza'."""
    value = (value or "").strip()

    if not value or value.lower() == "not provided":
        return "Not provided"

    return value.title()

def years_between(start, end):
    """Completed years from start to end."""
    return end.year - start.year - ((end.month, end.day) < (start.month, start.day))



def days_away_label(days):
    if days == 0:
        return "Today"
    if days == 1:
        return "Tomorrow"
    return f"In {days} days"

def date_in_year(original, year):
    """Same month/day in another year. Feb 29 becomes Feb 28 in non-leap years."""
    try:
        return original.replace(year=year)
    except ValueError:
        return datetime.date(year, 2, 28)


def print_table(headers, rows, widths):
    """Print rows as an aligned text table. Long values are trimmed to fit."""
    print("".join(f"{h:<{w}}" for h, w in zip(headers, widths)))
    print("-" * sum(widths))

    for row in rows:
        print("".join(f"{str(v)[:w - 2]:<{w}}" for v, w in zip(row, widths)))

    print("-" * sum(widths))

# ---------- Validated input ----------
CANCEL_WORD = "cancel"


class InputCancelled(Exception):
    """Raised when the user types 'cancel' at any prompt."""


def _read(prompt):
    text = input(prompt).strip()

    if text.lower() == CANCEL_WORD:
        raise InputCancelled

    return text


def ask_text(prompt, allow_blank=False, max_length=None, validator=None):
    """Ask until the text is acceptable. `validator(text)` returns an error
    message, or None when the text is fine."""
    while True:
        text = _read(prompt)

        if not text:
            if allow_blank:
                return ""
            print("This cannot be empty. (Type 'cancel' to go back.)")
            continue

        if max_length and len(text) > max_length:
            print(f"Please keep it to {max_length} characters or fewer.")
            continue

        if validator:
            problem = validator(text)

            if problem:
                print(problem)
                continue

        return text


def ask_int(prompt, minimum=None, maximum=None):
    while True:
        text = _read(prompt)

        try:
            if "_" in text:                 # int("1_0") would quietly give 10
                raise ValueError
            number = int(text)
        except ValueError:
            print("Please enter a whole number. (Type 'cancel' to go back.)")
            continue

        if minimum is not None and number < minimum:
            print(f"The number must be at least {minimum}.")
            continue

        if maximum is not None and number > maximum:
            print(f"The number must be at most {maximum}.")
            continue

        return number


def ask_date(prompt, earliest=None, latest=None):
    """Ask for a date in strict YYYY-MM-DD form. Returns a date object."""
    while True:
        text = _read(prompt)

        try:
            value = datetime.datetime.strptime(text, "%Y-%m-%d").date()

            if value.isoformat() != text:   # rejects '2000-5-7'
                raise ValueError
        except ValueError:
            print("Invalid date. Use YYYY-MM-DD, for example 1995-03-27.")
            continue

        if earliest and value < earliest:
            print(f"The date cannot be before {earliest.isoformat()}.")
            continue

        if latest and value > latest:
            print(f"The date cannot be after {latest.isoformat()}.")
            continue

        return value


def ask_yes_no(prompt, default=None):
    """Returns True for yes and False for no. A blank answer uses `default`."""
    while True:
        text = _read(prompt).lower()

        if text in ("y", "yes"):
            return True

        if text in ("n", "no"):
            return False

        if not text and default is not None:
            return default

        print("Please answer yes or no.")


def ask_choice(prompt, choices):
    """Ask until the answer matches one of `choices` (ignoring case).
    Returns the choice exactly as written in `choices`."""
    lookup = {choice.lower(): choice for choice in choices}

    while True:
        text = _read(prompt).lower()

        if text in lookup:
            return lookup[text]

        print("Please choose one of: " + ", ".join(choices) + ".")


def validate_name(text):
    """Return an error message, or None if the name is acceptable."""
    if len(text) < 2:
        return "The name must be at least 2 characters."

    if len(text) > 50:
        return "The name must be 50 characters or fewer."

    def allowed(char):
        # letters in any language, plus the marks used in scripts like Devanagari
        return (char.isalpha()
                or unicodedata.category(char).startswith("M")
                or char in " -'.")

    if not all(allowed(c) for c in text):
        return "The name can only contain letters, spaces, hyphens, apostrophes and full stops."

    if not any(c.isalpha() for c in text):
        return "The name must contain letters."

    return None    

def has_employees(data):
    """True if there is data to report on. Otherwise print why and return False."""
    if data:
        return True

    print("No employees are loaded, so there is nothing to show. "
          "Use 'Add New Employee' or check employee.csv.")
    return False

MAX_ID_RANGE = 500


def parse_id_list(text):
    """'101, 105, 110-115' -> ([101, 105, 110, ...], invalid_parts). No duplicates."""
    ids, invalid = [], []

    for part in text.replace(";", ",").split(","):
        part = part.strip()

        if not part:
            continue

        try:
            if "_" in part:
                raise ValueError

            if "-" in part:
                start_text, _, end_text = part.partition("-")
                start, end = int(start_text), int(end_text)

                if start < 1 or start > end or end - start >= MAX_ID_RANGE:
                    raise ValueError

                numbers = range(start, end + 1)
            else:
                number = int(part)

                if number < 1:
                    raise ValueError

                numbers = [number]
        except ValueError:
            invalid.append(part)
            continue

        for number in numbers:
            if number not in ids:
                ids.append(number)

    return ids, invalid