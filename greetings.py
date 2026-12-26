import datetime

from events import get_upcoming_events
from helpers import (InputCancelled, ask_choice, ask_int, ask_text, ask_yes_no,
                     clean_pref, days_away_label, has_employees)

TONES = ["warm", "formal", "casual"]

# (event kind, audience, tone) -> text. Placeholders: {first} {name} {years} {year_word} {when}
TEMPLATES = {
    ("birthday", "public", "warm"):
        "Team, it is {name}'s birthday {when}! Please join me in wishing {first} "
        "a wonderful day and a great year ahead.",
    ("birthday", "public", "formal"):
        "Please join me in wishing {name} a very happy birthday {when}. We wish "
        "{first} good health and success in the year ahead.",
    ("birthday", "public", "casual"):
        "Heads up, team: {first}'s birthday is {when}! Drop them a wish.",
    ("birthday", "private", "warm"):
        "Happy birthday, {first}! Wishing you a wonderful day and a great year ahead.",
    ("birthday", "private", "formal"):
        "Dear {first}, wishing you a very happy birthday and a successful year ahead.",
    ("birthday", "private", "casual"):
        "Happy birthday, {first}! Hope it is a great one.",

    ("anniversary", "public", "warm"):
        "Team, {name} completes {years} {year_word} with us {when}. Thank you, "
        "{first}, for everything you bring to the team!",
    ("anniversary", "public", "formal"):
        "We are pleased to recognise {name}, who completes {years} {year_word} "
        "with us {when}. Thank you for your contribution.",
    ("anniversary", "public", "casual"):
        "{first} hits {years} {year_word} with us {when}! Say thanks and congrats.",
    ("anniversary", "private", "warm"):
        "Happy work anniversary, {first}! {years} {year_word} with us, and we are "
        "grateful for all you do.",
    ("anniversary", "private", "formal"):
        "Dear {first}, congratulations on completing {years} {year_word} with us. "
        "Thank you for your contribution.",
    ("anniversary", "private", "casual"):
        "Congrats on {years} {year_word} here, {first}! Thanks for being part of the team.",

    ("milestone", "public", "warm"):
        "Team, {name} reaches a big milestone {when}: {years} years with us! "
        "Please join me in celebrating {first}'s dedication.",
    ("milestone", "public", "formal"):
        "We are proud to mark {name}'s {years}-year milestone with the company "
        "{when}. Thank you for your long and valued service.",
    ("milestone", "public", "casual"):
        "Big one: {first} hits {years} years with us {when}! Congratulate them.",
    ("milestone", "private", "warm"):
        "Congratulations, {first}, on {years} years with us! That is a real "
        "milestone and we are grateful for you.",
    ("milestone", "private", "formal"):
        "Dear {first}, congratulations on reaching {years} years of service. "
        "Thank you for your commitment.",
    ("milestone", "private", "casual"):
        "{years} years, {first}! Huge congrats and thank you.",
}

MILESTONE_EVERY = 5


def _when_text(date, days_away):
    if days_away == 0:
        return "today"
    if days_away == 1:
        return "tomorrow"
    return f"on {date:%A %d %b}"


def build_greeting(event, tone="warm", sender=""):
    """One greeting for one upcoming event (a dict from get_upcoming_events)."""
    if tone not in TONES:
        raise ValueError(f"Unknown tone: {tone}")

    recognition = clean_pref(event["Recognition"])
    audience = "public" if recognition == "Public" else "private"

    years = event["Years"] or 0

    if event["Event"] == "Birthday":
        kind = "birthday"
    elif years > 0 and years % MILESTONE_EVERY == 0:
        kind = "milestone"
    else:
        kind = "anniversary"

    name = (event["Name"] or "").strip()
    first = name.split()[0] if name else name

    text = TEMPLATES[(kind, audience, tone)].format(
        first=first, name=name, years=years,
        year_word="year" if years == 1 else "years",
        when=_when_text(event["Date"], event["Days Away"]),
    )

    if sender:
        text += f"\n- {sender}"

    if recognition == "Public":
        note = "Fine to announce to the team."
    elif recognition == "Private":
        note = "Private: send as a personal message, do not announce."
    else:
        note = "Recognition preference not set: written as a personal message. Ask before announcing."

    snack = clean_pref(event["Snack"])

    if snack != "Not provided":
        note += f" Treat idea: {snack}."

    return {
        "ID": event["ID"],
        "Name": name,
        "Event": event["Event"] if kind != "milestone" else f"{years}-year milestone",
        "Date": event["Date"],
        "When": days_away_label(event["Days Away"]),
        "Audience": "Team announcement" if audience == "public" else "Personal message",
        "Text": text,
        "Note": note,
    }


def build_greetings(data, today, days=7, tone="warm", sender=""):
    """Greetings for every event in the next `days` days, soonest first."""
    return [build_greeting(e, tone, sender)
            for e in get_upcoming_events(data, today, days)]


def format_greetings(items):
    """All greetings as one plain-text document."""
    blocks = []

    for g in items:
        blocks.append(
            f"{g['Name']} - {g['Event']} - {g['Date']:%a %d %b %Y} ({g['Audience']})\n"
            f"{g['Text']}\n"
            f"[{g['Note']}]"
        )

    return "\n\n".join(blocks) + "\n" if blocks else ""


# ---------- Menu ----------
def greetings_menu(common):
    print("\n===== GREETING MESSAGES =====")

    if not has_employees(common):
        return

    print("(Type 'cancel' at any prompt to go back.)")
    today = datetime.date.today()

    try:
        days = ask_int("Days to include (1-60): ", minimum=1, maximum=60)
        tone = ask_choice("Tone (warm/formal/casual): ", TONES)
        sender = ask_text("Sign off as (Enter to skip): ", allow_blank=True, max_length=40)

        items = build_greetings(common, today, days, tone, sender)

        if not items:
            print("Nothing coming up in this period.")
            return

        print()
        print(format_greetings(items))

        if ask_yes_no("Save these to a text file? (yes/no): ", default=False):
            name = f"greetings_{today.isoformat()}.txt"

            try:
                with open(name, "w", encoding="utf-8") as file:
                    file.write(format_greetings(items))
                print(f"Saved {name}")
            except OSError as error:
                print(f"Could not save the file: {error}")

    except InputCancelled:
        print("Cancelled.")