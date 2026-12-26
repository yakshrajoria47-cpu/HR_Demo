import datetime

import pytest

import digest
import report_mail

D = datetime.date
TODAY = D(2026, 12, 24)


def person(name, birthday=None, joining=None):
    return {"name": name, "birthday": birthday, "joining_date": joining,
            "color": "Blue", "snack": "Cake", "recognition": "Public"}


DATA = {
    1: person("Sam", birthday=D(1990, 12, 24), joining=D(2015, 3, 1)),
    2: person("Priya", joining=D(2023, 12, 26)),
}


def test_employee_report():
    report = report_mail.build_report("employee", DATA, [], TODAY, emp_id=1)

    assert ["Name", "Sam"] in report["rows"]
    assert ["Birthday", "1990-12-24"] in report["rows"]
    assert ["Years of service", "11"] in report["rows"]


def test_employee_report_unknown_id():
    with pytest.raises(ValueError):
        report_mail.build_report("employee", DATA, [], TODAY, emp_id=99)


def test_birthday_report_rows():
    report = report_mail.build_report("birthdays", DATA, [], TODAY, months=[12])

    assert len(report["rows"]) == 1
    assert report["rows"][0][3] == "Sam"


def test_months_are_required():
    with pytest.raises(ValueError):
        report_mail.build_report("birthdays", DATA, [], TODAY, months=[])


def test_all_employees_report():
    report = report_mail.build_report("all", DATA, [], TODAY)

    assert [r[1] for r in report["rows"]] == ["Sam", "Priya"]
    assert report["rows"][1][2] == "Not provided"


def test_format_text_table_shortens_and_limits():
    rows = [[i, "x" * 50] for i in range(5)]
    text = report_mail.format_text_table(["ID", "Name"], rows, max_rows=2, max_width=10)

    assert "xxxxxxx..." in text
    assert "... and 3 more row(s)" in text


def test_email_with_both_attachments():
    report = report_mail.build_report("all", DATA, [], TODAY)
    email = report_mail.build_report_email(report, ["csv", "xlsx"], TODAY)

    names = [a[0] for a in email["attachments"]]

    assert names == [f"all_employees_{TODAY.isoformat()}.csv",
                     f"all_employees_{TODAY.isoformat()}.xlsx"]
    assert "full data is attached" in email["body"]
    assert email["subject"] == "HR report: All employees"


def test_email_without_attachments():
    report = report_mail.build_report("all", DATA, [], TODAY)
    email = report_mail.build_report_email(report, [], TODAY)

    assert email["attachments"] == []
    assert "attached" not in email["body"]
    assert "Sam" in email["body"]


class FakeSMTP:
    sent = []

    def __init__(self, host, port, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        pass

    def send_message(self, message):
        FakeSMTP.sent.append(message)


def test_send_email_with_attachments(monkeypatch):
    FakeSMTP.sent = []
    monkeypatch.setattr(digest.smtplib, "SMTP", FakeSMTP)

    report = report_mail.build_report("all", DATA, [], TODAY)
    email = report_mail.build_report_email(report, ["csv", "xlsx"], TODAY)
    settings = {"host": "h", "port": 587, "user": "me@x.com",
                "password": "p", "sender": "me@x.com"}

    digest.send_email(email["subject"], email["body"], ["a@x.com"], settings,
                      attachments=email["attachments"])

    message = FakeSMTP.sent[0]
    attached = [part.get_filename() for part in message.iter_attachments()]

    assert attached == [a[0] for a in email["attachments"]]