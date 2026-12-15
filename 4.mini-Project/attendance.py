"""Attendance calculations. Every number shown in the app or sent to the AI comes from here."""
import io

import pandas as pd

REQUIRED_PCT = 75
TEXT_COLUMNS = ["student_id", "section", "subject"]
COUNT_COLUMNS = ["classes_held", "classes_attended", "remaining_classes"]
COLUMNS = TEXT_COLUMNS + COUNT_COLUMNS

NOT_STARTED = "Not started"
ON_TRACK = "On track"
RECOVERABLE = "Recoverable"
NOT_RECOVERABLE = "Not recoverable"
AT_RISK = [RECOVERABLE, NOT_RECOVERABLE]


class DataError(ValueError):
    """The file cannot be used. The message is shown to the user."""


def _ceil_div(a, b):
    """Round a / b up using whole numbers only, so there are no decimal rounding errors."""
    return -(-a // b)


def classes_needed(held: int, attended: int) -> int:
    """Classes to attend in a row, starting now, to reach 75%.

    Solve (attended + x) / (held + x) >= 75/100 for x:
        x >= (75 * held - 100 * attended) / 25      (the same as 3 * held - 4 * attended)
    """
    gap = REQUIRED_PCT * held - 100 * attended
    return max(0, _ceil_div(gap, 100 - REQUIRED_PCT))


def needed_by_semester_end(held: int, attended: int, remaining: int) -> int:
    """How many of the remaining classes to attend to finish the semester at 75%."""
    target = _ceil_div(REQUIRED_PCT * (held + remaining), 100)
    return max(0, target - attended)


def percent(attended: int, held: int) -> float | None:
    """Attendance %, rounded DOWN to 1 decimal so 74.96% is never displayed as 75.0%."""
    return None if held == 0 else (attended * 1000 // held) / 10


def status(held: int, attended: int, remaining: int) -> str:
    if held == 0:
        return NOT_STARTED
    if 100 * attended >= REQUIRED_PCT * held:
        return ON_TRACK
    return RECOVERABLE if classes_needed(held, attended) <= remaining else NOT_RECOVERABLE


def load_csv(raw: bytes) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """Return (valid rows, rejected rows with a reason, ignored column names)."""
    if not raw.strip():
        raise DataError("This file is empty. Upload a CSV that has a header row and data.")
    try:
        df = pd.read_csv(io.BytesIO(raw), dtype=str, encoding="utf-8-sig", skipinitialspace=True)
    except UnicodeDecodeError:
        raise DataError("This file could not be read as text. Save it as 'CSV UTF-8' and try again.") from None
    except (pd.errors.ParserError, pd.errors.EmptyDataError):
        raise DataError("This file is not a valid CSV. Check it in Excel, then save it as CSV again.") from None

    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = [c for c in COLUMNS if c not in df.columns]
    if missing:
        raise DataError(f"Missing column(s): {', '.join(missing)}. The file needs: {', '.join(COLUMNS)}.")
    if any((df.columns == c).sum() > 1 for c in COLUMNS):
        raise DataError("A required column appears more than once. Keep one copy of each column.")
    if df.empty:
        raise DataError("This file has column names but no data rows.")

    # Anything else (names, phone numbers, emails) is dropped here and never reaches a prompt.
    ignored = [c for c in df.columns if c not in COLUMNS]
    df = df[COLUMNS].copy()
    df.insert(0, "csv_row", range(2, len(df) + 2))

    for c in TEXT_COLUMNS:
        df[c] = df[c].fillna("").str.strip()
    numbers = df[COUNT_COLUMNS].apply(pd.to_numeric, errors="coerce")
    whole = (numbers.notna() & (numbers >= 0) & (numbers <= 10_000) & (numbers % 1 == 0)).all(axis=1)

    reason = pd.Series("", index=df.index)
    reason[df.duplicated(["student_id", "subject"], keep=False)] = "Same student and subject appear more than once"
    reason[numbers["classes_attended"] > numbers["classes_held"]] = "Attended is more than held"
    reason[~whole] = "Counts must be whole numbers, 0 or more"
    reason[(df[TEXT_COLUMNS] == "").any(axis=1)] = "Student ID, section or subject is blank"

    rejected = df[reason != ""].assign(reason=reason[reason != ""])
    good = df[reason == ""].drop(columns="csv_row").reset_index(drop=True)
    if good.empty:
        raise DataError(f"No usable rows. First problem, row {rejected.iloc[0]['csv_row']}: {rejected.iloc[0]['reason']}.")
    good[COUNT_COLUMNS] = good[COUNT_COLUMNS].apply(pd.to_numeric).astype(int)
    return good, rejected, ignored


def analyse(df: pd.DataFrame) -> pd.DataFrame:
    """Add attendance %, classes needed and status to each student-subject row."""
    out = df.copy()
    rows = list(zip(out["classes_held"].tolist(), out["classes_attended"].tolist(), out["remaining_classes"].tolist()))
    out["attendance_pct"] = pd.Series([percent(a, h) for h, a, _ in rows], index=out.index, dtype="float64")
    out["classes_needed"] = [classes_needed(h, a) for h, a, _ in rows]
    out["needed_by_semester_end"] = [needed_by_semester_end(h, a, r) for h, a, r in rows]
    out["best_possible_pct"] = pd.Series([percent(a + r, h + r) for h, a, r in rows], index=out.index, dtype="float64")
    out["status"] = [status(*row) for row in rows]
    return out


def section_facts(df: pd.DataFrame, section: str) -> dict:
    """Totals for one section, calculated with pandas. Contains no student IDs."""
    d = df[df["section"] == section]
    started = d[d["classes_held"] > 0]
    risk = d[d["status"].isin(AT_RISK)]
    subjects = []
    for name, g in started.groupby("subject"):
        subjects.append({
            "subject": name,
            "attendance_pct": percent(int(g["classes_attended"].sum()), int(g["classes_held"].sum())),
            "recoverable": int((g["status"] == RECOVERABLE).sum()),
            "not_recoverable": int((g["status"] == NOT_RECOVERABLE).sum()),
        })
    subjects.sort(key=lambda s: s["attendance_pct"])
    return {
        "section": section,
        "required_pct": REQUIRED_PCT,
        "students": int(d["student_id"].nunique()),
        "students_at_risk_in_any_subject": int(risk["student_id"].nunique()),
        "recoverable_cases": int((d["status"] == RECOVERABLE).sum()),
        "not_recoverable_cases": int((d["status"] == NOT_RECOVERABLE).sum()),
        "section_attendance_pct": percent(int(started["classes_attended"].sum()), int(started["classes_held"].sum())),
        "subjects_lowest_first": subjects,
        "subjects_not_started": sorted(set(d["subject"]) - set(started["subject"])),
    }


def to_csv(df: pd.DataFrame) -> bytes:
    """CSV that opens cleanly in Excel. Text starting with = + - @ is stopped from running as a formula."""
    safe = df.copy()
    for c in safe.columns:
        if not pd.api.types.is_numeric_dtype(safe[c]):
            safe[c] = safe[c].map(lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@" and v else v)
    return safe.to_csv(index=False).encode("utf-8-sig")
