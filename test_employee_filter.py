from employee_filter import NOT_SET, filter_employees, filter_options

COMMON = {
    1: {"name": "Asha Rao"},
    2: {"name": "Bilal Khan"},
    3: {"name": "Chitra Nair"},
    10: {"name": "Dev Patel"},
    11: {"name": "Esha Das"},
}
PROFILES = {
    1: {"department": "Sales", "designation": "Manager", "status": "Active"},
    2: {"department": "Sales", "designation": "Executive", "status": "On leave"},
    3: {"department": "HR", "designation": "Manager", "status": "Active"},
    10: {"department": "", "designation": "", "status": "Resigned"},
    # 11 has no profile at all
}


def test_no_filters_returns_everyone_in_id_order():
    assert filter_employees(COMMON, PROFILES) == [1, 2, 3, 10, 11]


def test_search_by_name_ignores_case():
    assert filter_employees(COMMON, PROFILES, query="  KHAN ") == [2]


def test_search_by_id_matches_exactly():
    assert filter_employees(COMMON, PROFILES, query="1") == [1]
    assert filter_employees(COMMON, PROFILES, query="10") == [10]


def test_search_matches_department_and_designation():
    assert filter_employees(COMMON, PROFILES, query="sale") == [1, 2]
    assert filter_employees(COMMON, PROFILES, query="manag") == [1, 3]


def test_filter_by_one_department():
    assert filter_employees(COMMON, PROFILES, departments=["HR"]) == [3]


def test_several_choices_in_one_filter_are_or():
    assert filter_employees(COMMON, PROFILES, departments=["HR", "Sales"]) == [1, 2, 3]


def test_different_filters_are_and():
    assert filter_employees(COMMON, PROFILES, departments=["Sales"],
                            designations=["Manager"]) == [1]
    assert filter_employees(COMMON, PROFILES, departments=["Sales"],
                            statuses=["On leave"]) == [2]


def test_filter_and_search_work_together():
    assert filter_employees(COMMON, PROFILES, query="a", statuses=["Active"]) == [1, 3, 11]


def test_not_set_matches_empty_and_missing_profiles():
    assert filter_employees(COMMON, PROFILES, departments=[NOT_SET]) == [10, 11]


def test_missing_profile_counts_as_active():
    assert filter_employees(COMMON, PROFILES, statuses=["Active"]) == [1, 3, 11]


def test_no_match_returns_empty_list():
    assert filter_employees(COMMON, PROFILES, query="zzz") == []
    assert filter_employees(COMMON, PROFILES, statuses=["Terminated"]) == []


def test_filter_options_are_sorted_with_not_set_last():
    options = filter_options(COMMON, PROFILES)
    assert options["department"] == ["HR", "Sales", NOT_SET]
    assert options["designation"] == ["Executive", "Manager", NOT_SET]
    assert options["status"] == ["Active", "On leave", "Resigned"]


def test_filter_options_leave_out_not_set_when_nobody_needs_it():
    common = {1: {"name": "A"}}
    profiles = {1: {"department": "IT", "designation": "Lead", "status": "Active"}}
    options = filter_options(common, profiles)
    assert options["department"] == ["IT"]
    assert options["designation"] == ["Lead"]