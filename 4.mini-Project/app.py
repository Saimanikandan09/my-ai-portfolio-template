import hashlib
import os
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

import ai
import attendance as att

load_dotenv()
st.set_page_config(page_title="Attendance Shortfall Alerts", page_icon="📋", layout="wide")
SAMPLE = Path(__file__).parent / "data" / "attendance.csv"
MAX_DRAFTS = 10

LABELS = {
    "student_id": "Student ID", "section": "Section", "subject": "Subject",
    "classes_held": "Held", "classes_attended": "Attended", "remaining_classes": "Remaining",
    "attendance_pct": st.column_config.NumberColumn("Attendance", format="%.1f%%"),
    "classes_needed": st.column_config.NumberColumn(
        "Classes needed", help="Classes to attend in a row, starting now, to reach 75%"),
    "needed_by_semester_end": st.column_config.NumberColumn(
        "To finish at 75%", help="How many of the remaining classes to attend to finish the semester at 75%"),
    "best_possible_pct": st.column_config.NumberColumn(
        "Best possible", format="%.1f%%", help="Attendance if every remaining class is attended"),
    "status": "Status", "csv_row": "CSV row", "reason": "Problem",
}


def colour_status(value):
    return {att.RECOVERABLE: "background-color:#FFE8B3;color:#5C3D00",
            att.NOT_RECOVERABLE: "background-color:#F9CFCB;color:#7A1512",
            att.ON_TRACK: "background-color:#CDEBD6;color:#12492A"}.get(value, "")


def show_table(df):
    order = ["student_id", "section", "subject", "attendance_pct", "status", "classes_needed", "remaining_classes",
             "needed_by_semester_end", "best_possible_pct", "classes_held", "classes_attended"]
    st.dataframe(df[order].style.map(colour_status, subset=["status"]), column_config=LABELS,
                 hide_index=True, width="stretch")


def get_client():
    """Return a Groq client, or show what is missing and return None."""
    key = ai.get_setting("GROQ_API_KEY", st.secrets)
    if not key:
        st.error("No Groq API key found. Add GROQ_API_KEY to .env, or to the app's Secrets on Streamlit Cloud.")
        return None
    return ai.make_client(key)


st.title("Attendance Shortfall Alert System")
st.caption("Find students below 75% attendance, see how many classes they need, and draft a message.")

# ---------- 1. Data ----------
with st.sidebar:
    st.header("Attendance file")
    upload = st.file_uploader("Upload a CSV", type="csv")
    use_sample = st.toggle("Use the sample data", value=False, disabled=upload is not None)
    st.caption("Columns needed: " + ", ".join(att.COLUMNS))

if upload is not None:
    raw = upload.getvalue()
elif use_sample:
    raw = SAMPLE.read_bytes()
else:
    st.info("Upload an attendance CSV from the sidebar, or turn on the sample data.")
    st.stop()

try:
    valid, rejected, ignored = att.load_csv(raw)
except att.DataError as e:
    st.error(str(e))
    st.stop()

# Drafts belong to one file. A different file clears them.
file_hash = hashlib.sha256(raw).hexdigest()
if st.session_state.get("file_hash") != file_hash:
    st.session_state.update(file_hash=file_hash, drafts={}, summaries={})
drafts, summaries = st.session_state.drafts, st.session_state.summaries

if len(rejected):
    st.warning(f"{len(rejected)} row(s) have problems and are left out of every total below.")
    with st.expander("See the rows to fix"):
        st.dataframe(rejected, column_config=LABELS, hide_index=True, width="stretch")
if ignored:
    st.info(f"{len(ignored)} extra column(s) ignored and never sent to the AI: {', '.join(ignored)}")

data = att.analyse(valid)

# ---------- 2. Filters ----------
with st.sidebar:
    st.header("Filters")
    sections = st.multiselect("Section", sorted(data["section"].unique()), placeholder="All sections")
    subjects = st.multiselect("Subject", sorted(data["subject"].unique()), placeholder="All subjects")
    MODEL = ai.get_setting("GROQ_MODEL", st.secrets) or ai.DEFAULT_MODEL
    st.caption(f"AI model: {MODEL}")

view = data
if sections:
    view = view[view["section"].isin(sections)]
if subjects:
    view = view[view["subject"].isin(subjects)]
risk = view[view["status"].isin(att.AT_RISK)].sort_values(["attendance_pct", "student_id"])

cols = st.columns(4)
cols[0].metric("Students", view["student_id"].nunique())
cols[1].metric("Students at risk", risk["student_id"].nunique(), help="Below 75% in at least one subject")
cols[2].metric("Recoverable cases", int((risk["status"] == att.RECOVERABLE).sum()),
               help="A case is one student in one subject")
cols[3].metric("Not recoverable cases", int((risk["status"] == att.NOT_RECOVERABLE).sum()),
               help="Cannot reach 75% even by attending every remaining class")

tab_risk, tab_messages, tab_hod, tab_data = st.tabs(["At-risk students", "Messages", "HOD summary", "All data"])

# ---------- 3. At-risk table ----------
with tab_risk:
    if view.empty:
        st.info("No rows match these filters.")
    elif risk.empty:
        st.success("No one is below 75% in this selection.")
    else:
        chosen = st.segmented_control("Show", att.AT_RISK, selection_mode="multi", default=att.AT_RISK)
        table = risk[risk["status"].isin(chosen)]
        show_table(table)
        export_slot = st.container()  # filled after drafting, so the file includes new messages

# ---------- 4. Messages ----------
with tab_messages:
    if risk.empty:
        st.info("There are no at-risk students in this selection, so there is nothing to draft.")
    else:
        by_key = {(r["student_id"], r["subject"]): r for r in risk.to_dict("records")}
        left, right = st.columns([3, 1], vertical_alignment="bottom")
        picked = left.multiselect(
            f"Students to write to (up to {MAX_DRAFTS} at a time)", list(by_key), max_selections=MAX_DRAFTS,
            format_func=lambda k: f"{k[0]} · {k[1]} · {by_key[k]['attendance_pct']}% · {by_key[k]['status']}")
        kinds = right.segmented_control("Write to", ["student", "parent"], selection_mode="multi",
                                        default=["student", "parent"], format_func=str.capitalize)
        if st.button("Draft messages", type="primary", disabled=not (picked and kinds)):
            if client := get_client():
                jobs = [(k, kind) for k in picked for kind in kinds]
                bar = st.progress(0.0, "Drafting messages")
                for i, (k, kind) in enumerate(jobs, 1):
                    try:
                        drafts[(*k, kind)] = ai.draft_message(client, MODEL, by_key[k], kind)
                    except ai.AIError as e:
                        st.error(f"{k[0]}, {k[1]}, {kind} message: {e}")
                    bar.progress(i / len(jobs), "Drafting messages")
                bar.empty()

        ready = [k for k in by_key if any((*k, kind) in drafts for kind in ("student", "parent"))]
        if ready:
            st.caption("Read each message before you send it. The app does not send anything.")
        for k in ready:
            r = by_key[k]
            with st.container(border=True):
                st.markdown(f"**{k[0]}** · {r['status']} · attended {r['classes_attended']} of {r['classes_held']}, "
                            f"{r['remaining_classes']} remaining, classes needed: **{r['classes_needed']}**")
                for col, kind in zip(st.columns(2), ("student", "parent")):
                    if text := drafts.get((*k, kind)):
                        col.caption(f"{kind.capitalize()} message")
                        col.code(text, language=None, wrap_lines=True)

        if drafts:
            out = pd.DataFrame([{"student_id": s, "subject": c, "message_for": kind, "message": text}
                                for (s, c, kind), text in drafts.items()])
            st.download_button("Download all messages as CSV", att.to_csv(out), "messages.csv", "text/csv")

if not risk.empty:
    export = table.copy()
    for kind in ("student", "parent"):
        export[f"{kind}_message"] = [drafts.get((s, c, kind), "") for s, c in zip(export["student_id"], export["subject"])]
    export_slot.download_button("Download this table as CSV", att.to_csv(export), "at_risk_students.csv", "text/csv",
                                    help="Includes any messages you have drafted")

# ---------- 5. HOD summary ----------
with tab_hod:
    section = st.selectbox("Section", sorted(data["section"].unique()))
    facts = att.section_facts(data, section)
    st.caption("Covers the whole section. The sidebar filters do not apply here.")
    if facts["section_attendance_pct"] is None:
        st.info("No classes have been held for this section yet, so there is nothing to summarise.")
    else:
        st.dataframe(pd.DataFrame(facts["subjects_lowest_first"]), hide_index=True, width="stretch", column_config={
            "subject": "Subject", "attendance_pct": st.column_config.NumberColumn("Attendance", format="%.1f%%"),
            "recoverable": "Recoverable", "not_recoverable": "Not recoverable"})
        if st.button("Write HOD summary", type="primary"):
            if client := get_client():
                try:
                    with st.spinner("Writing the summary"):
                        summaries[section] = ai.draft_hod_summary(client, MODEL, facts)
                except ai.AIError as e:
                    st.error(str(e))
        if section in summaries:
            st.code(summaries[section], language=None, wrap_lines=True)
            st.download_button("Download summary", summaries[section], f"hod_summary_{section}.txt", "text/plain")

# ---------- 6. All data ----------
with tab_data:
    st.subheader("Uploaded data")
    st.dataframe(valid, column_config=LABELS, hide_index=True, width="stretch")
    st.subheader("With calculations")
    show_table(view)
