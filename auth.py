import datetime
import hashlib
import hmac
import secrets
import sqlite3

from database import connect

ITERATIONS = 600_000      # slow on purpose, so guessing passwords is expensive

PLANS = {
    "basic": {"label": "Basic", "priority": False,
              "free_small_requests": 0, "discount_percent": 0},
    "standard": {"label": "Standard", "priority": True,
                 "free_small_requests": 0, "discount_percent": 10},
    "advanced": {"label": "Advanced", "priority": True,
                 "free_small_requests": 1, "discount_percent": 20},
}
SIZES = ("small", "large")


# ---------- Passwords ----------
def _derive(password, salt_hex, iterations):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                               bytes.fromhex(salt_hex), iterations).hex()


def hash_password(password):
    salt = secrets.token_hex(16)
    return f"pbkdf2_sha256${ITERATIONS}${salt}${_derive(password, salt, ITERATIONS)}"


def verify_password(password, stored):
    try:
        scheme, iterations, salt, digest = stored.split("$")
        iterations = int(iterations)
    except ValueError:
        return False

    if scheme != "pbkdf2_sha256":
        return False

    return hmac.compare_digest(_derive(password, salt, iterations), digest)


def check_password(password):
    if len(password) < 10:
        return "The password must be at least 10 characters."
    if len(password) > 128:
        return "The password must be 128 characters or fewer."
    return None


def normalise_email(email):
    return (email or "").strip().lower()


def check_email(email):
    name, _, domain = email.partition("@")

    if (not name or "." not in domain or " " in email or email.count("@") != 1
            or domain.endswith(".") or domain.startswith(".") or len(email) > 254):
        return "Please enter a valid email address."
    return None


# ---------- Accounts ----------
def create_account(company_name, email, password, plan="basic", path=None):
    """Create a company and its first user together. Returns their ids."""
    company_name = (company_name or "").strip()
    email = normalise_email(email)

    if not company_name or len(company_name) > 80:
        raise ValueError("Company name must be 1 to 80 characters.")
    if plan not in PLANS:
        raise ValueError(f"Unknown plan: {plan}")

    problem = check_email(email) or check_password(password)

    if problem:
        raise ValueError(problem)

    now = datetime.datetime.now().isoformat(timespec="seconds")

    try:
        with connect(path) as conn:       # one step: both rows are saved, or neither
            company_id = conn.execute(
                "INSERT INTO companies (name, plan) VALUES (?, ?)",
                (company_name, plan)).lastrowid
            user_id = conn.execute(
                "INSERT INTO users (company_id, email, password_hash, created_at) "
                "VALUES (?, ?, ?, ?)",
                (company_id, email, hash_password(password), now)).lastrowid
    except sqlite3.IntegrityError as error:
        raise ValueError("An account with this email already exists.") from error

    return {"company_id": company_id, "user_id": user_id}


def authenticate(email, password, path=None):
    """Returns the user's details, or None. The same answer for 'no such user'
    and 'wrong password', so nobody can discover which emails exist."""
    email = normalise_email(email)

    with connect(path) as conn:
        row = conn.execute(
            "SELECT u.id AS user_id, u.company_id, u.email, u.password_hash, "
            "c.name AS company_name, c.plan "
            "FROM users u JOIN companies c ON c.id = u.company_id "
            "WHERE u.email = ?", (email,)).fetchone()

    if row is None:
        hash_password(password)           # spend the same time as a real check
        return None

    if not verify_password(password, row["password_hash"]):
        return None

    return {"user_id": row["user_id"], "company_id": row["company_id"],
            "email": row["email"], "company_name": row["company_name"],
            "plan": row["plan"]}


def get_plan(company_id, path=None):
    with connect(path) as conn:
        row = conn.execute("SELECT plan FROM companies WHERE id = ?",
                           (company_id,)).fetchone()

    if row is None:
        raise ValueError("Company not found.")
    return row["plan"]


def set_plan(company_id, plan, path=None):
    if plan not in PLANS:
        raise ValueError(f"Unknown plan: {plan}")

    with connect(path) as conn:
        cursor = conn.execute("UPDATE companies SET plan = ? WHERE id = ?",
                              (plan, company_id))

        if cursor.rowcount == 0:
            raise ValueError("Company not found.")


# ---------- Change requests ----------
def free_requests_left(company_id, now, path=None):
    """Free small requests still available this calendar month."""
    allowance = PLANS[get_plan(company_id, path)]["free_small_requests"]

    with connect(path) as conn:
        used = conn.execute(
            "SELECT COUNT(*) FROM change_requests WHERE company_id = ? "
            "AND billing = 'free' AND substr(created_at, 1, 7) = ?",
            (company_id, now.strftime("%Y-%m"))).fetchone()[0]

    return max(0, allowance - used)


def request_terms(company_id, size, now, path=None):
    """What would a request of this size get right now?"""
    if size not in SIZES:
        raise ValueError("Size must be small or large.")

    rules = PLANS[get_plan(company_id, path)]
    free_left = free_requests_left(company_id, now, path)
    free = size == "small" and free_left > 0

    return {"billing": "free" if free else "paid",
            "discount_percent": 0 if free else rules["discount_percent"],
            "priority": rules["priority"],
            "free_left": free_left}


def submit_request(company_id, user_id, subject, details, size, now, path=None):
    subject, details = (subject or "").strip(), (details or "").strip()

    if not 3 <= len(subject) <= 100:
        raise ValueError("The subject must be 3 to 100 characters.")
    if not 10 <= len(details) <= 4000:
        raise ValueError("Please describe the change in 10 to 4000 characters.")

    terms = request_terms(company_id, size, now, path)

    with connect(path) as conn:
        request_id = conn.execute(
            "INSERT INTO change_requests (company_id, user_id, subject, details, "
            "size, billing, discount_percent, priority, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (company_id, user_id, subject, details, size, terms["billing"],
             terms["discount_percent"], int(terms["priority"]),
             now.isoformat(timespec="seconds"))).lastrowid

    return {"id": request_id, **terms}


def list_requests(company_id, path=None):
    with connect(path) as conn:
        rows = conn.execute("SELECT * FROM change_requests WHERE company_id = ? "
                            "ORDER BY id DESC", (company_id,)).fetchall()

    return [dict(r) for r in rows]

# ---------- Login with lockout ----------
MAX_FAILURES = 5
LOCK_MINUTES = 15
SMALL_PRICE = 1500                 # rupees, before any plan discount
STATUSES = ("open", "quoted", "paid", "done", "declined")


def login(email, password, now, path=None):
    """Returns (user, None) or (None, message). Five wrong tries lock that email for
    15 minutes, even for the correct password. Unknown emails are counted too, so
    nobody can tell which emails have accounts."""
    email = normalise_email(email)[:254]
    since = (now - datetime.timedelta(minutes=LOCK_MINUTES)).isoformat(timespec="seconds")

    with connect(path) as conn:
        recent = conn.execute(
            "SELECT COUNT(*) FROM login_failures WHERE email = ? AND attempted_at >= ?",
            (email, since)).fetchone()[0]

    if recent >= MAX_FAILURES:
        return None, f"Too many failed attempts. Try again in {LOCK_MINUTES} minutes."

    user = authenticate(email, password, path)

    with connect(path) as conn:
        if user is None:
            conn.execute("INSERT INTO login_failures (email, attempted_at) VALUES (?, ?)",
                         (email, now.isoformat(timespec="seconds")))
            conn.execute("DELETE FROM login_failures WHERE attempted_at < ?",
                         ((now - datetime.timedelta(days=1)).isoformat(timespec="seconds"),))
            return None, "Incorrect email or password."

        conn.execute("DELETE FROM login_failures WHERE email = ?", (email,))

    return user, None


# ---------- Admin helpers ----------
def create_user(company_id, email, password, path=None):
    email = normalise_email(email)
    problem = check_email(email) or check_password(password)

    if problem:
        raise ValueError(problem)

    try:
        with connect(path) as conn:
            return conn.execute(
                "INSERT INTO users (company_id, email, password_hash, created_at) "
                "VALUES (?, ?, ?, ?)",
                (company_id, email, hash_password(password),
                 datetime.datetime.now().isoformat(timespec="seconds"))).lastrowid
    except sqlite3.IntegrityError as error:
        raise ValueError("That email already has an account, or the company "
                         "does not exist.") from error


def list_companies(path=None):
    with connect(path) as conn:
        rows = conn.execute(
            "SELECT c.id, c.name, c.plan, "
            "(SELECT COUNT(*) FROM employees e WHERE e.company_id = c.id) AS employees, "
            "(SELECT COUNT(*) FROM users u WHERE u.company_id = c.id) AS users "
            "FROM companies c ORDER BY c.id").fetchall()

    return [dict(r) for r in rows]


def list_all_requests(status=None, path=None):
    """For you, the owner: priority requests first, then oldest first."""
    sql = ("SELECT r.*, c.name AS company_name, c.plan FROM change_requests r "
           "JOIN companies c ON c.id = r.company_id")
    args = ()

    if status:
        sql += " WHERE r.status = ?"
        args = (status,)

    with connect(path) as conn:
        rows = conn.execute(sql + " ORDER BY r.priority DESC, r.id", args).fetchall()

    return [dict(r) for r in rows]


def set_request_status(request_id, status, path=None):
    if status not in STATUSES:
        raise ValueError("Status must be one of: " + ", ".join(STATUSES))

    with connect(path) as conn:
        cursor = conn.execute("UPDATE change_requests SET status = ? WHERE id = ?",
                              (status, request_id))

        if cursor.rowcount == 0:
            raise ValueError("Request not found.")


def set_request_size(request_id, size, path=None):
    """Change a request's size. A free small request that turns out to be large
    becomes paid (with the plan's discount) and gives the free allowance back."""
    if size not in SIZES:
        raise ValueError("Size must be small or large.")

    with connect(path) as conn:
        row = conn.execute("SELECT company_id, billing FROM change_requests WHERE id = ?",
                           (request_id,)).fetchone()

        if row is None:
            raise ValueError("Request not found.")

        if size == "large" and row["billing"] == "free":
            plan = conn.execute("SELECT plan FROM companies WHERE id = ?",
                                (row["company_id"],)).fetchone()["plan"]
            conn.execute("UPDATE change_requests SET size = ?, billing = 'paid', "
                         "discount_percent = ? WHERE id = ?",
                         (size, PLANS[plan]["discount_percent"], request_id))
        else:
            conn.execute("UPDATE change_requests SET size = ? WHERE id = ?",
                         (size, request_id))

# ---------- Deleting a company ----------
def company_summary(company_id, path=None):
    """Name and counts for one company, or None if it doesn't exist."""
    with connect(path) as conn:
        row = conn.execute(
            "SELECT c.id, c.name, c.plan, "
            "(SELECT COUNT(*) FROM employees e WHERE e.company_id = c.id) AS employees, "
            "(SELECT COUNT(*) FROM users u WHERE u.company_id = c.id) AS users, "
            "(SELECT COUNT(*) FROM change_requests r WHERE r.company_id = c.id) AS requests "
            "FROM companies c WHERE c.id = ?", (company_id,)).fetchone()

    return dict(row) if row else None


def delete_company(company_id, path=None):
    """Permanently delete a company and everything it owns, in one step:
    either all of it is removed or none. Other companies are never touched."""
    with connect(path) as conn:
        if conn.execute("SELECT 1 FROM companies WHERE id = ?",
                        (company_id,)).fetchone() is None:
            raise ValueError("Company not found.")

        # Rows that point at the company go first, the company last
        conn.execute("DELETE FROM login_failures WHERE email IN "
                     "(SELECT email FROM users WHERE company_id = ?)", (company_id,))
        conn.execute("DELETE FROM change_requests WHERE company_id = ?", (company_id,))
        conn.execute("DELETE FROM documents WHERE company_id = ?", (company_id,))
        conn.execute("DELETE FROM digest_settings WHERE company_id = ?", (company_id,))        
        conn.execute("DELETE FROM employees WHERE company_id = ?", (company_id,))
        conn.execute("DELETE FROM users WHERE company_id = ?", (company_id,))
        conn.execute("DELETE FROM companies WHERE id = ?", (company_id,))          

def generate_temp_password():
    return secrets.token_urlsafe(12)          # 16 characters


def reset_password(email, new_password, path=None):
    """Replace a user's password and clear any lockout."""
    email = normalise_email(email)
    problem = check_password(new_password)

    if problem:
        raise ValueError(problem)

    with connect(path) as conn:
        cursor = conn.execute("UPDATE users SET password_hash = ? WHERE email = ?",
                              (hash_password(new_password), email))

        if cursor.rowcount == 0:
            raise ValueError("No user with that email.")

        conn.execute("DELETE FROM login_failures WHERE email = ?", (email,))          