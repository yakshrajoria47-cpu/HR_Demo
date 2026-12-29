import datetime

import employee_export

TODAY = datetime.date(2026, 12, 28)
DATA = {
    2: {"name": "Bilal Khan", "birthday": datetime.date(1988, 1, 2),
        "joining_date": datetime.date(2030, 1, 1),
        "color": "Red", "snack": "Cake", "recognition": "Private"},
    1: {"name": "Asha Rao", "birthday": datetime.date(1990, 5, 17),
        "joining_date": datetime.date(2020, 3, 2),
        "color": "Blue", "snack": "Pizza", "recognition": "Public"},
}
PROFILES = {1: {"department": "Sales", "designation": "Manager", "status": "On leave",
                "phone": "9876543210", "email": "a@example.com"}}


def test_without_profiles_the_old_layout_is_kept():
    headers, rows, date_columns = employee_export.sheet_rows(DATA, None, TODAY)
    assert headers == ["ID", "Name", "Birthday", "Joining Date", "Years of Service",
                       "Color", "Snack", "Recognition"]
    assert rows[0] == [1, "Asha Rao", datetime.date(1990, 5, 17),
                       datetime.date(2020, 3, 2), 6, "Blue", "Pizza", "Public"]
    assert date_columns == (3, 4)


def test_with_profiles_the_profile_columns_are_added():
    headers, rows, date_columns = employee_export.sheet_rows(DATA, PROFILES, TODAY)
    assert headers[:5] == ["ID", "Name", "Department", "Designation", "Status"]
    assert len(headers) == len(rows[0]) == 13
    first = dict(zip(headers, rows[0]))
    assert first["Department"] == "Sales" and first["Status"] == "On leave"
    assert first["Phone"] == "9876543210" and first["Email"] == "a@example.com"
    assert date_columns == (6, 7)
    assert isinstance(rows[0][5], datetime.date) and isinstance(rows[0][6], datetime.date)


def test_rows_are_in_id_order_and_missing_profile_defaults_to_active():
    headers, rows, _ = employee_export.sheet_rows(DATA, PROFILES, TODAY)
    assert [r[0] for r in rows] == [1, 2]
    second = dict(zip(headers, rows[1]))
    assert second["Department"] == "" and second["Status"] == "Active"


def test_future_joining_date_has_blank_years_of_service():
    headers, rows, _ = employee_export.sheet_rows(DATA, PROFILES, TODAY)
    assert dict(zip(headers, rows[1]))["Years of Service"] == ""