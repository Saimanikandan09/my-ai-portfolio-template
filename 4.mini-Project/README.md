# Attendance Shortfall Alert System (AI-46)

A Streamlit app for class advisors. Upload an attendance CSV to see who is below 75%, how many classes each student needs, and a ready-to-read message for the student and the parent.

**Live app:** _https://my-ai-portfolio-template-j5xkaxkchcqvbtd3wrpzkg.streamlit.app/

## Problem and dataset source

Advisors often find attendance shortfalls too late to fix them. This app finds them early and separates students who can still reach 75% from those who cannot.

`data/attendance.csv` is **synthetic**. `data/generate_sample.py` creates it: 90 rows, 30 made-up student IDs, 3 sections and 5 subjects. It contains no real people.

| Column | Meaning |
|---|---|
| student_id | Unique ID |
| section | Class section |
| subject | Subject |
| classes_held | Classes conducted so far |
| classes_attended | Classes attended |
| remaining_classes | Classes left in the semester |

## The formula

To reach 75% after attending the next `x` classes in a row:

    (attended + x) / (held + x) >= 75 / 100
    x = (75 * held - 100 * attended) / 25, rounded up

Example: 26 of 40 is 65%. `(3000 - 2600) / 25 = 16`. Check: 42 of 56 = 75%.

- **Recoverable:** x is no more than the remaining classes.
- **Not recoverable:** x is more than the remaining classes.
- **On track:** 75% or above. Exactly 75% is on track.
- **Not started:** no classes held yet.

The app also shows how many of the remaining classes a student must attend to **finish** the semester at 75%. In the example, with 20 classes left, that is 19. A student who attends 16 and then stops would drop below 75% again.

Percentages are rounded down to one decimal, so 74.96% is never shown as 75.0%.

### Five hand-checked cases (`tests/test_attendance.py`)

| Held | Attended | Remaining | Working | Needed | Status |
|---|---|---|---|---|---|
| 40 | 26 | 20 | (3000 - 2600) / 25 | 16 | Recoverable |
| 40 | 30 | 20 | (3000 - 3000) / 25 | 0 | On track |
| 40 | 25 | 20 | (3000 - 2500) / 25 | 20 | Recoverable (exactly enough left) |
| 40 | 22 | 8 | (3000 - 2200) / 25 | 32 | Not recoverable |
| 0 | 0 | 20 | none held | 0 | Not started |

## AI workflow and prompts

1. pandas and plain Python calculate every number (`attendance.py`).
2. Code builds the sentences that hold the numbers, such as "You need to attend the next 16 classes in a row to reach 75%."
3. Groq receives only the subject, status and those sentences. For the HOD summary it receives section totals only.
4. The AI writes a supportive message around those sentences.
5. Code checks the draft (`ai.py`). It refuses a draft that changes a key sentence, adds a number the app did not calculate, or uses a threatening word. It retries once, then shows an error.

| Prompt | Used for |
|---|---|
| `prompts/student_alert_v1.txt` | Student alert |
| `prompts/student_alert_v2.txt` | Student alert, for the prompt-change test |
| `prompts/parent_message_v1.txt` | Parent message |
| `prompts/hod_summary_v1.txt` | HOD summary |

## Model

`openai/gpt-oss-120b` on Groq. To use another model, set `GROQ_MODEL`. Groq retires models from time to time, so check https://console.groq.com/docs/deprecations if the app says the model is not available.

## Run it

    pip install -r requirements.txt
    cp .env.example .env        # Windows: copy .env.example .env
    # paste your key after GROQ_API_KEY= in .env
    streamlit run app.py

Run the tests (no key needed):

    pip install -r requirements-dev.txt
    pytest

## Deploy

1. Push this folder to GitHub. `.env` is already in `.gitignore`.
2. On Streamlit Community Cloud, create an app from the repo with `app.py` as the main file.
3. In the app's Secrets, add `GROQ_API_KEY = "your key"`.
4. Open the app, turn on the sample data and draft one message.

## Test results

See [test-log.md](test-log.md). _Add a one-line result here after you run the live AI tests._

## Improvement and re-test

_Fill this in from the last section of test-log.md: what changed, the result before and after, and whether it helped._

## Responsible AI checks

- **Privacy:** only the six required columns are kept. Names, phone numbers and emails in an upload are dropped. Student IDs are added by code after the AI replies, so Groq never receives them.
- **Accuracy:** the AI cannot supply a number. Drafts with an unknown number are refused.
- **Tone:** the prompts ask for support, and code refuses common threatening words. A word list cannot catch every unkind sentence.
- **Human review:** the app never sends a message. The advisor reads each one first.
- **Limits:** the app does not know about medical leave or condonation rules. Check these before telling a student that 75% is out of reach.
