import datetime
import os
import smtplib
import ssl
from email.message import EmailMessage

from events import get_upcoming_events
from helpers import (InputCancelled, ask_int, ask_text, ask_yes_no, clean_pref,
                     days_away_label, has_employees)


def recognition_advice(recognition):
    value = clean_pref(recognition)

    if value == "Public":
        return "Public - fine to announce to the team"
    if value == "Private":
        return "Private - send a personal message, do not announce"
    return "Not set - ask before announcing"


def describe_event(event):
    if event["Event"] == "Birthday":
        return "Birthday"
    return f"{event['Years']}-year work anniversary"


def build_digest(data, today, days=7):
    """Build the reminder text. Returns {"subject", "body", "count"}."""
    events = get_upcoming_events(data, today, days)
    last_day = today + datetime.timedelta(days=days)

    lines = [f"Celebrations from {today:%d %b %Y} to {last_day:%d %b %Y}", ""]

    if not events:
        lines.append("Nothing coming up in this period.")
        return {
            "subject": f"No celebrations in the next {days} days",
            "body": "\n".join(lines),
            "count": 0,
        }

    by_date = {}

    for event in events:                       # already sorted by date
        by_date.setdefault(event["Date"], []).append(event)

    for date, items in by_date.items():
        label = days_away_label(items[0]["Days Away"])
        lines.append(f"{label} ({date:%a %d %b})")

        for event in items:
            lines.append(f"- {event['Name']}: {describe_event(event)}")
            lines.append(f"  Recognition: {recognition_advice(event['Recognition'])}")

            snack = clean_pref(event["Snack"])

            if snack != "Not provided":
                lines.append(f"  Treat idea: {snack}")

        lines.append("")

    count = len(events)
    noun = "celebration" if count == 1 else "celebrations"

    return {
        "subject": f"{count} {noun} in the next {days} days",
        "body": "\n".join(lines).rstrip() + "\n",
        "count": count,
    }


# ---------- Email ----------
def parse_recipients(text, limit=20):
    """Split a comma-separated list. Returns (valid, invalid)."""
    valid, invalid = [], []

    for part in text.replace(";", ",").split(","):
        address = part.strip()

        if not address:
            continue

        name, _, domain = address.partition("@")
        looks_ok = (name and "." in domain and " " not in address
                    and address.count("@") == 1 and not domain.endswith("."))

        if not looks_ok:
            invalid.append(address)
        elif address.lower() not in [v.lower() for v in valid]:
            valid.append(address)

    if len(valid) > limit:
        invalid.append(f"(more than {limit} addresses)")

    return valid, invalid


def load_smtp_settings(source):
    """Read email settings from a mapping (os.environ or st.secrets).
    Returns a dict, or None if the user or password is missing."""
    user = str(source.get("SMTP_USER") or "").strip()
    password = str(source.get("SMTP_PASSWORD") or "").strip()

    if not user or not password:
        return None

    return {
        "host": str(source.get("SMTP_HOST") or "smtp.gmail.com"),
        "port": int(source.get("SMTP_PORT") or 587),
        "user": user,
        "password": password,
        "sender": str(source.get("SMTP_SENDER") or user),
    }


def send_email(subject, body, recipients, settings, attachments=None):
    """attachments: list of (filename, bytes, maintype, subtype)."""
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings["sender"]
    message["To"] = ", ".join(recipients)
    message.set_content(body)

    for filename, data, maintype, subtype in attachments or []:
        message.add_attachment(data, maintype=maintype, subtype=subtype,
                               filename=filename)

    context = ssl.create_default_context()

    if settings["port"] == 465:
        with smtplib.SMTP_SSL(settings["host"], settings["port"],
                              context=context, timeout=30) as server:
            server.login(settings["user"], settings["password"])
            server.send_message(message)
    else:
        with smtplib.SMTP(settings["host"], settings["port"], timeout=30) as server:
            server.starttls(context=context)
            server.login(settings["user"], settings["password"])
            server.send_message(message)


# ---------- Menu ----------
def digest_menu(common):
    print("\n===== CELEBRATION DIGEST =====")

    if not has_employees(common):
        return

    print("(Type 'cancel' at any prompt to go back.)")
    today = datetime.date.today()

    try:
        days = ask_int("Days to include (1-60): ", minimum=1, maximum=60)
        digest = build_digest(common, today, days)

        print("\nSubject:", digest["subject"])
        print("-" * 60)
        print(digest["body"])
        print("-" * 60)

        if digest["count"] == 0:
            return

        if not ask_yes_no("Email this digest? (yes/no): ", default=False):
            return

        settings = load_smtp_settings(os.environ)

        if settings is None:
            print("Email is not set up. Set SMTP_USER and SMTP_PASSWORD first "
                  "(see the setup notes).")
            return

        recipients, invalid = parse_recipients(
            ask_text("Send to (comma-separated emails): "))

        if invalid or not recipients:
            print("Not sent. Check these addresses:", ", ".join(invalid) or "none given")
            return

        print("Will send to:", ", ".join(recipients))

        if not ask_yes_no("Send now? (yes/no): "):
            print("Not sent.")
            return

    except InputCancelled:
        print("Cancelled. Nothing was sent.")
        return

    try:
        send_email(digest["subject"], digest["body"], recipients, settings)
    except (smtplib.SMTPException, OSError) as error:
        print(f"Could not send the email: {error}")
    else:
        print("Email sent.")