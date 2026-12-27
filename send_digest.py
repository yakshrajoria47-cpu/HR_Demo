import argparse
import datetime
import json
import logging
import os
import smtplib
import sys
import tomllib
import documents
from logging.handlers import RotatingFileHandler

import digest
import greetings
import database

CONFIG_FILE = "schedule_config.json"
STATE_FILE = "send_digest.state"
LOG_FILE = "send_digest.log"
SECRETS_FILE = os.path.join(".streamlit", "secrets.toml")

DEFAULTS = {
    "recipients": [],
    "days_ahead": 7,
    "include_greetings": True,
    "tone": "warm",
    "sign_off": "",
    "send_when_empty": False,
    "document_days": 30,    
}

log = logging.getLogger("send_digest")


# ---------- Settings ----------
def load_config(path):
    """Returns (config, problems). config is None if the file can't be used."""
    try:
        with open(path, encoding="utf-8-sig") as file:
            raw = json.load(file)
    except FileNotFoundError:
        return None, [f"Config file not found: {path}"]
    except (OSError, json.JSONDecodeError) as error:
        return None, [f"Could not read {path}: {error}"]

    if not isinstance(raw, dict):
        return None, [f"{path} must contain a JSON object."]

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

    if config["tone"] not in greetings.TONES:
        problems.append("tone must be one of: " + ", ".join(greetings.TONES))

    for key in ("include_greetings", "send_when_empty"):
        if not isinstance(config[key], bool):
            problems.append(f"{key} must be true or false.")

    if not isinstance(config["sign_off"], str) or len(config["sign_off"]) > 40:
        problems.append("sign_off must be text of 40 characters or fewer.")

    doc_days = config["document_days"]

    if isinstance(doc_days, bool) or not isinstance(doc_days, int) or not 1 <= doc_days <= 365:
        problems.append("document_days must be a whole number from 1 to 365.")

    return config, problems


def load_smtp(env=None, secrets_path=SECRETS_FILE):
    """Email settings from environment variables, else from .streamlit/secrets.toml."""
    settings = digest.load_smtp_settings(os.environ if env is None else env)

    if settings:
        return settings

    try:
        with open(secrets_path, "rb") as file:
            return digest.load_smtp_settings(tomllib.load(file))
    except (OSError, tomllib.TOMLDecodeError):
        return None


# ---------- Content ----------
def build_scheduled_email(data, today, config, docs=None):
    result = digest.build_digest(data, today, config["days_ahead"])
    body, subject, count = result["body"], result["subject"], result["count"]

    if count and config["include_greetings"]:
        items = greetings.build_greetings(data, today, config["days_ahead"],
                                          config["tone"], config["sign_off"])
        body += "\nGREETING DRAFTS\n---------------\n\n" + greetings.format_greetings(items)

    due = documents.due_documents(docs or [], today, config["document_days"])

    if due:
        body += "\n" + documents.format_due(due)
        subject += f"; {len(due)} document(s) need attention"
        count += len(due)

    body += "\nThis email contains personal data. Please do not forward it.\n"

    return {"subject": subject, "body": body, "count": count}


# ---------- Sent-today marker ----------
def read_last_sent(path):
    try:
        with open(path, encoding="utf-8") as file:
            return datetime.date.fromisoformat(file.read().strip())
    except (OSError, ValueError):
        return None


def write_last_sent(path, day):
    with open(path, "w", encoding="utf-8") as file:
        file.write(day.isoformat())


# ---------- One run ----------
def run_digest(data, config, today, settings, state_path=STATE_FILE,
               dry_run=False, force=False, send=digest.send_email,docs=None):
    """Returns (exit_code, message). 0 means fine (including 'nothing to send')."""
    email = build_scheduled_email(data, today, config, docs)

    if email["count"] == 0 and not config["send_when_empty"]:
        return 0, "Nothing coming up, so no email was sent."

    if not force and not dry_run and read_last_sent(state_path) == today:
        return 0, "A digest was already sent today, so nothing was sent."

    if dry_run:
        print("\nSubject:", email["subject"])
        print("To:", ", ".join(config["recipients"]))
        print("-" * 60)
        print(email["body"])
        return 0, "Dry run: nothing was sent."

    if settings is None:
        return 1, ("Email is not set up. Add SMTP_USER and SMTP_PASSWORD to "
                   ".streamlit/secrets.toml.")

    try:
        send(email["subject"], email["body"], config["recipients"], settings)
    except (smtplib.SMTPException, OSError) as error:
        return 1, f"Could not send the email: {error}"

    write_last_sent(state_path, today)
    return 0, f"Sent {email['count']} item(s) to {len(config['recipients'])} recipient(s)."


# ---------- Command line ----------
def setup_logging():
    if log.handlers:
        return

    log.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")

    for handler in (RotatingFileHandler(LOG_FILE, maxBytes=200_000, backupCount=3,
                                        encoding="utf-8"),
                    logging.StreamHandler()):
        handler.setFormatter(formatter)
        log.addHandler(handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Send the celebration digest.")
    parser.add_argument("--config", default=CONFIG_FILE)
    parser.add_argument("--dry-run", action="store_true",
                        help="show the email without sending it")
    parser.add_argument("--force", action="store_true",
                        help="send even if a digest was already sent today")
    args = parser.parse_args(argv)

    # Task Scheduler may start the script from another folder
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    setup_logging()
    log.info("Run started%s", " (dry run)" if args.dry_run else "")

    config, problems = load_config(args.config)

    if problems:
        for problem in problems:
            log.error("Config: %s", problem)
        return 1

    try:
        database.init_db()
        common = database.load_all()[2]
        docs = documents.list_documents()
    except Exception as error:
        log.error("Could not read the database: %s", error)
        return 1

    if not common:
        log.error("No employees are loaded.")
        return 1

    code, message = run_digest(common, config, datetime.date.today(), load_smtp(),
                               dry_run=args.dry_run, force=args.force,docs=docs)
    (log.info if code == 0 else log.error)(message)
    return code


if __name__ == "__main__":
    sys.exit(main())