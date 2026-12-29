import datetime
import os
import smtplib

import pytest

import auth
import database as db
import digest_settings as ds
import send_digest as sd

D = datetime.date
TODAY = D(2026, 12, 27)
SMTP = {"host": "h", "port": 587, "user": "me@x.com",
        "password": "p", "sender": "me@x.com"}


@pytest.fixture
def path(tmp_path):
    p = str(tmp_path / "test.db")
    db.init_db(p)
    return p


def person(emp_id, name):
    return {"id": emp_id, "name": name, "birthday": D(1990, 12, 28),
            "joining_date": D(2015, 3, 1), "color": "Blue", "snack": "Pizza",
            "recognition": "Public"}


def settings(*recipients, **changes):
    return {"recipients": list(recipients), **changes}


def make_company(path, name, who, *recipients):
    company_id = db.create_company(name, path)
    db.add_employee(person(1, who), company_id, path)
    ds.save_settings(company_id, settings(*recipients), path=path)
    return company_id


class Sender:
    def __init__(self, fail_for=None):
        self.calls, self.fail_for = [], fail_for

    def __call__(self, subject, body, recipients, smtp, attachments=None):
        if self.fail_for and self.fail_for in recipients:
            raise smtplib.SMTPException("mailbox full")
        self.calls.append((recipients, body))


def run(path, tmp_path, sender, **kwargs):
    return sd.run_all(TODAY, SMTP, path=path, state_dir=str(tmp_path / "state"),
                      send=sender, **kwargs)


# ---------- Saved settings ----------
def test_settings_round_trip(path):
    ds.save_settings(1, {"recipients": ["a@x.com", "A@X.com", "b@y.org"],
                         "days_ahead": 14, "tone": "formal"}, path=path)
    saved = ds.get_settings(1, path)

    assert saved["enabled"] is True
    assert saved["config"]["recipients"] == ["a@x.com", "b@y.org"]
    assert saved["config"]["days_ahead"] == 14
    assert saved["config"]["tone"] == "formal"
    assert saved["config"]["include_greetings"] is True
    assert ds.get_settings(5, path) is None


@pytest.mark.parametrize("changes", [
    {"recipients": []}, {"recipients": ["nope"]}, {"tone": "angry"},
    {"days_ahead": 0}, {"document_days": 400},
])
def test_bad_settings_are_refused(path, changes):
    with pytest.raises(ValueError):
        ds.save_settings(1, {"recipients": ["a@x.com"], **changes}, path=path)

    assert ds.get_settings(1, path) is None


def test_unknown_company_is_refused(path):
    with pytest.raises(ValueError):
        ds.save_settings(99, settings("a@x.com"), path=path)


def test_switching_off_and_on(path):
    ds.save_settings(1, settings("a@x.com"), path=path)

    ds.set_enabled(1, False, path)
    assert ds.list_enabled(path) == []

    ds.set_enabled(1, True, path)
    assert [c["company_id"] for c in ds.list_enabled(path)] == [1]

    with pytest.raises(ValueError):
        ds.set_enabled(99, True, path)


def test_json_config_can_be_saved_as_company_settings(path, tmp_path):
    cfg = tmp_path / "c.json"
    cfg.write_text('{"recipients": ["a@x.com"], "days_ahead": 10, "sign_off": "HR"}',
                   encoding="utf-8")

    config, problems = sd.load_config(str(cfg))
    ds.save_settings(1, config, path=path)

    assert problems == []
    assert ds.get_settings(1, path)["config"]["sign_off"] == "HR"


def test_deleting_a_company_removes_its_settings(path):
    company = make_company(path, "Acme", "Alice Acme", "a@x.com")
    auth.delete_company(company, path)

    assert ds.get_settings(company, path) is None


# ---------- Running for every company ----------
def test_each_company_gets_only_its_own_people(path, tmp_path):
    make_company(path, "Acme", "Alice Acme", "a@x.com")
    make_company(path, "Beta", "Bob Beta", "b@y.org")
    sender = Sender()

    results = run(path, tmp_path, sender)
    bodies = {tuple(rec): body for rec, body in sender.calls}

    assert [r["code"] for r in results] == [0, 0]
    assert "Alice Acme" in bodies[("a@x.com",)]
    assert "Bob Beta" not in bodies[("a@x.com",)]
    assert "Bob Beta" in bodies[("b@y.org",)]
    assert "Alice Acme" not in bodies[("b@y.org",)]


def test_one_failing_company_does_not_stop_the_others(path, tmp_path):
    make_company(path, "Acme", "Alice Acme", "a@x.com")
    make_company(path, "Beta", "Bob Beta", "b@y.org")
    sender = Sender(fail_for="a@x.com")

    results = run(path, tmp_path, sender)

    assert [r["code"] for r in results] == [1, 0]
    assert [rec for rec, _ in sender.calls] == [["b@y.org"]]


def test_second_run_same_day_skips_and_force_resends(path, tmp_path):
    make_company(path, "Acme", "Alice Acme", "a@x.com")
    sender = Sender()

    run(path, tmp_path, sender)
    again = run(path, tmp_path, sender)

    assert "already sent" in again[0]["message"]
    assert len(sender.calls) == 1

    run(path, tmp_path, sender, force=True)
    assert len(sender.calls) == 2


def test_a_failed_send_is_not_recorded_so_a_retry_works(path, tmp_path):
    make_company(path, "Acme", "Alice Acme", "a@x.com")

    run(path, tmp_path, Sender(fail_for="a@x.com"))
    sender = Sender()
    run(path, tmp_path, sender)

    assert len(sender.calls) == 1


def test_disabled_company_gets_nothing(path, tmp_path):
    acme = make_company(path, "Acme", "Alice Acme", "a@x.com")
    make_company(path, "Beta", "Bob Beta", "b@y.org")
    ds.set_enabled(acme, False, path)
    sender = Sender()

    run(path, tmp_path, sender)

    assert [rec for rec, _ in sender.calls] == [["b@y.org"]]


def test_only_company_option(path, tmp_path):
    make_company(path, "Acme", "Alice Acme", "a@x.com")
    beta = make_company(path, "Beta", "Bob Beta", "b@y.org")
    sender = Sender()

    run(path, tmp_path, sender, only_company=beta)

    assert [rec for rec, _ in sender.calls] == [["b@y.org"]]


def test_quiet_company_gets_no_email(path, tmp_path):
    quiet = db.create_company("Quiet", path)
    ds.save_settings(quiet, settings("q@x.com"), path=path)
    sender = Sender()

    results = run(path, tmp_path, sender)

    assert sender.calls == []
    assert results[0]["code"] == 0


def test_dry_run_sends_nothing_and_records_nothing(path, tmp_path, capsys):
    make_company(path, "Acme", "Alice Acme", "a@x.com")
    sender = Sender()

    results = run(path, tmp_path, sender, dry_run=True)

    assert sender.calls == [] and results[0]["code"] == 0
    assert "Alice Acme" in capsys.readouterr().out
    assert os.listdir(tmp_path / "state") == []


def test_bad_stored_settings_fail_that_company_only(path, tmp_path):
    bad = make_company(path, "Acme", "Alice Acme", "a@x.com")
    make_company(path, "Beta", "Bob Beta", "b@y.org")

    with db.connect(path) as conn:
        conn.execute("UPDATE digest_settings SET tone = 'angry' WHERE company_id = ?", (bad,))

    sender = Sender()
    results = run(path, tmp_path, sender)

    assert [r["code"] for r in results] == [1, 0]
    assert "tone" in results[0]["message"]
    assert len(sender.calls) == 1