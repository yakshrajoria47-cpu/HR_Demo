import sqlite3

import digest
import greetings
from database import connect

DEFAULTS = {
    "recipients": [],
    "days_ahead": 7,
    "include_greetings": True,
    "tone": "warm",
    "sign_off": "",
    "send_when_empty": False,
    "document_days": 30,
}


def validate_settings(raw):
    """Returns (config, problems). Fills in defaults for anything missing."""
    problems = [f"Unknown setting: {key}" for key in raw if key not in DEFAULTS]
    config = {**DEFAULTS, **{k: v for k, v in raw.items() if k in DEFAULTS}}

    if not isinstance(config["recipients"], list):
        problems.append("recipients must be a list of email addresses.")
        config["recipients"] = []
    else:
        valid, invalid = digest.parse_recipients(
            ",".join(str(r) for r in config["recipients"]))

        if invalid:
            problems.append("Check these addresses: " + ", ".join(invalid))
        if not valid:
            problems.append("No valid recipients.")

        config["recipients"] = valid

    days = config["days_ahead"]

    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 60:
        problems.append("days_ahead must be a whole number from 1 to 60.")

    doc_days = config["document_days"]

    if isinstance(doc_days, bool) or not isinstance(doc_days, int) or not 1 <= doc_days <= 365:
        problems.append("document_days must be a whole number from 1 to 365.")

    if config["tone"] not in greetings.TONES:
        problems.append("tone must be one of: " + ", ".join(greetings.TONES))

    for key in ("include_greetings", "send_when_empty"):
        if not isinstance(config[key], bool):
            problems.append(f"{key} must be true or false.")

    if not isinstance(config["sign_off"], str) or len(config["sign_off"]) > 40:
        problems.append("sign_off must be text of 40 characters or fewer.")

    return config, problems


def _config_from_row(row):
    return {
        "recipients": [r for r in row["recipients"].split(",") if r],
        "days_ahead": row["days_ahead"],
        "include_greetings": bool(row["include_greetings"]),
        "tone": row["tone"],
        "sign_off": row["sign_off"],
        "send_when_empty": bool(row["send_when_empty"]),
        "document_days": row["document_days"],
    }


def save_settings(company_id, raw, enabled=True, path=None):
    config, problems = validate_settings(raw)

    if problems:
        raise ValueError("; ".join(problems))

    try:
        with connect(path) as conn:
            conn.execute(
                "INSERT INTO digest_settings (company_id, recipients, days_ahead, "
                "include_greetings, tone, sign_off, send_when_empty, document_days, enabled) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(company_id) DO UPDATE SET recipients = excluded.recipients, "
                "days_ahead = excluded.days_ahead, "
                "include_greetings = excluded.include_greetings, tone = excluded.tone, "
                "sign_off = excluded.sign_off, send_when_empty = excluded.send_when_empty, "
                "document_days = excluded.document_days, enabled = excluded.enabled",
                (company_id, ",".join(config["recipients"]), config["days_ahead"],
                 int(config["include_greetings"]), config["tone"], config["sign_off"],
                 int(config["send_when_empty"]), config["document_days"], int(enabled)))
    except sqlite3.IntegrityError as error:
        raise ValueError("Company not found.") from error


def get_settings(company_id, path=None):
    """{"config": ..., "enabled": bool}, or None if never set up."""
    with connect(path) as conn:
        row = conn.execute("SELECT * FROM digest_settings WHERE company_id = ?",
                           (company_id,)).fetchone()

    if row is None:
        return None
    return {"config": _config_from_row(row), "enabled": bool(row["enabled"])}


def set_enabled(company_id, enabled, path=None):
    with connect(path) as conn:
        cursor = conn.execute("UPDATE digest_settings SET enabled = ? WHERE company_id = ?",
                              (int(enabled), company_id))

        if cursor.rowcount == 0:
            raise ValueError("No weekly email settings saved for this company yet.")


def list_enabled(path=None):
    with connect(path) as conn:
        rows = conn.execute(
            "SELECT s.*, c.name AS company_name FROM digest_settings s "
            "JOIN companies c ON c.id = s.company_id WHERE s.enabled = 1 "
            "ORDER BY s.company_id").fetchall()

    return [{"company_id": r["company_id"], "name": r["company_name"],
             "config": _config_from_row(r)} for r in rows]