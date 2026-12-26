import datetime

import pytest

import digest

D = datetime.date
TODAY = D(2026, 12, 24)


def person(name, birthday=None, joining=None, snack="Cake", recognition="Public"):
    return {"name": name, "birthday": birthday, "joining_date": joining,
            "color": "Blue", "snack": snack, "recognition": recognition}


DATA = {
    1: person("Sam", birthday=D(1990, 12, 24), recognition="Private", snack="Pizza"),
    2: person("Priya", joining=D(2023, 12, 26), recognition="Public"),
}


def test_digest_lists_and_orders_events():
    result = digest.build_digest(DATA, TODAY, 7)

    assert result["count"] == 2
    assert result["subject"] == "2 celebrations in the next 7 days"
    assert "- Sam: Birthday" in result["body"]
    assert "- Priya: 3-year work anniversary" in result["body"]
    assert result["body"].index("Today") < result["body"].index("In 2 days")


def test_digest_respects_recognition_preference():
    body = digest.build_digest(DATA, TODAY, 7)["body"]

    assert "do not announce" in body           # Sam is Private
    assert "fine to announce" in body          # Priya is Public


def test_digest_unknown_recognition_says_ask_first():
    data = {1: person("Sam", birthday=D(1990, 12, 24), recognition="")}

    assert "ask before announcing" in digest.build_digest(data, TODAY, 7)["body"]


def test_digest_with_nothing_coming_up():
    result = digest.build_digest({}, TODAY, 7)

    assert result["count"] == 0
    assert result["subject"] == "No celebrations in the next 7 days"


def test_digest_subject_uses_singular():
    data = {1: person("Sam", birthday=D(1990, 12, 24))}

    assert digest.build_digest(data, TODAY, 7)["subject"] == "1 celebration in the next 7 days"


def test_parse_recipients():
    valid, invalid = digest.parse_recipients(
        "a@x.com, B@y.org; a@x.com, nope, bad@, two@@x.com")

    assert valid == ["a@x.com", "B@y.org"]
    assert invalid == ["nope", "bad@", "two@@x.com"]


def test_load_smtp_settings():
    assert digest.load_smtp_settings({}) is None
    assert digest.load_smtp_settings({"SMTP_USER": "me@gmail.com"}) is None

    settings = digest.load_smtp_settings({"SMTP_USER": "me@gmail.com",
                                          "SMTP_PASSWORD": "secret"})

    assert settings["host"] == "smtp.gmail.com"
    assert settings["port"] == 587
    assert settings["sender"] == "me@gmail.com"


class FakeSMTP:
    created = []

    def __init__(self, host, port, **kwargs):
        self.host, self.port, self.calls = host, port, []
        FakeSMTP.created.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def starttls(self, context=None):
        self.calls.append("starttls")

    def login(self, user, password):
        self.calls.append(("login", user))

    def send_message(self, message):
        self.calls.append(("send", message["To"], message["Subject"]))


@pytest.mark.parametrize("port, expected_calls", [
    (587, ["starttls", ("login", "me@gmail.com"), ("send", "a@x.com, b@y.org", "Hi")]),
    (465, [("login", "me@gmail.com"), ("send", "a@x.com, b@y.org", "Hi")]),
])
def test_send_email_uses_the_right_connection(monkeypatch, port, expected_calls):
    FakeSMTP.created = []
    monkeypatch.setattr(digest.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(digest.smtplib, "SMTP_SSL", FakeSMTP)

    settings = {"host": "smtp.test", "port": port, "user": "me@gmail.com",
                "password": "secret", "sender": "me@gmail.com"}
    digest.send_email("Hi", "Body", ["a@x.com", "b@y.org"], settings)

    assert FakeSMTP.created[0].port == port
    assert FakeSMTP.created[0].calls == expected_calls