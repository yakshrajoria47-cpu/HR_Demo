import datetime
import json
import smtplib

import pytest

import send_digest as sd

D = datetime.date
TODAY = D(2026, 12, 25)
SETTINGS = {"host": "h", "port": 587, "user": "me@x.com",
            "password": "p", "sender": "me@x.com"}


def person(name, birthday=None, recognition="Public"):
    return {"name": name, "birthday": birthday, "joining_date": None,
            "color": "Blue", "snack": "Cake", "recognition": recognition}


DATA = {1: person("Sam Lee", birthday=D(1990, 12, 26), recognition="Private")}
CONFIG = {**sd.DEFAULTS, "recipients": ["hr@x.com"]}


class Sender:
    def __init__(self, error=None):
        self.calls, self.error = [], error

    def __call__(self, subject, body, recipients, settings, attachments=None):
        if self.error:
            raise self.error
        self.calls.append((subject, body, recipients))


# ---------- Config ----------
def write_config(tmp_path, content):
    path = tmp_path / "cfg.json"
    path.write_text(content if isinstance(content, str) else json.dumps(content),
                    encoding="utf-8")
    return str(path)


def test_valid_config_loads(tmp_path):
    config, problems = sd.load_config(write_config(tmp_path, {
        "recipients": ["a@x.com", "A@x.com", "b@y.org"], "days_ahead": 14, "tone": "formal"}))

    assert problems == []
    assert config["recipients"] == ["a@x.com", "b@y.org"]
    assert config["days_ahead"] == 14
    assert config["include_greetings"] is True        # default


def test_missing_and_broken_config(tmp_path):
    assert sd.load_config(str(tmp_path / "nope.json"))[0] is None
    assert sd.load_config(write_config(tmp_path, "{ not json"))[0] is None
    assert sd.load_config(write_config(tmp_path, "[1, 2]"))[0] is None


@pytest.mark.parametrize("changes, expected", [
    ({"recipients": []}, "No valid recipients"),
    ({"recipients": ["nope"]}, "Check these addresses"),
    ({"days_ahead": 0}, "days_ahead"),
    ({"days_ahead": True}, "days_ahead"),
    ({"days_ahead": "7"}, "days_ahead"),
    ({"tone": "angry"}, "tone"),
    ({"include_greetings": "yes"}, "include_greetings"),
    ({"sign_off": "x" * 41}, "sign_off"),
    ({"recipient": ["a@x.com"]}, "Unknown setting"),     # typo in a key
])
def test_bad_config_values_are_reported(tmp_path, changes, expected):
    base = {"recipients": ["a@x.com"]}
    _, problems = sd.load_config(write_config(tmp_path, {**base, **changes}))

    assert any(expected in p for p in problems)


# ---------- SMTP settings ----------
def test_smtp_from_secrets_file(tmp_path):
    secrets = tmp_path / "secrets.toml"
    secrets.write_text('SMTP_USER = "me@gmail.com"\nSMTP_PASSWORD = "pw"\n', encoding="utf-8")

    assert sd.load_smtp(env={}, secrets_path=str(secrets))["user"] == "me@gmail.com"


def test_smtp_environment_wins_and_missing_is_none(tmp_path):
    secrets = tmp_path / "secrets.toml"
    secrets.write_text('SMTP_USER = "file@gmail.com"\nSMTP_PASSWORD = "pw"\n', encoding="utf-8")
    env = {"SMTP_USER": "env@gmail.com", "SMTP_PASSWORD": "pw"}

    assert sd.load_smtp(env=env, secrets_path=str(secrets))["user"] == "env@gmail.com"
    assert sd.load_smtp(env={}, secrets_path=str(tmp_path / "none.toml")) is None


# ---------- Content ----------
def test_email_includes_greetings_when_asked():
    email = sd.build_scheduled_email(DATA, TODAY, CONFIG)

    assert email["count"] == 1
    assert "GREETING DRAFTS" in email["body"]
    assert "do not forward" in email["body"]


def test_email_without_greetings():
    email = sd.build_scheduled_email(DATA, TODAY, {**CONFIG, "include_greetings": False})

    assert "GREETING DRAFTS" not in email["body"]


# ---------- Running ----------
def test_run_sends_then_skips_a_second_run_the_same_day(tmp_path):
    state, sender = str(tmp_path / "state"), Sender()

    code, _ = sd.run_digest(DATA, CONFIG, TODAY, SETTINGS, state, send=sender)
    assert code == 0 and len(sender.calls) == 1
    assert sender.calls[0][2] == ["hr@x.com"]

    code, message = sd.run_digest(DATA, CONFIG, TODAY, SETTINGS, state, send=sender)
    assert code == 0 and len(sender.calls) == 1
    assert "already sent" in message


def test_force_and_a_new_day_send_again(tmp_path):
    state, sender = str(tmp_path / "state"), Sender()

    sd.run_digest(DATA, CONFIG, TODAY, SETTINGS, state, send=sender)
    sd.run_digest(DATA, CONFIG, TODAY, SETTINGS, state, force=True, send=sender)
    sd.run_digest(DATA, CONFIG, TODAY + datetime.timedelta(days=1), SETTINGS, state, send=sender)

    assert len(sender.calls) == 3


def test_dry_run_sends_nothing_and_needs_no_email_setup(tmp_path, capsys):
    state, sender = str(tmp_path / "state"), Sender()

    code, message = sd.run_digest(DATA, CONFIG, TODAY, None, state, dry_run=True, send=sender)

    assert code == 0 and sender.calls == []
    assert "Sam Lee" in capsys.readouterr().out
    assert not (tmp_path / "state").exists()


def test_quiet_week_sends_nothing_unless_asked(tmp_path):
    state, sender = str(tmp_path / "state"), Sender()

    code, _ = sd.run_digest({}, CONFIG, TODAY, SETTINGS, state, send=sender)
    assert code == 0 and sender.calls == []

    code, _ = sd.run_digest({}, {**CONFIG, "send_when_empty": True}, TODAY, SETTINGS,
                            state, send=sender)
    assert code == 0 and len(sender.calls) == 1


def test_missing_email_setup_is_an_error(tmp_path):
    code, message = sd.run_digest(DATA, CONFIG, TODAY, None, str(tmp_path / "s"), send=Sender())

    assert code == 1 and "not set up" in message


def test_send_failure_is_an_error_and_not_recorded(tmp_path):
    state = tmp_path / "state"
    sender = Sender(error=smtplib.SMTPAuthenticationError(535, b"bad login"))

    code, message = sd.run_digest(DATA, CONFIG, TODAY, SETTINGS, str(state), send=sender)

    assert code == 1 and "Could not send" in message
    assert not state.exists()        # tomorrow's run, or a retry, can still send


def test_garbled_state_file_is_ignored(tmp_path):
    state = tmp_path / "state"
    state.write_text("garbage", encoding="utf-8")
    sender = Sender()

    sd.run_digest(DATA, CONFIG, TODAY, SETTINGS, str(state), send=sender)

    assert len(sender.calls) == 1