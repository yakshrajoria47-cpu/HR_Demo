import calendar
import datetime
import employee_store
import pandas as pd
import streamlit as st
import config
import io
import smtplib
import report_mail
import digest
import employee_import
import employee_filter
import theme
import attendance
import greetings
import database
import sqlite3
import auth
import onboarding
import os
import demo_data
import documents
import digest_settings

from excel_report import build_hr_workbook
from reports import (anniversary_report_rows, birthday_report_rows,
                     error_report_rows, period_label, rows_to_csv_bytes,
                     rows_to_xlsx_bytes, upcoming_report_rows)

from events import build_event_summary, get_monthly_events, get_upcoming_events
from helpers import clean_pref, days_away_label, years_between
from collections import Counter

from preferences import (celebration_plan_rows, missing_preference_rows,
                         preference_counts, preference_group_rows,
                         preference_rows, preference_summary_rows)
from quality import build_quality_report

st.set_page_config(page_title="HR Dashboard", page_icon="📊", layout="wide")

def demo_mode():
    if os.environ.get("DEMO_MODE") == "1":
        return True

    try:
        return bool(st.secrets.get("DEMO_MODE", False))
    except (FileNotFoundError, KeyError):
        return False


DEMO = demo_mode()
theme.apply(hide_toolbar=DEMO)


@st.cache_resource
def prepare_demo(day):
    """Rebuild the fake data once per day per running app."""
    demo_data.ensure_demo(today=datetime.date.fromisoformat(day))

def login_screen():
    st.title("HR Dashboard")

    with st.form("login"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        go = st.form_submit_button("Log in")

    if go:
        found, problem = auth.login(email, password, datetime.datetime.now())

        if found:
            st.session_state["user"] = found
            st.rerun()
        else:
            st.error(problem)
    
    if DEMO:
        st.info(f"This is a demo with fake data. Log in with **{demo_data.DEMO_EMAIL}** "
                f"and password **{demo_data.DEMO_PASSWORD}**.")            


database.init_db()

if DEMO:
    prepare_demo(datetime.date.today().isoformat())

if "user" not in st.session_state:
    login_screen()
    st.stop()

user = st.session_state["user"]
company_id = user["company_id"]        # always from the login, never from user input
plan = auth.get_plan(company_id)


@st.cache_data
def load_data(company_id):
    common = database.load_all(company_id)[2]
    return common, [], None


@st.cache_data
def load_profiles(company_id):
    return database.load_profiles(company_id)


def clear_data():
    load_data.clear()
    load_profiles.clear()

    


def date_text(value):
    return value.strftime("%d %b %Y") if value else "Not provided"

def show_errors(messages):
    for message in messages:
        st.error(message)

def table_with_downloads(headers, rows, name, color, empty_message):
    """Show a table plus CSV and Excel download buttons, or a message if empty."""
    if not rows:
        st.info(empty_message)
        return

    st.write(f"**{len(rows)} row(s)**")
    st.dataframe(pd.DataFrame(rows, columns=headers), hide_index=True)

    d1, d2 = st.columns(2)
    d1.download_button("Download CSV", rows_to_csv_bytes(headers, rows),
                       file_name=name + ".csv", mime="text/csv",
                       key=f"csv_{name}")
    d2.download_button(
        "Download Excel", rows_to_xlsx_bytes(headers, rows, color),
        file_name=name + ".xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key=f"xlsx_{name}")



# ---------- Load ----------
common, errors, problem = load_data(company_id)
profiles = load_profiles(company_id)
today = datetime.date.today()

st.title("HR Dashboard")
st.caption(f"Today is {today.strftime('%A, %d %B %Y')}")

with st.sidebar:
    st.header("Data")

    if st.button("Reload data"):
        clear_data()
        st.rerun()

    st.caption("Click to refresh the data on screen.")

    st.write(f"**{user['company_name']}**")
    st.caption(f"{user['email']} - {auth.PLANS[plan]['label']} plan")

    if st.button("Log out"):
        st.session_state.pop("user", None)
        st.rerun()
        
if problem:
    st.error(problem)
    st.stop()

if not common:
    onboarding.welcome(company_id, today)
    st.stop()

summary = build_event_summary(common, today.year)

(tab_overview, tab_upcoming, tab_employees, tab_attendance, tab_reports,
 tab_quality, tab_prefs, tab_digest, tab_documents, tab_request, tab_manage) = st.tabs(
    ["Overview", "Upcoming events", "Employees", "Attendance", "Reports",
     "Data quality", "Preferences", "Celebration digest", "Documents",
     "Request a change", "Manage employees"]
)
# ---------- Overview ----------
with tab_overview:
    this_month = len(get_monthly_events(common, today.month))
    next_30 = len(get_upcoming_events(common, today, 30))

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Employees", summary["total_employees"])
    c2.metric(f"Events in {calendar.month_name[today.month]}", this_month)
    c3.metric("Events in the next 30 days", next_30)
    c4.metric("Data errors at load", len(errors))

    st.subheader(f"Events by month ({today.year})")

    chart = pd.DataFrame(
        {
            "Birthdays": summary["birthdays_by_month"],
            "Work anniversaries": summary["anniversaries_by_month"],
        },
        # the number keeps the months in calendar order instead of A to Z
        index=[f"{i:02d} {calendar.month_abbr[i]}" for i in range(1, 13)],
    )
    st.bar_chart(chart, color=["#22d3ee", "#8b5cf6"])

    if summary["busiest"]:
        busiest = ", ".join(calendar.month_name[m] for m in summary["busiest"])
        st.write(f"**Busiest month(s):** {busiest} ({max(summary['totals_by_month'])} events)")

    left, right = st.columns(2)

    with left:
        st.subheader("Milestone anniversaries")

        if summary["milestones"]:
            st.dataframe(
                pd.DataFrame([
                    {
                        "Date": f"{m['Day']} {calendar.month_abbr[m['Month']]}",
                        "Name": m["Name"],
                        "Years": m["Years"],
                    }
                    for m in summary["milestones"]
                ]),
                hide_index=True,
            )
        else:
            st.write("None this year (milestones are every 5 years).")

    with right:
        st.subheader("Popular snacks")

        snack_counts = preference_counts(common, "snack")
        snack_counts.pop("Not provided", None)

        if snack_counts:
            st.bar_chart(pd.Series(dict(snack_counts), name="Employees"), color="#22d3ee")
        else:
            st.write("No snack data.")

    if errors:
        with st.expander(f"{len(errors)} problem(s) found when loading the CSV files"):
            st.dataframe(pd.DataFrame(errors), hide_index=True)

# ---------- Upcoming ----------
with tab_upcoming:
    days = st.slider("Look ahead (days)", min_value=1, max_value=365, value=30)
    upcoming = get_upcoming_events(common, today, days)

    last_day = today + datetime.timedelta(days=days)
    st.write(f"{today.strftime('%d %b %Y')} to {last_day.strftime('%d %b %Y')}")

    if not upcoming:
        st.info("No birthdays or work anniversaries in this period.")
    else:
        birthdays = sum(1 for e in upcoming if e["Event"] == "Birthday")
        st.write(
            f"**{len(upcoming)} event(s):** {birthdays} birthday(s), "
            f"{len(upcoming) - birthdays} anniversary(ies)"
        )

        st.dataframe(
            pd.DataFrame([
                {
                    "Date": e["Date"],
                    "When": days_away_label(e["Days Away"]),
                    "ID": e["ID"],
                    "Name": e["Name"],
                    "Event": e["Event"],
                    "Service": f"{e['Years']} years" if e["Years"] else "",
                    "Snack": clean_pref(e["Snack"]),
                    "Recognition": clean_pref(e["Recognition"]),
                }
                for e in upcoming
            ]),
            hide_index=True,
            column_config={"Date": st.column_config.DateColumn(format="DD MMM YYYY")},
        )

# ---------- Employees ----------
with tab_employees:
    query = st.text_input("Search by name, ID, department or designation").strip()

    options = employee_filter.filter_options(common, profiles)
    f1, f2, f3 = st.columns(3)
    pick_departments = f1.multiselect("Department", options["department"],
                                      key="filter_department")
    pick_designations = f2.multiselect("Designation", options["designation"],
                                       key="filter_designation")
    pick_statuses = f3.multiselect("Employment status", options["status"],
                                   key="filter_status")

    matching = employee_filter.filter_employees(
        common, profiles, query, pick_departments, pick_designations, pick_statuses)

    rows = []

    for emp_id in matching:
        d = common[emp_id]
        joined = d["joining_date"]
        profile = profiles.get(emp_id, {})

        rows.append({
            "ID": emp_id,
            "Name": d["name"],
            "Department": profile.get("department", ""),
            "Designation": profile.get("designation", ""),
            "Status": profile.get("status", "Active"),
            "Birthday": date_text(d["birthday"]),
            "Joining date": date_text(joined),
            "Years of service": years_between(joined, today) if joined and joined <= today else None,
            "Phone": profile.get("phone", ""),
            "Email": profile.get("email", ""),
            "Color": clean_pref(d["color"]),
            "Snack": clean_pref(d["snack"]),
            "Recognition": clean_pref(d["recognition"]),
        })

    st.write(f"Showing {len(rows)} of {len(common)} employee(s)")

    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True)

        export_headers = list(rows[0])
        export_rows = [["" if v is None else v for v in r.values()] for r in rows]
        e1, e2 = st.columns(2)
        e1.download_button("Download CSV", rows_to_csv_bytes(export_headers, export_rows),
                           file_name=f"employees_{today.isoformat()}.csv",
                           mime="text/csv", key="employees_csv")
        e2.download_button(
            "Download Excel", rows_to_xlsx_bytes(export_headers, export_rows, "2E7D32"),
            file_name=f"employees_{today.isoformat()}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="employees_xlsx")
        st.caption("The downloads contain exactly the rows shown above.")
    else:
        st.info("No employees match that search.")

# ---------- Attendance ----------
with tab_attendance:
    sheet = attendance.roster(company_id)

    if not sheet:
        st.info("There are no active employees to mark attendance for.")
    else:
        mark_tab, month_tab = st.tabs(["Mark attendance", "Monthly summary"])

        with mark_tab:
            day = st.date_input(
                "Date", value=today, max_value=today, key="att_day",
                min_value=today - datetime.timedelta(days=attendance.MAX_DAYS_BACK))

            if day.weekday() in attendance.WEEKLY_OFF:
                st.info(f"{day:%A} is a weekly off day. You can still mark it if "
                        "someone worked.")

            earlier = attendance.load_day(company_id, day)
            st.caption("Everyone starts as Present. Change only the exceptions, then "
                       "press Save. Saving again for the same date replaces the earlier "
                       "marks." if not earlier else
                       "Attendance for this date was saved before. Saving replaces it.")

            table = pd.DataFrame([
                {"ID": emp_id, "Employee": name,
                 "Status": earlier.get(emp_id, {}).get("status", "Present"),
                 "Late (minutes)": earlier.get(emp_id, {}).get("late_minutes", 0),
                 "Note": earlier.get(emp_id, {}).get("note", "")}
                for emp_id, name in sheet])

            with st.form("attendance_form"):
                edited = st.data_editor(
                    table, hide_index=True, disabled=["ID", "Employee"],
                    key=f"att_editor_{day.isoformat()}",
                    column_config={
                        "Status": st.column_config.SelectboxColumn(
                            options=list(attendance.STATUSES), required=True),
                        "Late (minutes)": st.column_config.NumberColumn(
                            min_value=0, max_value=attendance.MAX_LATE_MINUTES, step=5),
                        "Note": st.column_config.TextColumn(max_chars=attendance.MAX_NOTE),
                    })
                save_attendance = st.form_submit_button("Save attendance", disabled=DEMO)

            if DEMO:
                st.info("Saving is turned off in the demo, but you can look around.")

            if save_attendance:
                entries = [{"employee_id": int(r["ID"]), "status": r["Status"],
                            "late_minutes": 0 if pd.isna(r["Late (minutes)"])
                            else int(r["Late (minutes)"]),
                            "note": "" if pd.isna(r["Note"]) else str(r["Note"])}
                           for _, r in edited.iterrows()]

                try:
                    attendance.save_day(company_id, day, entries, today)
                except (ValueError, sqlite3.Error) as error:
                    st.error(str(error))
                else:
                    counts = Counter(e["status"] for e in entries)
                    st.success(f"Saved attendance for {day:%A, %d %B %Y}: " +
                               ", ".join(f"{counts[s]} {s.lower()}"
                                         for s in attendance.STATUSES if counts[s]) + ".")

        with month_tab:
            years = list(range(today.year, today.year - 4, -1))
            m1, m2 = st.columns(2)
            pick_year = m1.selectbox("Year", years, key="att_year")
            pick_month = m2.selectbox("Month", list(range(1, 13)), index=today.month - 1,
                                      format_func=lambda m: calendar.month_name[m],
                                      key="att_month")

            summary_rows = attendance.month_summary(company_id, pick_year, pick_month, today)
            headers = ["ID", "Employee", "Working days", "Present", "Late", "Half day",
                       "Absent", "On leave", "Not recorded"]

            if not any(r["present"] + r["late"] + r["half_day"] + r["absent"] + r["on_leave"]
                       for r in summary_rows):
                st.info("No attendance has been saved for this month yet.")
            else:
                table_with_downloads(
                    headers,
                    [[r["id"], r["name"], r["working_days"], r["present"], r["late"],
                      r["half_day"], r["absent"], r["on_leave"], r["not_recorded"]]
                     for r in summary_rows],
                    f"attendance_{pick_year}_{pick_month:02d}", "1F4E78", "")
                st.caption("Working days exclude Sundays and days before the person joined. "
                           "'Not recorded' means nobody marked that working day.")

# ---------- Reports ----------
with tab_reports:
    st.subheader("Full Excel workbook")

    workbook = build_hr_workbook(common, errors, today, profiles)
    buffer = io.BytesIO()
    workbook.save(buffer)

    st.download_button(
        "Download full workbook (.xlsx)",
        data=buffer.getvalue(),
        file_name=f"HR_Report_{today.isoformat()}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    st.caption("Summary, this month, upcoming 30 days, all employees, preferences and data quality.")

    st.divider()
    st.subheader("Single report")

    report_type = st.selectbox(
        "Report",
        ["Birthdays", "Work anniversaries", "Upcoming events", "Data errors"],
    )

    months = None
    look_ahead = 30

    if report_type in ("Birthdays", "Work anniversaries"):
        period = st.radio("Period", ["Current month", "Choose months", "Whole year"],
                          horizontal=True)

        if period == "Current month":
            months = [today.month]
        elif period == "Whole year":
            months = list(range(1, 13))
        else:
            months = st.multiselect(
                "Months", list(range(1, 13)), default=[today.month],
                format_func=lambda m: calendar.month_name[m],
            )
            months = sorted(months)

    elif report_type == "Upcoming events":
        look_ahead = st.slider("Look ahead (days)", 1, 365, 30, key="report_days")

    # Build the chosen report
    if report_type in ("Birthdays", "Work anniversaries") and not months:
        st.info("Choose at least one month.")
        headers, rows = [], []

    elif report_type == "Birthdays":
        headers, rows = birthday_report_rows(common, months, today.year)
        color, name = "1F4E78", f"birthdays_{period_label(months)}_{today.year}"
        empty = "No employee has a birthday in the chosen period."

    elif report_type == "Work anniversaries":
        headers, rows = anniversary_report_rows(common, months, today.year)
        color, name = "2E7D32", f"anniversaries_{period_label(months)}_{today.year}"
        empty = "No work anniversaries in the chosen period."

    elif report_type == "Upcoming events":
        headers, rows = upcoming_report_rows(common, today, look_ahead)
        color, name = "C55A11", f"upcoming_{look_ahead}_days_{today.isoformat()}"
        empty = f"No events in the next {look_ahead} days."

    else:
        headers, rows = error_report_rows(errors)
        color, name = "C00000", f"data_errors_{today.isoformat()}"
        empty = "No problems were logged when the CSV files were loaded."

    if headers and not rows:
        st.info(empty)

    elif rows:
        st.write(f"**{len(rows)} row(s)**")
        st.dataframe(pd.DataFrame(rows, columns=headers), hide_index=True)

        d1, d2 = st.columns(2)
        d1.download_button("Download CSV", rows_to_csv_bytes(headers, rows),
                           file_name=name + ".csv", mime="text/csv")
        d2.download_button(
            "Download Excel", rows_to_xlsx_bytes(headers, rows, color),
            file_name=name + ".xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

# ---------- Data quality ----------
with tab_quality:
    quality = build_quality_report(common, errors, today)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Overall rating", quality["rating"])
    c2.metric("Records with no issues", f"{quality['clean_pct']:.1f}%")
    c3.metric("Data completeness", f"{quality['completeness_pct']:.1f}%")
    c4.metric("Records with issues", quality["with_issues"])

    st.subheader("Completeness by field")
    st.bar_chart(pd.DataFrame(
        {"Complete (%)": [filled / quality["total"] * 100
                          for _, filled, _ in quality["completeness"]]},
        index=[label for label, _, _ in quality["completeness"]],
    ), color="#22d3ee")

    st.subheader("Records needing attention")

    issue_rows = [
        [emp_id, common[emp_id]["name"], category, message]
        for emp_id in sorted(quality["issues"])
        for category, message in quality["issues"][emp_id]
    ]

    if issue_rows:
        categories = sorted(quality["category_counts"])
        chosen = st.multiselect("Show categories", categories, default=categories)
        shown = [r for r in issue_rows if r[2] in chosen]

        table_with_downloads(["ID", "Name", "Category", "Issue"], shown,
                             f"data_quality_{today.isoformat()}", "C00000",
                             "No issues in the selected categories.")
    else:
        st.success("No issues found in the current data.")

    st.subheader("Inconsistent spelling")

    if quality["variants"]:
        for label, variants in quality["variants"]:
            st.write(f"**{label}:** " + ", ".join(f"'{v}' x{c}" for v, c in variants.items()))
        st.caption("Reports count these together, but tidying the CSV keeps it clean.")
    else:
        st.write("None found.")

    st.subheader("Problems when the files were loaded")

    if quality["load_categories"]:
        st.dataframe(
            pd.DataFrame(sorted(quality["load_categories"].items(), key=lambda x: -x[1]),
                         columns=["Problem", "Count"]),
            hide_index=True)
        st.caption("Rows skipped at load never reach the table above. "
                   "Fix them in the CSV, then click 'Reload CSV files'.")
    else:
        st.write("No problems were logged.")

# ---------- Preferences ----------
with tab_prefs:
    view = st.selectbox("View", ["Summary", "Group by a preference",
                                 "Celebration planner", "Missing preferences",
                                 "All preferences"])

    if view == "Summary":
        cols = st.columns(3)

        for col, (label, key) in zip(cols, (("Snacks", "snack"), ("Colors", "color"),
                                            ("Recognition", "recognition"))):
            with col:
                st.subheader(label)
                st.bar_chart(pd.Series(dict(preference_counts(common, key)), name="Employees"),
                             color="#22d3ee")

        headers, rows = preference_summary_rows(common)
        table_with_downloads(headers, rows, f"preference_summary_{today.isoformat()}",
                             "2E7D32", "No preference data.")

    elif view == "Group by a preference":
        pick = st.radio("Group by", ["Snack", "Color", "Recognition"], horizontal=True)
        headers, rows = preference_group_rows(common, pick.lower())
        table_with_downloads(headers, rows,
                             f"preferences_by_{pick.lower()}_{today.isoformat()}",
                             "C55A11", "No data.")

    elif view == "Celebration planner":
        months = st.multiselect("Months", list(range(1, 13)), default=[today.month],
                                format_func=lambda m: calendar.month_name[m],
                                key="planner_months")
        months = sorted(months)

        if not months:
            st.info("Choose at least one month.")
        else:
            headers, rows = celebration_plan_rows(common, months, today.year)

            if not rows:
                st.info("No birthdays or work anniversaries in the chosen months.")
            else:
                # Row positions: Snack = 5, Recognition = 7
                snacks = Counter(r[5] for r in rows)
                recognition = Counter(r[7] for r in rows)

                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Events", len(rows))
                m2.metric("Public", recognition.get("Public", 0))
                m3.metric("Private", recognition.get("Private", 0))
                m4.metric("Ask first", recognition.get("Not provided", 0))

                st.subheader("Snack shopping list (one per event)")
                st.dataframe(
                    pd.DataFrame(sorted(snacks.items(), key=lambda x: (-x[1], x[0])),
                                 columns=["Snack", "Quantity"]),
                    hide_index=True)

                st.subheader("Who is being celebrated")
                table_with_downloads(headers, rows,
                                     f"celebration_plan_{period_label(months)}_{today.year}",
                                     "7030A0", "Nothing to plan.")

    elif view == "Missing preferences":
        headers, rows = missing_preference_rows(common)
        table_with_downloads(headers, rows, f"missing_preferences_{today.isoformat()}",
                             "C00000", "Everyone has all three preferences filled in.")

    else:
        headers, rows = preference_rows(common)
        table_with_downloads(headers, rows, f"preferences_all_{today.isoformat()}",
                             "1F4E78", "No data.")

# ---------- Celebration digest ----------
with tab_digest:
    days = st.slider("Days to include", 1, 60, 7, key="digest_days")
    result = digest.build_digest(common, today, days)

    st.subheader(result["subject"])
    st.code(result["body"], language=None)

    st.download_button("Download as text file", result["body"].encode("utf-8"),
                       file_name=f"digest_{today.isoformat()}.txt", mime="text/plain")

    st.divider()
    st.subheader("Email this digest")

    try:
        smtp_settings = digest.load_smtp_settings(st.secrets)
    except FileNotFoundError:
        smtp_settings = None

    if smtp_settings is None:
        st.info("Email is not set up. Add SMTP_USER and SMTP_PASSWORD to "
                ".streamlit/secrets.toml, then restart the app.")
    elif result["count"] == 0:
        st.info("There is nothing to send for this period.")
    else:
        with st.form("digest_send"):
            to_text = st.text_input("Send to (comma-separated emails)")
            send_now = st.form_submit_button("Send email")

        if send_now:
            recipients, invalid = digest.parse_recipients(to_text)

            if invalid or not recipients:
                st.error("Check these addresses: " + (", ".join(invalid) or "none given"))
            else:
                try:
                    digest.send_email(result["subject"], result["body"],
                                      recipients, smtp_settings)
                except (smtplib.SMTPException, OSError) as error:
                    st.error(f"Could not send the email: {error}")
                else:
                    st.success("Sent to " + ", ".join(recipients))
       
    st.divider()
    st.subheader("Email any report")

    kind_labels = {k: v[0] for k, v in report_mail.REPORT_KINDS.items()}
    kind = st.selectbox("Report", list(kind_labels), format_func=kind_labels.get,
                        key="mail_kind")
    need = report_mail.REPORT_KINDS[kind][1]
    mail_months, mail_days, mail_emp, mail_selected = None, 30, None, None
    mail_names = {i: f"{i} - {d['name']}" for i, d in sorted(common.items())}

    if need == "months":
        mail_months = sorted(st.multiselect(
            "Months", list(range(1, 13)), default=[today.month],
            format_func=lambda m: calendar.month_name[m], key="mail_months"))
    elif need == "days":
        mail_days = st.slider("Days ahead", 1, 365, 30, key="mail_days")
    elif need == "employee":
        mail_emp = st.selectbox("Employee", list(mail_names),
                                format_func=mail_names.get, key="mail_emp")
    elif need == "employees":
        mail_selected = st.multiselect("Employees (type to search)", list(mail_names),
                                       format_func=mail_names.get, key="mail_selected")

    if need == "months" and not mail_months:
        st.info("Choose at least one month.")
    elif need == "employees" and not mail_selected:
        st.info("Choose at least one employee.")
    else:
        mail_report = report_mail.build_report(kind, common, errors, today,
                                               months=mail_months, days=mail_days,
                                               emp_id=mail_emp, emp_ids=mail_selected)

        if not mail_report["rows"]:
            st.info(mail_report["empty"])
        else:
            st.write(f"**{mail_report['title']}** - {len(mail_report['rows'])} row(s)")
            st.dataframe(pd.DataFrame(mail_report["rows"], columns=mail_report["headers"]),
                         hide_index=True)

            if smtp_settings is None:
                st.info("Email is not set up. Add SMTP_USER and SMTP_PASSWORD to "
                        ".streamlit/secrets.toml, then restart the app.")
            else:
                with st.form("report_mail_form"):
                    attach = st.radio("Attach the full data", ["None", "CSV", "Excel", "Both"],
                                      horizontal=True)
                    mail_to = st.text_input("Send to (comma-separated emails)")
                    send_report = st.form_submit_button("Send email")

                if send_report:
                    recipients, invalid = digest.parse_recipients(mail_to)

                    if invalid or not recipients:
                        st.error("Check these addresses: " + (", ".join(invalid) or "none given"))
                    else:
                        formats = report_mail.FORMAT_CHOICES[
                            {"Excel": "excel"}.get(attach, attach.lower())]
                        email = report_mail.build_report_email(mail_report, formats, today)

                        try:
                            digest.send_email(email["subject"], email["body"], recipients,
                                              smtp_settings, attachments=email["attachments"])
                        except (smtplib.SMTPException, OSError) as error:
                            st.error(f"Could not send the email: {error}")
                        else:
                            st.success("Sent to " + ", ".join(recipients))

    st.divider()
    st.subheader("Greeting messages")

    g1, g2, g3 = st.columns(3)
    g_days = g1.slider("Days ahead", 1, 60, 7, key="greet_days")
    g_tone = g2.selectbox("Tone", greetings.TONES, key="greet_tone")
    g_sender = g3.text_input("Sign off as (optional)", max_chars=40, key="greet_sender")

    drafts = greetings.build_greetings(common, today, g_days, g_tone, g_sender.strip())

    if not drafts:
        st.info("Nothing coming up in this period.")
    else:
        for g in drafts:
            st.markdown(f"**{g['Name']}** - {g['Event']} - {g['When']} ({g['Audience']})")
            st.code(g["Text"], language=None)      # has a copy button
            st.caption(g["Note"])

        st.download_button("Download all as text file",
                           greetings.format_greetings(drafts).encode("utf-8"),
                           file_name=f"greetings_{today.isoformat()}.txt",
                           mime="text/plain")
    st.divider()
    st.subheader("Weekly email")

    if DEMO:
        st.info("Weekly email settings are turned off in the demo.")
    else:
        saved = digest_settings.get_settings(company_id)
        current = saved["config"] if saved else digest_settings.DEFAULTS

        with st.form("weekly_email"):
            turn_on = st.checkbox("Send the weekly email",
                                  value=saved["enabled"] if saved else False)
            to_text = st.text_input("Send to (comma-separated emails, up to 20)",
                                    value=", ".join(current["recipients"]))
            w1, w2 = st.columns(2)
            w_days = w1.slider("Days to include", 1, 60, current["days_ahead"])
            w_doc_days = w2.slider("Warn about documents expiring within (days)",
                                   1, 365, current["document_days"])
            w_tone = st.selectbox("Greeting tone", greetings.TONES,
                                  index=greetings.TONES.index(current["tone"]))
            w_sign = st.text_input("Sign greetings as (optional)",
                                   value=current["sign_off"], max_chars=40)
            w_greet = st.checkbox("Include greeting drafts",
                                  value=current["include_greetings"])
            w_empty = st.checkbox("Send even when nothing is coming up",
                                  value=current["send_when_empty"])
            save_weekly = st.form_submit_button("Save")

        if save_weekly:
            recipients, invalid = digest.parse_recipients(to_text)

            if invalid or not recipients:
                st.error("Check these addresses: " + (", ".join(invalid) or "none given"))
            else:
                try:
                    digest_settings.save_settings(company_id, {
                        "recipients": recipients, "days_ahead": w_days,
                        "document_days": w_doc_days, "tone": w_tone,
                        "sign_off": w_sign.strip(), "include_greetings": w_greet,
                        "send_when_empty": w_empty}, enabled=turn_on)
                except (ValueError, sqlite3.Error) as error:
                    st.error(str(error))
                else:
                    st.success("Saved." if turn_on else "Saved, but the weekly email is switched off.")

        st.caption("Emails go out on the schedule the service runs on (usually every Monday).")
                
# ---------- Documents ----------
with tab_documents:
    st.subheader("Document expiry")
    st.caption("Track contracts, licences, IDs and certificates. Store the type and "
               "expiry date only, never document numbers.")

    if "doc_flash" in st.session_state:
        st.success(st.session_state.pop("doc_flash"))

    all_docs = documents.list_documents(company_id)
    window = st.slider("Show documents expiring within (days)", 7, 365, 60, key="doc_window")
    due = documents.due_documents(all_docs, today, window)

    m1, m2, m3 = st.columns(3)
    m1.metric("Expired", sum(1 for d in due if d["days_left"] < 0))
    m2.metric("Expiring soon", sum(1 for d in due if d["days_left"] >= 0))
    m3.metric("Documents tracked", len(all_docs))

    if due:
        table_with_downloads(
            ["Employee", "Document", "Expires", "Days left", "Status", "Note"],
            [[d["name"], d["doc_type"], d["expiry"].isoformat(), d["days_left"],
              d["status"], d["note"]] for d in due],
            f"documents_due_{today.isoformat()}", "C55A11", "")
    elif all_docs:
        st.success("Nothing expires in this period.")
    else:
        st.info("No documents are tracked yet.")

    if DEMO:
        st.info("Adding, renewing and removing documents is turned off in the demo.")
    else:
        far = today + datetime.timedelta(days=365 * documents.MAX_YEARS_AHEAD)
        doc_names = {i: f"{i} - {d['name']}" for i, d in sorted(common.items())}
        add_col, manage_col = st.columns(2)

        with add_col:
            st.markdown("**Add a document**")

            with st.form("doc_add"):
                doc_emp = st.selectbox("Employee", list(doc_names), format_func=doc_names.get)
                doc_kind = st.selectbox("Type", documents.DOC_TYPES)
                doc_expiry = st.date_input("Expiry date",
                                           value=today + datetime.timedelta(days=90),
                                           min_value=documents.EARLIEST, max_value=far)
                doc_note = st.text_input("Note (optional, no ID numbers)", max_chars=100)
                add_go = st.form_submit_button("Add document")

            if add_go:
                try:
                    documents.add_document(company_id, doc_emp, doc_kind, doc_expiry,
                                           doc_note, today)
                except (ValueError, sqlite3.Error) as error:
                    st.error(str(error))
                else:
                    st.session_state["doc_flash"] = "Document added."
                    st.rerun()

        with manage_col:
            st.markdown("**Renew or remove**")

            if not all_docs:
                st.write("Nothing to manage yet.")
            else:
                doc_labels = {d["id"]: f"{d['name']} - {d['doc_type']} "
                                       f"(expires {d['expiry']:%d %b %Y})" for d in all_docs}

                with st.form("doc_manage"):
                    pick = st.selectbox("Document", list(doc_labels), format_func=doc_labels.get)
                    new_expiry = st.date_input("New expiry date (to renew)",
                                               value=today + datetime.timedelta(days=365),
                                               min_value=documents.EARLIEST, max_value=far)
                    sure = st.checkbox("Tick to confirm before removing")
                    b1, b2 = st.columns(2)
                    renew_go = b1.form_submit_button("Renew")
                    remove_go = b2.form_submit_button("Remove")

                if renew_go or remove_go:
                    try:
                        if renew_go:
                            documents.renew_document(company_id, pick, new_expiry, today)
                            message = "Document renewed."
                        elif sure:
                            documents.delete_document(company_id, pick)
                            message = "Document removed."
                        else:
                            raise ValueError("Tick the box to confirm removal.")
                    except (ValueError, sqlite3.Error) as error:
                        st.error(str(error))
                    else:
                        st.session_state["doc_flash"] = message
                        st.rerun()

# ---------- Request a change ----------
with tab_request:
    rules = auth.PLANS[plan]
    now = datetime.datetime.now()
    small = auth.request_terms(company_id, "small", now)

    st.subheader("Request a change")
    st.write(f"Your plan: **{rules['label']}**. "
             f"I reply within **{'1' if rules['priority'] else '3'} working day(s)**, "
             "and no work starts until we agree a price.")

    if small["billing"] == "free":
        small_cost = "included free this month"
    else:
        small_cost = f"Rs {round(auth.SMALL_PRICE * (100 - small['discount_percent']) / 100):,}"

    st.markdown(
        f"- **Small** ({small_cost}): about 2 hours of work, such as an extra field, "
        "a report column or a wording change.\n"
        f"- **Large** (quoted, {rules['discount_percent']}% plan discount): a new screen, "
        "a new kind of data, an integration or user roles.\n\n"
        "I may change the size after reading your request.")

    with st.form("request_form", clear_on_submit=True):
        size = st.radio("Size", list(auth.SIZES), horizontal=True)
        subject = st.text_input("Subject", max_chars=100)
        details = st.text_area("What should change, and why?", max_chars=4000, height=200)
        send_request = st.form_submit_button("Send request", disabled=DEMO)

    if send_request:
        try:
            sent = auth.submit_request(company_id, user["user_id"], subject, details,
                                       size, datetime.datetime.now())
        except ValueError as error:
            st.error(str(error))
        else:
            st.success(f"Request #{sent['id']} sent "
                       f"({'free' if sent['billing'] == 'free' else 'paid, I will send a quote'}).")

            try:
                owner = st.secrets["OWNER_EMAIL"]
            except (KeyError, FileNotFoundError):
                owner = None

            if owner and smtp_settings:
                flags = f"{size}, {sent['billing']}, {sent['discount_percent']}% off" + \
                        (", PRIORITY" if sent["priority"] else "")
                try:
                    digest.send_email(
                        f"[Change request #{sent['id']}] "
                        f"{' '.join((user['company_name'] + ' - ' + subject).split())}",
                        f"{user['company_name']} ({plan}) - {user['email']}\n{flags}\n\n"
                        f"{subject}\n\n{details}\n",
                        [owner], smtp_settings)
                except (smtplib.SMTPException, OSError):
                    st.warning("Your request is saved, but the email copy could not be sent.")

    history = auth.list_requests(company_id)

    if history:
        st.subheader("Your requests")
        st.dataframe(pd.DataFrame(history)[["id", "created_at", "subject", "size",
                                            "billing", "discount_percent", "status"]],
                     hide_index=True)
                                    
# ---------- Manage ----------
with tab_manage:
    if DEMO:
        st.info("Adding, editing, deleting and importing are turned off in the demo.")
        st.stop()  
        st.markdown(
            "### Never miss a birthday or work anniversary\n"
            "Every week you get an email with who is coming up, a ready-to-send "
            "greeting, and a note on whether that person likes public "
            "recognition or a private message.\n\n"
            "- Upload your team from a spreadsheet in a minute\n"
            "- Greetings written for each person, in a tone you choose\n"
            "- Reports, reminders and data checks included\n"
            "- Request changes to fit how your team works\n\n"
            "**Try the demo below. All data here is fake.** "
            "Questions: hrautomation.app@gmail.com")        

    
    st.caption("Changes are saved straight away.")

    # Messages that must survive the page reload after a change
    if "flash" in st.session_state:
        st.success(st.session_state.pop("flash"))

    add_tab, update_tab, delete_tab, import_tab = st.tabs(
        ["Add", "Update", "Delete", "Import from CSV"])

    # ----- Add -----
    with add_tab:
        with st.form("add_form", clear_on_submit=False):
            new_id = st.number_input("Employee ID", min_value=1, max_value=999999,
                                     value=max(common) + 1, step=1)
            new_name = st.text_input("Name")

            col1, col2 = st.columns(2)
            birthday = col1.date_input("Birthday", value=datetime.date(1995, 1, 1),
                                       min_value=datetime.date(1940, 1, 1),
                                       max_value=today)
            joining = col2.date_input("Joining date", value=today,
                                      min_value=datetime.date(1960, 1, 1),
                                      max_value=today)

            col3, col4, col5 = st.columns(3)
            color = col3.text_input("Favorite color")
            snack = col4.text_input("Favorite snack")
            recognition = col5.selectbox("Recognition", employee_store.RECOGNITION_CHOICES)

            col6, col7, col8 = st.columns(3)
            new_department = col6.text_input("Department (optional)")
            new_designation = col7.text_input("Designation (optional)")
            new_status = col8.selectbox("Employment status", database.STATUSES)

            col9, col10 = st.columns(2)
            new_phone = col9.text_input("Phone (optional)")
            new_email = col10.text_input("Email (optional)")

            submitted = st.form_submit_button("Add employee")

        if submitted:
            emp = {
                "id": int(new_id), "name": new_name.strip(),
                "birthday": birthday, "joining_date": joining,
                "color": color.strip(), "snack": snack.strip(),
                "recognition": recognition,
            }
            problems = employee_store.validate_new_employee(emp, set(common), today)

            try:
                emp.update(database.clean_profile({
                    "department": new_department, "designation": new_designation,
                    "phone": new_phone, "email": new_email, "status": new_status}))
            except ValueError as error:
                problems = list(problems) + [str(error)]

            if problems:
                show_errors(problems)
            else:
                try:
                    database.add_employee(emp, company_id=company_id)
                except (ValueError, sqlite3.Error) as error:
                    st.error(f"Could not save: {error}")
                else:
                    st.session_state["flash"] = f"Added {emp['name']} (ID {emp['id']})."
                    clear_data()
                    st.rerun()

    # ----- Update -----
    with update_tab:
        labels = {i: f"{i} - {d['name']}" for i, d in sorted(common.items())}
        emp_id = st.selectbox("Employee", list(labels), format_func=labels.get,
                              key="update_emp")
        details = common[emp_id]

        field_options = {
            "Name": ("Name", "name", config.EMPLOYEE_FILE),
            "Birthday": ("Birthday", "birthday", config.EMPLOYEE_FILE),
            "Joining date": ("Joining_Date", "joining_date", config.EMPLOYEE_FILE),
            "Favorite color": ("Color", "color", config.PREFERENCE_FILE),
            "Favorite snack": ("Snack", "snack", config.PREFERENCE_FILE),
            "Recognition": ("Recognition", "recognition", config.PREFERENCE_FILE),
            "Department": ("Department", "department", None),
            "Designation": ("Designation", "designation", None),
            "Phone": ("Phone", "phone", None),
            "Email": ("Email", "email", None),
            "Employment status": ("Status", "status", None),
        }
        field_label = st.selectbox("Field to change", list(field_options), key="update_field")
        csv_field, dict_field, file_path = field_options[field_label]

        if dict_field in database.PROFILE_FIELDS:
            current = profiles.get(emp_id, {}).get(dict_field, "")
        else:
            current = details[dict_field]

        shown = (date_text(current) if isinstance(current, datetime.date)
                 else (current or "Not provided"))
        st.write(f"Current value: **{shown}**")

        with st.form("update_form", clear_on_submit=False):
            new_value = None

            if dict_field == "birthday":
                earliest, latest = employee_store.birthday_limits(today, details["joining_date"])
                new_value = st.date_input("New birthday", value=min(max(details["birthday"] or latest, earliest), latest),
                                          min_value=earliest, max_value=latest) if earliest <= latest else None
            elif dict_field == "joining_date":
                earliest, latest = employee_store.joining_limits(today, details["birthday"])
                new_value = st.date_input("New joining date", value=min(details["joining_date"] or latest, latest),
                                          min_value=earliest or datetime.date(1960, 1, 1), max_value=latest)
            elif dict_field == "recognition":
                new_value = st.selectbox("New recognition", employee_store.RECOGNITION_CHOICES)
            elif dict_field == "status":
                new_value = st.selectbox("New status", database.STATUSES)
            else:
                new_value = st.text_input("New value").strip()

            save = st.form_submit_button("Update")

        if save:
            if new_value is None:
                st.error("No valid birthday is possible with the current joining date. Fix that first.")
            else:
                if dict_field in database.PROFILE_FIELDS:
                    problem = None      # database.update_field checks these
                elif dict_field == "name":
                    problem = employee_store.check_name(new_value)
                elif dict_field in ("color", "snack"):
                    problem = employee_store.check_preference(new_value, field_label)
                elif dict_field == "recognition":
                    problem = employee_store.check_recognition(new_value)
                elif dict_field == "birthday":
                    problem = employee_store.check_date_in_range(new_value, *employee_store.birthday_limits(today, details["joining_date"]), "Birthday")
                else:
                    problem = employee_store.check_date_in_range(new_value, *employee_store.joining_limits(today, details["birthday"]), "Joining date")

                if problem:
                    st.error(problem)
                else:
                    try:
                        database.update_field(emp_id, dict_field, new_value, company_id=company_id)

                    except (ValueError, sqlite3.Error) as error:
                        st.error(f"Update failed: {error}")
                    else:
                        st.session_state["flash"] = f"Updated {field_label.lower()} for {details['name']}."
                        clear_data()
                        st.rerun()

    # ----- Delete -----
    with delete_tab:
        del_id = st.selectbox("Employee to delete", list(labels), format_func=labels.get,
                              key="delete_emp")
        st.warning(f"This permanently removes {common[del_id]['name']} (ID {del_id}). "
                   "A database backup is created before deletion.")

        with st.form("delete_form"):
            sure = st.checkbox("I understand this cannot be undone from the dashboard")
            typed = st.text_input("Type DELETE to confirm")
            go = st.form_submit_button("Delete employee")

        if go:
            if not sure or typed.strip() != "DELETE":
                st.error("Tick the box and type DELETE exactly to confirm.")
            else:
                try:
                    database.backup_database()
                    database.delete_employee(del_id, company_id=company_id)

                except (OSError, ValueError, sqlite3.Error) as error:
                    st.error(f"Deletion failed: {error}")
                else:
                    st.success("Employee deleted successfully!")
                    clear_data()
                    st.rerun() 
    # ----- Import -----
    with import_tab:
        import_mode = st.radio("What do you want to do?",
                               ["Add new employees", "Update existing employees"],
                               horizontal=True, key="import_mode")

        if import_mode == "Update existing employees":
            st.write("Upload a CSV or Excel (.xlsx) file with an **ID** column plus any "
                     "columns you want to fill in or change, for example **Color, Snack, "
                     "Recognition, Department, Designation, Phone, Email, Status**. "
                     "Empty cells are left as they are. IDs that are not in your data "
                     "are skipped.")

            st.download_button("Download an example file",
                               employee_import.update_template_csv_bytes(),
                               file_name=employee_import.UPDATE_TEMPLATE_NAME,
                               mime="text/csv", key="update_template")

            uploaded_update = st.file_uploader("CSV or Excel file", type=["csv", "xlsx"],
                                               key="update_file")

            if uploaded_update is not None:
                if uploaded_update.size > employee_import.MAX_FILE_BYTES:
                    st.error("That file is larger than 1 MB. Split it into smaller files.")
                else:
                    outcome = employee_import.analyse_update_upload(
                        uploaded_update.getvalue(), uploaded_update.name, common, today)

                    if outcome["fatal"]:
                        st.error(outcome["fatal"])
                    else:
                        accepted, rejected = outcome["accepted"], outcome["rejected"]

                        m1, m2, m3 = st.columns(3)
                        m1.metric("Rows in file", outcome["total"])
                        m2.metric("Ready to update", len(accepted))
                        m3.metric("Will be skipped", len(rejected))

                        if outcome["ignored_columns"]:
                            st.caption("Ignored columns: " +
                                       ", ".join(outcome["ignored_columns"]))

                        if rejected:
                            st.subheader("Rows that will be skipped")
                            headers, rows = employee_import.rejected_rows(rejected)
                            table_with_downloads(headers, rows,
                                                 f"update_skipped_{today.isoformat()}",
                                                 "C00000", "")

                        if accepted:
                            st.subheader("Ready to update")
                            st.dataframe(pd.DataFrame([
                                {"ID": c["id"], "Name": common[c["id"]]["name"],
                                 "Changes": ", ".join(
                                     f"{k}: {v:%Y-%m-%d}" if isinstance(v, datetime.date)
                                     else f"{k}: {v}" for k, v in c["values"].items())}
                                for c in accepted]), hide_index=True)

                            if st.button(f"Update {len(accepted)} employee(s)",
                                         key="update_go"):
                                try:
                                    database.update_employees(accepted, company_id=company_id)
                                except (ValueError, sqlite3.Error) as error:
                                    st.error(f"Update failed, nothing was changed: {error}")
                                else:
                                    st.session_state["flash"] = (
                                        f"Updated {len(accepted)} employee(s).")
                                    clear_data()
                                    st.rerun()
                        else:
                            st.info("No valid rows to update.")
        else:
            st.write("Upload a CSV or Excel (.xlsx) file with **ID, Name, Birthday, "
                     "Joining_Date** (required) and **Department, Designation, Phone, Email, "
                     "Status, Color, Snack, Recognition** (optional). Dates can be YYYY-MM-DD "
                     "or DD/MM/YYYY. IDs that already exist are skipped, never overwritten. "
                     "To fill in preferences or other details for people you have "
                     "already added, choose **Update existing employees** above.")

            st.download_button("Download an example file",
                               employee_import.template_csv_bytes(),
                               file_name=employee_import.TEMPLATE_NAME, mime="text/csv")

            uploaded = st.file_uploader("CSV or Excel file", type=["csv", "xlsx"],
                                        key="import_file")

            if uploaded is not None:
                if uploaded.size > employee_import.MAX_FILE_BYTES:
                    st.error("That file is larger than 1 MB. Split it into smaller files.")
                else:
                    outcome = employee_import.analyse_upload(uploaded.getvalue(), uploaded.name,
                                                             set(common), today)

                    if outcome["fatal"]:
                        st.error(outcome["fatal"])
                    else:
                        accepted, rejected = outcome["accepted"], outcome["rejected"]

                        m1, m2, m3 = st.columns(3)
                        m1.metric("Rows in file", outcome["total"])
                        m2.metric("Ready to import", len(accepted))
                        m3.metric("Will be skipped", len(rejected))

                        if outcome["ignored_columns"]:
                            st.caption("Ignored columns: " + ", ".join(outcome["ignored_columns"]))

                        if rejected:
                            st.subheader("Rows that will be skipped")
                            headers, rows = employee_import.rejected_rows(rejected)
                            table_with_downloads(headers, rows,
                                                 f"import_skipped_{today.isoformat()}",
                                                 "C00000", "")

                        if accepted:
                            st.subheader("Ready to import")
                            st.dataframe(pd.DataFrame([
                                {"ID": e["id"], "Name": e["name"],
                                 "Department": e.get("department", ""),
                                 "Designation": e.get("designation", ""),
                                 "Status": e.get("status", "Active"),
                                 "Birthday": e["birthday"].isoformat(),
                                 "Joining date": e["joining_date"].isoformat(),
                                 "Phone": e.get("phone", ""), "Email": e.get("email", ""),
                                 "Color": e["color"], "Snack": e["snack"],
                                 "Recognition": e["recognition"]}
                                for e in accepted]), hide_index=True)

                            if st.button(f"Import {len(accepted)} employee(s)"):
                                try:
                                    database.add_employees(accepted, company_id=company_id)
                                except (ValueError, sqlite3.Error) as error:
                                    st.error(f"Import failed: {error}")
                                else:
                                    st.session_state["flash"] = (
                                        f"Imported {len(accepted)} employee(s).")
                                    clear_data()
                                    st.rerun()
                        else:
                            st.info("No valid rows to import.")