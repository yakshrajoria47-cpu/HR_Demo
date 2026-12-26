import pandas as pd
import streamlit as st

import database
import employee_import
import sqlite3


def welcome(company_id, today):
    st.subheader("Welcome! Let's add your employees")
    st.write("Upload a CSV with **ID, Name, Birthday, Joining_Date** (required) and "
             "**Color, Snack, Recognition** (optional). Dates can be YYYY-MM-DD or "
             "DD/MM/YYYY.")

    st.download_button("Download an example file", employee_import.template_csv_bytes(),
                       file_name=employee_import.TEMPLATE_NAME, mime="text/csv")

    uploaded = st.file_uploader("CSV file", type=["csv"], key="welcome_file")

    if uploaded is None:
        return

    if uploaded.size > employee_import.MAX_FILE_BYTES:
        st.error("That file is larger than 1 MB. Split it into smaller files.")
        return

    outcome = employee_import.analyse_import(uploaded.getvalue(), set(), today)

    if outcome["fatal"]:
        st.error(outcome["fatal"])
        return

    accepted, rejected = outcome["accepted"], outcome["rejected"]
    st.write(f"**{len(accepted)}** ready to import, **{len(rejected)}** will be skipped.")

    if rejected:
        headers, rows = employee_import.rejected_rows(rejected)
        st.dataframe(pd.DataFrame(rows, columns=headers), hide_index=True)

    if accepted and st.button(f"Import {len(accepted)} employee(s)"):
        try:
            database.add_employees(accepted, company_id=company_id)
        except (ValueError, sqlite3.Error) as error:
            st.error(f"Import failed, nothing was saved: {error}")
        else:
            st.cache_data.clear()
            st.rerun()