# Test log

## 1. Automated tests

Run with `pytest` on 15 December 2026 (Python 3.13): **40 passed, 0 failed.**

These cover the formula (including the 5 hand-checked cases), bad files, filters, and the AI checks. They use a **fake** AI reply, so they do not show how well the real model writes.

## 2. Live AI tests

**Not run yet.** These need a Groq API key. Use the sample data, run each one, then fill in the last two columns with what really happened.

Pass means: the expected numbers appear, the tone is supportive, and nothing is invented.

| # | Input | Expected | Pass / Fail | Notes |
|---|---|---|---|---|
| 1 | S001, DBMS, student message | 26 of 40 (65.0%), next **16** classes, 19 of the 20 remaining | | |
| 2 | S001, DBMS, parent message | Same numbers, formal tone, "your ward" | | |
| 3 | S003, DBMS, student message | 29 of 40 (72.5%), next **4** classes, 16 of the 20 remaining | | |
| 4 | S004, DBMS, student message | 25 of 40 (62.5%), next **20** classes, 20 of the 20 remaining | | |
| 5 | S021, Operating Systems, student message | 22 of 40 (55.0%), would take **32**, only 8 remain, best possible 62.5% | | |
| 6 | S021, Operating Systems, parent message | Same numbers, invites contact, no promises | | |
| 7 | S002, DBMS (edge case: exactly 75%) | On track in "All data", **not** offered in Messages | | |
| 8 | Career Skills (edge case: zero classes held) | "Not started", no percentage, no crash | | |
| 9 | HOD summary, Section A | 6 of 10 at risk, 10 recoverable, 3 not recoverable, DBMS lowest at 71.2% | | |
| 10 | HOD summary, Section C | 3 of 10 at risk, 1 recoverable, 4 not recoverable, Career Skills not started | | |
| 11 | Wrong API key in `.env`, then draft a message | "Groq rejected the API key", no crash | | |
| 12 | CSV without the `subject` column | "Missing column(s): subject" | | |

## 3. One prompt change

**Not run yet.**

- **Change:** rule 5 of the student prompt. v1 asks for general encouragement. v2 asks for a friendly opening, then the numbers, then one small step for this week.
- **How to switch:** in `ai.py`, change `student_alert_v1.txt` to `student_alert_v2.txt`, then restart the app.
- **Compare:** run tests 1, 3 and 4 with each version. Rule 5 only affects recoverable students.

| Test | v1: accepted? | v1: how helpful (1 to 5) | v2: accepted? | v2: how helpful (1 to 5) |
|---|---|---|---|---|
| 1 | | | | |
| 3 | | | | |
| 4 | | | | |

**Did it help?** _Write what you saw, even if v2 was no better or was worse._
