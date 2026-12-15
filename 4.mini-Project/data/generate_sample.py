"""Creates data/attendance.csv: synthetic data, 30 students x 3 subjects = 90 rows. No real people."""
import random
from pathlib import Path

import pandas as pd

random.seed(46)
# section: {subject: (classes held, classes remaining)}
PLAN = {
    "A": {"DBMS": (40, 20), "Operating Systems": (36, 24), "Mathematics": (44, 16)},
    "B": {"DBMS": (38, 22), "Computer Networks": (32, 18), "Mathematics": (42, 18)},
    "C": {"Operating Systems": (40, 8), "Computer Networks": (48, 12), "Career Skills": (0, 20)},
}
# Rows fixed by hand so the test log has known cases.
FIXED = {
    ("S001", "DBMS"): 26,               # 65%: needs 16, recoverable
    ("S002", "DBMS"): 30,               # exactly 75%: on track
    ("S003", "DBMS"): 29,               # 72.5%: needs 4
    ("S004", "DBMS"): 25,               # 62.5%: needs 20, has exactly 20 left
    ("S005", "DBMS"): 24,               # 60%: needs 24, has 20 left
    ("S021", "Operating Systems"): 22,  # 55%: needs 32, has 8 left
}
rows, n = [], 0
for section, subjects in PLAN.items():
    for _ in range(10):
        n += 1
        sid, habit = f"S{n:03d}", random.choice([0.94, 0.9, 0.87, 0.84, 0.8, 0.74, 0.66])
        for subject, (held, remaining) in subjects.items():
            rate = min(1, max(0.4, random.gauss(habit, 0.05)))
            rows.append([sid, section, subject, held, FIXED.get((sid, subject), round(held * rate)), remaining])

pd.DataFrame(rows, columns=["student_id", "section", "subject", "classes_held", "classes_attended",
                            "remaining_classes"]).to_csv(Path(__file__).with_name("attendance.csv"), index=False)
