import argparse
import datetime
import json
import logging
import os
import smtplib
import sys
import tomllib
from logging.handlers import RotatingFileHandler

import database
import digest
import digest_settings
import documents
import greetings

CONFIG_FILE = "schedule_config.json"
STATE_FILE = "send_digest.state"
STATE_DIR = "digest_state"
LOG_FILE = "send_digest.log"
SECRETS_FILE = os.path.join(".streamlit", "secrets.toml")

DEFAULTS = digest_settings.DEFAULTS

log = logging.getLogger("send_digest")


# ---------- Settings ----------
def load_config(path):
    """Read a JSON settings file. Returns (config, problems); config is None
    if the file can't be used."""
    try:
        with open(path, encoding="utf-8-sig") as file:
            raw = json.load(file)
    except FileNotFoundError:
        return None, [f"Config file not found: {path}"]
    except (OSError, json.JSONDecodeError) as error:
        return None, [f"Could not read {path}: {error}"]

    if not isinstance(raw, dict):
        return None, [f"{path} must contain a JSON object."]

    return digest_settings.validate_settings(raw)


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


# ---------- One company ----------
def run_digest(data, config, today, settings, state_path=STATE_FILE,
               dry_run=False, force=False, send=digest.send_email, docs=None):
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


# ---------- Every company ----------
def run_all(today, settings, path=None, state_dir=STATE_DIR, dry_run=False,
            force=False, send=digest.send_email, only_company=None):
    """Run the digest for every company that has it turned on.
    Returns a list of {"company_id", "name", "code", "message"}."""
    os.makedirs(state_dir, exist_ok=True)
    results = []

    for company in digest_settings.list_enabled(path):
        cid = company["company_id"]

        if only_company is not None and cid != only_company:
            continue

        config, problems = digest_settings.validate_settings(company["config"])

        if problems:
            code, message = 1, "Settings problem: " + "; ".join(problems)
        else:
            try:
                data = database.load_all(cid, path)[2]
                docs = documents.list_documents(cid, path)

                if dry_run:
                    print(f"\n===== {company['name']} =====")

                code, message = run_digest(
                    data, config, today, settings,
                    os.path.join(state_dir, f"company_{cid}.state"),
                    dry_run=dry_run, force=force, send=send, docs=docs)
            except Exception as error:      # one company must never stop the others
                code, message = 1, f"Unexpected error: {error}"

        results.append({"company_id": cid, "name": company["name"],
                        "code": code, "message": message})

    return results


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
    parser = argparse.ArgumentParser(description="Send the celebration digests.")
    parser.add_argument("--dry-run", action="store_true",
                        help="show the emails without sending them")
    parser.add_argument("--force", action="store_true",
                        help="send even if a digest was already sent today")
    parser.add_argument("--company", type=int, help="only this company id")
    args = parser.parse_args(argv)

    # Task Scheduler may start the script from another folder
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    setup_logging()
    log.info("Run started%s", " (dry run)" if args.dry_run else "")

    try:
        database.init_db()
        results = run_all(datetime.date.today(), load_smtp(), dry_run=args.dry_run,
                          force=args.force, only_company=args.company)
    except Exception as error:
        log.error("Could not run: %s", error)
        return 1

    if not results:
        log.info("No company has the weekly email turned on.")
        return 0

    failed = 0

    for r in results:
        line = f"[{r['name']}] {r['message']}"

        if r["code"] == 0:
            log.info(line)
        else:
            log.error(line)
            failed += 1

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())