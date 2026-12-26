import datetime

import pytest

import greetings

D = datetime.date
TODAY = D(2026, 12, 25)


def person(name, birthday=None, joining=None, snack="Cake", recognition="Public"):
    return {"name": name, "birthday": birthday, "joining_date": joining,
            "color": "Blue", "snack": snack, "recognition": recognition}


def one(data, **kwargs):
    return greetings.build_greetings(data, TODAY, 7, **kwargs)[0]


def test_every_template_formats_cleanly():
    for template in greetings.TEMPLATES.values():
        template.format(first="A", name="A B", years=5, year_word="years", when="today")


def test_public_birthday_is_a_team_announcement():
    g = one({1: person("Sam Lee", birthday=D(1990, 12, 25))})

    assert g["Audience"] == "Team announcement"
    assert "Sam Lee" in g["Text"]
    assert "today" in g["Text"]


def test_private_milestone_is_personal_and_plural():
    g = one({1: person("Priya Rao", joining=D(2021, 12, 27), recognition="Private")})

    assert g["Audience"] == "Personal message"
    assert g["Event"] == "5-year milestone"
    assert "5 years" in g["Text"]
    assert "do not announce" in g["Note"]


def test_unknown_recognition_is_personal_with_a_warning():
    g = one({1: person("Ravi", joining=D(2023, 12, 26), recognition="")})

    assert g["Audience"] == "Personal message"
    assert "Ask before announcing" in g["Note"]


def test_one_year_is_singular():
    g = one({1: person("Sam", joining=D(2025, 12, 25), recognition="Private")})

    assert "1 year" in g["Text"]
    assert "1 years" not in g["Text"]


def test_tone_changes_the_text():
    data = {1: person("Sam", birthday=D(1990, 12, 25))}

    assert one(data, tone="warm")["Text"] != one(data, tone="formal")["Text"]


def test_unknown_tone_is_rejected():
    with pytest.raises(ValueError):
        one({1: person("Sam", birthday=D(1990, 12, 25))}, tone="angry")


def test_sender_is_appended():
    g = one({1: person("Sam", birthday=D(1990, 12, 25))}, sender="Dev")

    assert g["Text"].endswith("- Dev")


def test_treat_idea_in_note_only_when_known():
    with_snack = one({1: person("Sam", birthday=D(1990, 12, 25), snack="Pizza")})
    without = one({1: person("Sam", birthday=D(1990, 12, 25), snack="")})

    assert "Treat idea: Pizza" in with_snack["Note"]
    assert "Treat idea" not in without["Note"]


def test_uses_first_name_only():
    g = one({1: person("Mary Ann Lee", birthday=D(1990, 12, 25), recognition="Private")})

    assert "Mary" in g["Text"]
    assert "Lee" not in g["Text"]


def test_greetings_are_sorted_by_date_and_empty_is_empty():
    data = {1: person("Late", birthday=D(1990, 12, 30)),
            2: person("Soon", birthday=D(1990, 12, 26))}

    assert [g["Name"] for g in greetings.build_greetings(data, TODAY, 10)] == ["Soon", "Late"]
    assert greetings.build_greetings({}, TODAY, 7) == []
    assert greetings.format_greetings([]) == ""