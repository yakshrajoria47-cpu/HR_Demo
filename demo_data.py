import datetime
import random

import auth
import database
from helpers import date_in_year

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "demo-password-123"       # public on purpose: the data is fake
DEMO_COMPANY = "Demo Company (fake data)"
DEMO_COUNT = 30

FIRST = ["Aarav", "Diya", "Kabir", "Meera", "Ishaan", "Ananya",
         "Rohan", "Sana", "Vihaan", "Tara", "Arjun", "Nisha"]
LAST = ["Sharma", "Verma", "Iyer", "Nair", "Gupta",
        "Khan", "Reddy", "Das", "Mehta", "Joshi"]
COLORS = ["Blue", "Red", "Green", "Black", "Yellow", "Purple", "White", "Orange"]
SNACKS = ["Pizza", "Cake", "Samosa", "Fruit", "Chocolate", "Cookies", "Chips", "Burger"]


def build_employees(today, count=DEMO_COUNT, seed=7):
    """Fake employees. The first 12 have a birthday or anniversary in the next
    20 days, so the demo always has something to show."""
    rng = random.Random(seed)
    names = rng.sample([f"{f} {l}" for f in FIRST for l in LAST], count)
    employees = []

    for i, name in enumerate(names):
        birth_year = rng.randint(1975, 1999)
        join_year = rng.randint(max(birth_year + 20, today.year - 12), today.year - 1)

        if i < 8:
            birthday = date_in_year(today + datetime.timedelta(days=rng.randint(0, 20)),
                                    birth_year)
        else:
            birthday = datetime.date(birth_year, rng.randint(1, 12), rng.randint(1, 28))

        if 4 <= i < 12:
            joining = date_in_year(today + datetime.timedelta(days=rng.randint(0, 20)),
                                   join_year)
        else:
            joining = datetime.date(join_year, rng.randint(1, 12), rng.randint(1, 28))

        employees.append({
            "id": i + 1, "name": name, "birthday": birthday, "joining_date": joining,
            "color": COLORS[i % len(COLORS)], "snack": SNACKS[(i * 3) % len(SNACKS)],
            "recognition": "Public" if i % 3 else "Private",
        })

    return employees


def ensure_demo(path=None, today=None):
    """Create the demo company and login if missing, and rebuild its fake
    employees for today. Only the demo company is touched. Returns its id."""
    today = today or datetime.date.today()
    database.init_db(path)

    with database.connect(path) as conn:
        row = conn.execute("SELECT company_id FROM users WHERE email = ?",
                           (DEMO_EMAIL,)).fetchone()

    if row is None:
        company_id = auth.create_account(DEMO_COMPANY, DEMO_EMAIL, DEMO_PASSWORD,
                                         "advanced", path)["company_id"]
    else:
        company_id = row["company_id"]

    with database.connect(path) as conn:
        conn.execute("DELETE FROM employees WHERE company_id = ?", (company_id,))

    database.add_employees(build_employees(today), company_id, path)
    return company_id