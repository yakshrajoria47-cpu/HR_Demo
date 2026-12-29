import datetime
import sqlite3

import pytest

import auth
import database as db

NOW = datetime.datetime(2026, 12, 26, 10, 0)
PASSWORD = "a-long-password"


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    monkeypatch.setattr(auth, "ITERATIONS", 1000)


@pytest.fixture
def path(tmp_path):
    p = str(tmp_path / "test.db")
    db.init_db(p)
    return p


def account(path, name="Acme", email="hr@acme.com", plan="basic"):
    return auth.create_account(name, email, PASSWORD, plan, path)


def ask(path, ids, size="small", subject="Add a field",
        details="Please add a department column.", now=NOW):
    return auth.submit_request(ids["company_id"], ids["user_id"], subject, details,
                               size, now, path)


# ---------- Passwords ----------
def test_hash_and_verify():
    stored = auth.hash_password(PASSWORD)

    assert auth.verify_password(PASSWORD, stored)
    assert not auth.verify_password("wrong-password", stored)
    assert PASSWORD not in stored


def test_same_password_gives_different_hashes():
    assert auth.hash_password(PASSWORD) != auth.hash_password(PASSWORD)


@pytest.mark.parametrize("stored", ["", "garbage", "md5$1$ab$cd", "pbkdf2_sha256$x$ab$cd"])
def test_malformed_hash_never_verifies(stored):
    assert auth.verify_password(PASSWORD, stored) is False


# ---------- Accounts and login ----------
def test_create_account_and_login(path):
    ids = account(path)
    user = auth.authenticate("hr@acme.com", PASSWORD, path)

    assert user["company_id"] == ids["company_id"]
    assert user["company_name"] == "Acme"
    assert user["plan"] == "basic"


def test_login_is_case_insensitive_for_email(path):
    account(path)

    assert auth.authenticate("  HR@Acme.COM ", PASSWORD, path) is not None


def test_wrong_password_and_unknown_email_look_the_same(path):
    account(path)

    assert auth.authenticate("hr@acme.com", "wrong-password", path) is None
    assert auth.authenticate("nobody@acme.com", PASSWORD, path) is None


def test_duplicate_email_is_refused_and_leaves_no_company(path):
    account(path)

    with pytest.raises(ValueError, match="already exists"):
        account(path, name="Other Co")

    with db.connect(path) as conn:
        names = [r["name"] for r in conn.execute("SELECT name FROM companies")]

    assert "Other Co" not in names


@pytest.mark.parametrize("email, password", [
    ("not-an-email", PASSWORD), ("a@b", PASSWORD), ("a b@c.com", PASSWORD),
    ("a@c.com", "short"), ("a@c.com", "x" * 129),
])
def test_bad_email_or_password_is_refused(path, email, password):
    with pytest.raises(ValueError):
        auth.create_account("Acme", email, password, "basic", path)


def test_bad_company_name_or_plan_is_refused(path):
    with pytest.raises(ValueError):
        auth.create_account("  ", "a@c.com", PASSWORD, "basic", path)

    with pytest.raises(ValueError):
        auth.create_account("Acme", "a@c.com", PASSWORD, "platinum", path)


def test_each_account_gets_its_own_company(path):
    a = account(path, "Acme", "a@acme.com")
    b = account(path, "Beta", "b@beta.com")

    assert a["company_id"] != b["company_id"]
    assert auth.authenticate("b@beta.com", PASSWORD, path)["company_name"] == "Beta"


def test_set_plan(path):
    ids = account(path)
    auth.set_plan(ids["company_id"], "advanced", path)

    assert auth.authenticate("hr@acme.com", PASSWORD, path)["plan"] == "advanced"

    with pytest.raises(ValueError):
        auth.set_plan(ids["company_id"], "platinum", path)

    with pytest.raises(ValueError):
        auth.set_plan(999, "basic", path)


# ---------- Change requests: the three plans ----------
def test_basic_requests_are_paid_with_no_discount_and_normal_priority(path):
    r = ask(path, account(path, plan="basic"))

    assert (r["billing"], r["discount_percent"], r["priority"]) == ("paid", 0, False)


def test_standard_requests_are_paid_with_10_percent_and_priority(path):
    r = ask(path, account(path, plan="standard"))

    assert (r["billing"], r["discount_percent"], r["priority"]) == ("paid", 10, True)


def test_advanced_has_one_free_small_request_then_20_percent(path):
    ids = account(path, plan="advanced")

    first, second = ask(path, ids), ask(path, ids)

    assert (first["billing"], first["discount_percent"]) == ("free", 0)
    assert (second["billing"], second["discount_percent"]) == ("paid", 20)
    assert second["priority"] is True


def test_large_requests_are_always_paid_and_keep_the_free_one(path):
    ids = account(path, plan="advanced")

    large = ask(path, ids, size="large")
    small = ask(path, ids, size="small")

    assert (large["billing"], large["discount_percent"]) == ("paid", 20)
    assert small["billing"] == "free"            # the large one didn't use it up


def test_free_request_resets_next_month(path):
    ids = account(path, plan="advanced")
    ask(path, ids)

    assert auth.free_requests_left(ids["company_id"], NOW, path) == 0

    later = datetime.datetime(2027, 1, 2, 9, 0)

    assert auth.free_requests_left(ids["company_id"], later, path) == 1
    assert ask(path, ids, now=later)["billing"] == "free"


def test_companies_do_not_share_allowances_or_requests(path):
    a = account(path, "Acme", "a@acme.com", "advanced")
    b = account(path, "Beta", "b@beta.com", "advanced")

    ask(path, a)

    assert auth.free_requests_left(b["company_id"], NOW, path) == 1
    assert auth.list_requests(b["company_id"], path) == []
    assert len(auth.list_requests(a["company_id"], path)) == 1


def test_terms_are_recorded_so_a_later_plan_change_does_not_alter_them(path):
    ids = account(path, plan="standard")
    ask(path, ids)
    auth.set_plan(ids["company_id"], "basic", path)

    saved = auth.list_requests(ids["company_id"], path)[0]

    assert (saved["discount_percent"], saved["priority"]) == (10, 1)


@pytest.mark.parametrize("subject, details, size", [
    ("ab", "A long enough description.", "small"),
    ("Add a field", "too short", "small"),
    ("x" * 101, "A long enough description.", "small"),
    ("Add a field", "x" * 4001, "small"),
    ("Add a field", "A long enough description.", "huge"),
])
def test_request_input_is_validated(path, subject, details, size):
    ids = account(path, plan="advanced")

    with pytest.raises(ValueError):
        ask(path, ids, size, subject, details)


def test_list_requests_newest_first(path):
    ids = account(path, plan="standard")
    ask(path, ids, subject="First change")
    ask(path, ids, subject="Second change")

    assert [r["subject"] for r in auth.list_requests(ids["company_id"], path)] == \
        ["Second change", "First change"]


# ---------- Existing database upgrade ----------
def test_old_database_gets_the_plan_column(tmp_path):
    old = str(tmp_path / "old.db")
    conn = sqlite3.connect(old)
    conn.executescript("CREATE TABLE companies (id INTEGER PRIMARY KEY, name TEXT NOT NULL);"
                       "INSERT INTO companies (id, name) VALUES (1, 'Old Co');")
    conn.commit()
    conn.close()

    db.init_db(old)

    assert auth.get_plan(1, old) == "basic"

# ---------- Login with lockout ----------
def test_login_messages(path):
    account(path)

    user, problem = auth.login("hr@acme.com", PASSWORD, NOW, path)
    assert user is not None and problem is None

    user, problem = auth.login("hr@acme.com", "wrong-password", NOW, path)
    assert user is None and "Incorrect" in problem


def test_five_failures_lock_even_the_right_password(path):
    account(path)

    for _ in range(5):
        auth.login("hr@acme.com", "wrong-password", NOW, path)

    user, problem = auth.login("hr@acme.com", PASSWORD, NOW, path)

    assert user is None and "Too many" in problem


def test_lock_expires_after_fifteen_minutes(path):
    account(path)

    for _ in range(5):
        auth.login("hr@acme.com", "wrong-password", NOW, path)

    later = NOW + datetime.timedelta(minutes=16)

    assert auth.login("hr@acme.com", PASSWORD, later, path)[0] is not None


def test_success_clears_the_failure_count(path):
    account(path)

    for _ in range(4):
        auth.login("hr@acme.com", "wrong-password", NOW, path)

    assert auth.login("hr@acme.com", PASSWORD, NOW, path)[0] is not None

    for _ in range(4):
        auth.login("hr@acme.com", "wrong-password", NOW, path)

    assert auth.login("hr@acme.com", PASSWORD, NOW, path)[0] is not None


def test_unknown_emails_are_locked_the_same_way(path):
    for _ in range(5):
        auth.login("ghost@x.com", PASSWORD, NOW, path)

    assert "Too many" in auth.login("ghost@x.com", PASSWORD, NOW, path)[1]


# ---------- Admin helpers ----------
def test_create_user_for_an_existing_company(path):
    ids = account(path)
    auth.create_user(ids["company_id"], "second@acme.com", PASSWORD, path)

    assert auth.authenticate("second@acme.com", PASSWORD, path)["company_id"] == ids["company_id"]

    with pytest.raises(ValueError):
        auth.create_user(999, "x@acme.com", PASSWORD, path)

    with pytest.raises(ValueError):
        auth.create_user(ids["company_id"], "hr@acme.com", PASSWORD, path)


def test_resizing_a_free_request_to_large_makes_it_paid(path):
    ids = account(path, plan="advanced")
    sent = ask(path, ids)

    auth.set_request_size(sent["id"], "large", path)
    saved = auth.list_requests(ids["company_id"], path)[0]

    assert (saved["size"], saved["billing"], saved["discount_percent"]) == ("large", "paid", 20)
    assert auth.free_requests_left(ids["company_id"], NOW, path) == 1


def test_request_status_and_owner_list(path):
    a = account(path, "Acme", "a@acme.com", "basic")
    b = account(path, "Beta", "b@beta.com", "advanced")
    ask(path, a, subject="Basic ask")
    ask(path, b, subject="Advanced ask")

    first = auth.list_all_requests(path=path)

    assert [r["subject"] for r in first] == ["Advanced ask", "Basic ask"]   # priority first

    auth.set_request_status(first[0]["id"], "done", path)

    assert [r["subject"] for r in auth.list_all_requests("open", path)] == ["Basic ask"]

    with pytest.raises(ValueError):
        auth.set_request_status(first[0]["id"], "maybe", path)

    with pytest.raises(ValueError):
        auth.set_request_status(999, "done", path)

    with pytest.raises(ValueError):
        auth.set_request_size(999, "large", path)


def test_employees_stay_inside_their_company(path):
    a = account(path, "Acme", "a@acme.com")
    b = account(path, "Beta", "b@beta.com")
    emp = {"id": 1, "name": "Sam Lee", "birthday": datetime.date(1990, 5, 17),
           "joining_date": datetime.date(2015, 3, 1), "color": "Blue",
           "snack": "Pizza", "recognition": "Public"}

    db.add_employee(emp, a["company_id"], path)

    assert db.load_all(b["company_id"], path)[2] == {}

    with pytest.raises(ValueError):
        db.delete_employee(1, b["company_id"], path)       # B can't delete A's employee

    assert 1 in db.load_all(a["company_id"], path)[2]  

# ---------- Deleting a company ----------
EMP = {"id": 1, "name": "Sam Lee", "birthday": datetime.date(1990, 5, 17),
       "joining_date": datetime.date(2015, 3, 1), "color": "Blue",
       "snack": "Pizza", "recognition": "Public"}


def test_company_summary_counts(path):
    ids = account(path, plan="advanced")
    db.add_employee(EMP, ids["company_id"], path)
    ask(path, ids)

    info = auth.company_summary(ids["company_id"], path)

    assert (info["employees"], info["users"], info["requests"]) == (1, 1, 1)
    assert auth.company_summary(999, path) is None


def test_delete_company_removes_everything_it_owns(path):
    ids = account(path, "Acme", "a@acme.com", "advanced")
    db.add_employee(EMP, ids["company_id"], path)
    ask(path, ids)
    auth.login("a@acme.com", "wrong-password", NOW, path)

    auth.delete_company(ids["company_id"], path)

    assert auth.company_summary(ids["company_id"], path) is None
    assert auth.authenticate("a@acme.com", PASSWORD, path) is None
    assert db.load_all(ids["company_id"], path)[2] == {}
    assert auth.list_requests(ids["company_id"], path) == []

    with db.connect(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM login_failures").fetchone()[0] == 0


def test_delete_company_leaves_other_companies_untouched(path):
    a = account(path, "Acme", "a@acme.com", "advanced")
    b = account(path, "Beta", "b@beta.com", "advanced")
    db.add_employee(EMP, a["company_id"], path)
    db.add_employee(EMP, b["company_id"], path)
    ask(path, b)

    auth.delete_company(a["company_id"], path)

    assert auth.authenticate("b@beta.com", PASSWORD, path) is not None
    assert 1 in db.load_all(b["company_id"], path)[2]
    assert len(auth.list_requests(b["company_id"], path)) == 1


def test_delete_unknown_company_fails(path):
    with pytest.raises(ValueError):
        auth.delete_company(999, path)    

def test_reset_password_replaces_it_and_clears_lockout(path):
    account(path)

    for _ in range(5):
        auth.login("hr@acme.com", "wrong-password", NOW, path)

    temp = auth.generate_temp_password()
    auth.reset_password("HR@acme.com", temp, path)

    assert auth.authenticate("hr@acme.com", PASSWORD, path) is None
    assert auth.login("hr@acme.com", temp, NOW, path)[0] is not None


def test_reset_rejects_unknown_user_and_weak_password(path):
    account(path)

    with pytest.raises(ValueError):
        auth.reset_password("nobody@x.com", "a-long-password", path)

    with pytest.raises(ValueError):
        auth.reset_password("hr@acme.com", "short", path)        
