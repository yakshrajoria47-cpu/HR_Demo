import datetime

import pytest

import database as db
import documents as docs
import send_digest as sd

D = datetime.date
TODAY = D(2026, 12, 27)
SETTINGS = {"host": "h", "port": 587, "user": "me@x.com",
            "password": "p", "sender": "me@x.com"}


@pytest.fixture
def path(tmp_path):
    p = str(tmp_path / "test.db")
    db.init_db(p)
    return p


def add_emp(path, emp_id=1, name="Sam Lee", company=db.DEFAULT_COMPANY):
    db.add_employee({"id": emp_id, "name": name, "birthday": D(1990, 5, 17),
                     "joining_date": D(2015, 3, 1), "color": "Blue", "snack": "Pizza",
                     "recognition": "Public"}, company, path)


def item(name, offset, kind="Contract", note=""):
    return {"id": 1, "employee_id": 1, "name": name, "doc_type": kind, "note": note,
            "expiry": TODAY + datetime.timedelta(days=offset)}


class Sender:
    def __init__(self):
        self.calls = []

    def __call__(self, subject, body, recipients, settings, attachments=None):
        self.calls.append((subject, body))


# ---------- Storing ----------
def test_add_and_list_round_trip(path):
    add_emp(path)
    docs.add_document(1, 1, "Contract", D(2027, 3, 1), "  renew yearly ", TODAY, path)

    row = docs.list_documents(1, path)[0]

    assert (row["name"], row["doc_type"], row["expiry"], row["note"]) == \
        ("Sam Lee", "Contract", D(2027, 3, 1), "renew yearly")


def test_unknown_employee_is_refused(path):
    with pytest.raises(ValueError):
        docs.add_document(1, 99, "Contract", D(2027, 3, 1), "", TODAY, path)


@pytest.mark.parametrize("kind, expiry, note", [
    ("Passport", D(2027, 1, 1), ""),
    ("Contract", D(2027, 1, 1), "=cmd"),
    ("Contract", D(2027, 1, 1), "x" * 101),
    ("Contract", D(1999, 12, 31), ""),
    ("Contract", D(2050, 1, 1), ""),
    ("Contract", "2027-01-01", ""),
])
def test_bad_documents_are_rejected(kind, expiry, note):
    assert docs.check_document(kind, expiry, note, TODAY) is not None


def test_good_document_passes():
    assert docs.check_document("Licence", D(2027, 1, 1), "renew by post", TODAY) is None


def test_renew_and_delete(path):
    add_emp(path)
    doc_id = docs.add_document(1, 1, "Contract", D(2027, 3, 1), "", TODAY, path)

    docs.renew_document(1, doc_id, D(2028, 3, 1), TODAY, path)
    assert docs.list_documents(1, path)[0]["expiry"] == D(2028, 3, 1)

    docs.delete_document(1, doc_id, path)
    assert docs.list_documents(1, path) == []

    with pytest.raises(ValueError):
        docs.delete_document(1, doc_id, path)

    with pytest.raises(ValueError):
        docs.renew_document(1, 999, D(2028, 3, 1), TODAY, path)


def test_documents_go_when_the_employee_is_deleted(path):
    add_emp(path)
    docs.add_document(1, 1, "Contract", D(2027, 3, 1), "", TODAY, path)

    db.delete_employee(1, path=path)

    assert docs.list_documents(1, path) == []


def test_companies_cannot_see_or_change_each_others_documents(path):
    other = db.create_company("Other Co", path)
    add_emp(path)
    add_emp(path, company=other)
    doc_id = docs.add_document(1, 1, "Contract", D(2027, 3, 1), "", TODAY, path)

    assert docs.list_documents(other, path) == []

    with pytest.raises(ValueError):
        docs.delete_document(other, doc_id, path)

    with pytest.raises(ValueError):
        docs.renew_document(other, doc_id, D(2028, 1, 1), TODAY, path)

    assert len(docs.list_documents(1, path)) == 1


# ---------- What is due ----------
def test_due_documents_statuses_order_and_window():
    found = docs.due_documents([item("Late", 45), item("Soon", 10),
                                item("Today", 0), item("Old", -3)], TODAY, 30)

    assert [(d["name"], d["status"]) for d in found] == [
        ("Old", "Expired"), ("Today", "Expires today"), ("Soon", "Expiring soon")]
    assert [d["days_left"] for d in found] == [-3, 0, 10]


def test_format_due_wording():
    text = docs.format_due(docs.due_documents(
        [item("Old", -3), item("Today", 0), item("Soon", 10, note="renew")], TODAY, 30))

    assert "expired 3 day(s) ago" in text
    assert "expires today" in text
    assert "expires in 10 day(s)" in text
    assert "[renew]" in text


# ---------- In the weekly email ----------
def test_email_lists_documents_even_with_no_celebrations():
    config = {**sd.DEFAULTS, "recipients": ["hr@x.com"]}
    email = sd.build_scheduled_email({}, TODAY, config, [item("Sam", 5)])

    assert email["count"] == 1
    assert "DOCUMENTS NEEDING ATTENTION" in email["body"]
    assert "1 document(s) need attention" in email["subject"]


def test_documents_alone_trigger_a_send_and_none_does_not(tmp_path):
    config = {**sd.DEFAULTS, "recipients": ["hr@x.com"]}
    sender = Sender()

    sd.run_digest({}, config, TODAY, SETTINGS, str(tmp_path / "s1"), send=sender)
    assert sender.calls == []

    sd.run_digest({}, config, TODAY, SETTINGS, str(tmp_path / "s2"),
                  docs=[item("Sam", 5)], send=sender)
    assert len(sender.calls) == 1


def test_document_days_is_validated(tmp_path):
    cfg = tmp_path / "cfg.json"
    cfg.write_text('{"recipients": ["a@x.com"], "document_days": 0}', encoding="utf-8")

    assert any("document_days" in p for p in sd.load_config(str(cfg))[1])