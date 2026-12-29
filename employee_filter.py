"""Search and filter employees by name, ID, department, designation and status.
Pure functions (no Streamlit, no database), so they are easy to test."""

NOT_SET = "Not set"
DEFAULT_STATUS = "Active"


def _profile(profiles, emp_id):
    p = profiles.get(emp_id, {})
    return {
        "department": p.get("department") or NOT_SET,
        "designation": p.get("designation") or NOT_SET,
        "status": p.get("status") or DEFAULT_STATUS,
    }


def filter_options(common, profiles):
    """The choices to offer in each filter box, sorted. 'Not set' is only offered
    when at least one employee has that field empty."""
    found = {"department": set(), "designation": set(), "status": set()}

    for emp_id in common:
        for field, value in _profile(profiles, emp_id).items():
            found[field].add(value)

    return {field: sorted(values, key=lambda v: (v == NOT_SET, v.lower()))
            for field, values in found.items()}


def filter_employees(common, profiles, query="", departments=(), designations=(),
                     statuses=()):
    """Return the sorted IDs that match. An empty filter means 'everyone'.
    Within one filter the choices are OR (Sales or HR); different filters are AND.
    The search text matches the ID exactly, or part of the name, department
    or designation."""
    query = (query or "").strip().lower()
    result = []

    for emp_id in sorted(common):
        profile = _profile(profiles, emp_id)

        if departments and profile["department"] not in departments:
            continue

        if designations and profile["designation"] not in designations:
            continue

        if statuses and profile["status"] not in statuses:
            continue

        if query:
            haystacks = (common[emp_id]["name"].lower(),
                         profile["department"].lower(),
                         profile["designation"].lower())

            if query != str(emp_id) and not any(query in text for text in haystacks):
                continue

        result.append(emp_id)

    return result