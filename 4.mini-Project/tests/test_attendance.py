import pandas as pd
import pytest

import attendance as a

HEADER = "student_id,section,subject,classes_held,classes_attended,remaining_classes\n"


# The 5 hand-checked cases. Formula: needed = (75*held - 100*attended) / 25, rounded up.
@pytest.mark.parametrize("held, attended, remaining, needed, status", [
    (40, 26, 20, 16, a.RECOVERABLE),      # 65%.   (3000-2600)/25 = 16. Check: 42/56 = 75%
    (40, 30, 20, 0, a.ON_TRACK),          # Exactly 75%. (3000-3000)/25 = 0
    (40, 25, 20, 20, a.RECOVERABLE),      # 62.5%. (3000-2500)/25 = 20, and 20 are left. Check: 45/60 = 75%
    (40, 22, 8, 32, a.NOT_RECOVERABLE),   # 55%.   (3000-2200)/25 = 32, only 8 left. Best: 30/48 = 62.5%
    (0, 0, 20, 0, a.NOT_STARTED),         # No classes held: no percentage, no divide-by-zero
])
def test_five_hand_checked_cases(held, attended, remaining, needed, status):
    assert a.classes_needed(held, attended) == needed
    assert a.status(held, attended, remaining) == status


def test_formulas_match_counting_one_class_at_a_time():
    """Independent check: add classes one by one instead of using the formula."""
    for held in range(1, 41):
        for attended in range(held + 1):
            x = 0
            while 4 * (attended + x) < 3 * (held + x):
                x += 1
            assert a.classes_needed(held, attended) == x
            for left in (0, 1, 7, 20):
                y = 0
                while 4 * (attended + y) < 3 * (held + left):
                    y += 1
                assert a.needed_by_semester_end(held, attended, left) == y
                below = 4 * attended < 3 * held
                assert (a.status(held, attended, left) == a.RECOVERABLE) == (below and x <= left)
                assert (a.status(held, attended, left) == a.NOT_RECOVERABLE) == (below and y > left)


def test_percent_never_rounds_up_to_the_requirement():
    assert a.percent(7496, 10000) == 74.9
    assert a.percent(0, 0) is None


@pytest.mark.parametrize("raw, words", [
    (b"", "empty"), (b"  \n", "empty"), (HEADER.encode(), "no data rows"),
    (b"name,age\nA,3\n", "Missing column"), (b"\xff\xfe\x00\x81", "could not be read"),
])
def test_bad_files_give_a_clear_error(raw, words):
    with pytest.raises(a.DataError, match=words):
        a.load_csv(raw)


def test_bad_rows_are_reported_not_used():
    raw = HEADER + ("S1,A,DBMS,40,26,20\nS2,A,DBMS,40,41,20\nS3,A,DBMS,x,1,2\nS4,A,DBMS,40,-1,2\n"
                    "S5,A,DBMS,10,5,2\nS5,A,DBMS,10,6,2\n,A,DBMS,10,6,2\nS7,A,DBMS,10.5,6,2\n")
    good, bad, _ = a.load_csv(raw.encode())
    assert good["student_id"].tolist() == ["S1"]
    assert bad["csv_row"].tolist() == [3, 4, 5, 6, 7, 8, 9]


def test_extra_columns_are_dropped():
    raw = HEADER.strip() + ",parent_phone\n001,A,DBMS,40,26,20,9999999999\n"
    good, _, ignored = a.load_csv(raw.encode())
    assert ignored == ["parent_phone"] and "parent_phone" not in good
    assert good["student_id"][0] == "001"  # leading zeros kept


def test_section_totals():
    raw = HEADER + "S1,A,DBMS,40,26,20\nS1,A,OS,40,22,8\nS2,A,DBMS,40,30,20\nS2,A,New,0,0,20\n"
    f = a.section_facts(a.analyse(a.load_csv(raw.encode())[0]), "A")
    assert (f["students"], f["students_at_risk_in_any_subject"]) == (2, 1)
    assert (f["recoverable_cases"], f["not_recoverable_cases"]) == (1, 1)
    assert f["section_attendance_pct"] == 65.0  # 78 of 120
    assert f["subjects_not_started"] == ["New"]


def test_export_stops_spreadsheet_formulas():
    assert b"'=1+1" in a.to_csv(pd.DataFrame({"student_id": ["=1+1"]}))
