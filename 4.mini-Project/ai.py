"""Groq calls. The AI writes wording only; code supplies the numbers and checks them afterwards."""
import json
import os
import re
from pathlib import Path

import groq

from attendance import RECOVERABLE, REQUIRED_PCT

DEFAULT_MODEL = "openai/gpt-oss-120b"
PROMPT_DIR = Path(__file__).parent / "prompts"
PROMPTS = {
    "student": "student_alert_v1.txt",  # change to student_alert_v2.txt for the prompt-change test
    "parent": "parent_message_v1.txt",
    "hod": "hod_summary_v1.txt",
}
THREATS = re.compile(
    r"\b(detain\w*|debar\w*|barred|disciplinary|punish\w*|penalt\w*|fail\w*|consequences?|"
    r"strict action|final warning|last chance|not be (?:allowed|permitted))\b", re.I)
WORD_NUMBERS = re.compile(
    r"\b(three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
    r"seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)\b", re.I)


class AIError(Exception):
    """The draft could not be produced. The message is shown to the user."""


def make_client(api_key: str):
    return groq.Groq(api_key=api_key, timeout=30, max_retries=2)


def _classes(n: int) -> str:
    return f"{n} class" if n == 1 else f"{n} classes"


def key_sentences(row: dict, audience: str) -> list[str]:
    """Sentences that hold the exact numbers. The AI must copy them word for word."""
    you = audience == "student"
    who, have, need = ("You", "have", "need") if you else ("Your ward", "has", "needs")
    held, attended, remaining = row["classes_held"], row["classes_attended"], row["remaining_classes"]
    out = [f"{who} {have} attended {attended} of {_classes(held)} ({row['attendance_pct']}%), "
           f"which is below the required {REQUIRED_PCT}%."]
    if row["status"] == RECOVERABLE:
        n = row["classes_needed"]
        run = "the next 1 class" if n == 1 else f"the next {n} classes in a row"
        out.append(f"{who} {need} to attend {run} to reach {REQUIRED_PCT}%.")
        out.append(f"To finish the semester at {REQUIRED_PCT}% or above, {who.lower()} {need} to attend at least "
                   f"{row['needed_by_semester_end']} of the {remaining} remaining {'class' if remaining == 1 else 'classes'}.")
    else:
        n = row["classes_needed"]
        left = {0: "there are no classes left", 1: "only 1 class remains"}.get(remaining, f"only {remaining} classes remain")
        out.append(f"Reaching {REQUIRED_PCT}% would take {_classes(n)} in a row, but {left} this semester.")
        if remaining:
            every = "that class" if remaining == 1 else f"all {remaining} remaining classes"
            out.append(f"Attending {every} would bring attendance to {row['best_possible_pct']}%, "
                       f"which is still below {REQUIRED_PCT}%.")
    return out


def _squash(text: str) -> str:
    text = text.translate(str.maketrans({"’": "'", " ": " ", " ": " ", "‑": "-"}))
    return re.sub(r"\s+", " ", text).strip()


def _numbers(text: str) -> set[float]:
    return {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))}


def find_problem(body, required: list[str], allowed_source: str, names: list[str]) -> str | None:
    """Return why a draft is unacceptable, or None if it passes."""
    if not isinstance(body, str) or not body.strip():
        return "the message was empty"
    text = _squash(body)
    for sentence in required:
        if _squash(sentence) not in text:
            return f'it did not include this exact text: "{sentence}"'
    for name in sorted(names, key=len, reverse=True):  # subject names may contain digits, e.g. CS301
        text = text.replace(_squash(name), "")
    extra = _numbers(text) - _numbers(allowed_source)
    if extra:
        return "it contained a number that was not calculated by the app: " + ", ".join(f"{n:g}" for n in sorted(extra))
    if m := WORD_NUMBERS.search(text):
        return f'it wrote a number as a word ("{m.group()}")'
    if m := THREATS.search(text):
        return f'the tone was not supportive ("{m.group()}")'
    if re.search(r"\[[^\]]*\]|\{|\}", text):
        return "it contained an unfilled placeholder"
    return None


def _ask(client, model: str, messages: list[dict]) -> str:
    extra = {"reasoning_effort": "low"} if "gpt-oss" in model else {}
    try:
        r = client.chat.completions.create(
            model=model, messages=messages, temperature=0.3, max_completion_tokens=1500,
            response_format={"type": "json_object"}, **extra)
    except groq.AuthenticationError:
        raise AIError("Groq rejected the API key. Check GROQ_API_KEY.") from None
    except groq.RateLimitError:
        raise AIError("Groq's rate limit was reached. Wait a minute, then try again.") from None
    except groq.NotFoundError:
        raise AIError(f"The model '{model}' is not available on Groq. Set GROQ_MODEL to a current model.") from None
    except groq.BadRequestError as e:
        if "json_validate_failed" in str(e):
            return ""  # treated as an invalid draft, so it gets one retry
        raise AIError("Groq could not process this request. Check the model name in GROQ_MODEL.") from None
    except groq.APIConnectionError:  # includes timeouts
        raise AIError("Could not reach Groq. Check the internet connection and try again.") from None
    except groq.APIError:
        raise AIError("Groq had a problem answering. Try again shortly.") from None
    return (r.choices[0].message.content or "") if r.choices else ""


def _write(client, model, prompt_name, facts, required, names) -> str:
    system = (PROMPT_DIR / PROMPTS[prompt_name]).read_text(encoding="utf-8")
    facts_json = json.dumps(facts, ensure_ascii=False)
    messages = [{"role": "system", "content": system}, {"role": "user", "content": facts_json}]
    problem = None
    for _ in range(2):  # first try, then one retry that says what was wrong
        reply = _ask(client, model, messages)
        try:
            data = json.loads(reply)
            body = data.get("body") if isinstance(data, dict) else None
            problem = find_problem(body, required, facts_json, names)
        except json.JSONDecodeError:
            problem = "the reply was not valid JSON"
        if problem is None:
            return body.strip()
        messages = messages[:2] + [
            {"role": "assistant", "content": reply or "(empty)"},
            {"role": "user", "content": f"That draft was rejected because {problem}. Write it again and follow every rule."}]
    raise AIError(f"The AI draft was rejected twice because {problem}. Nothing was saved. Try again.")


def draft_message(client, model: str, row: dict, audience: str) -> str:
    """Draft one student alert or parent message. The student ID is added here and is never sent to Groq."""
    subject = row["subject"][:80]
    required = key_sentences(row, audience)
    facts = {"subject": subject, "status": row["status"], "key_sentences": required}
    body = _write(client, model, audience, facts, required, [subject])
    if audience == "student":
        return f"Subject: Attendance update for {row['subject']}\n\nDear Student ({row['student_id']}),\n\n{body}\n\nRegards,\nClass Advisor"
    return (f"Subject: Attendance of your ward ({row['student_id']}) in {row['subject']}\n\n"
            f"Dear Parent/Guardian,\n\n{body}\n\nYours sincerely,\nClass Advisor")


def hod_sentence(f: dict) -> str:
    return (f"Students at risk: {f['students_at_risk_in_any_subject']} of {f['students']}. "
            f"Recoverable cases: {f['recoverable_cases']}. Not recoverable cases: {f['not_recoverable_cases']}.")


def draft_hod_summary(client, model: str, facts: dict) -> str:
    sentence = hod_sentence(facts)
    names = [s["subject"] for s in facts["subjects_lowest_first"]] + facts["subjects_not_started"]
    body = _write(client, model, "hod", {**facts, "key_sentences": [sentence]}, [sentence],
                  names + [f"Section {facts['section']}"])
    return f"Attendance summary: Section {facts['section']}\n\n{body}"


def get_setting(name: str, secrets) -> str:
    """Read from Streamlit secrets first, then from .env / environment variables."""
    try:
        value = secrets.get(name, "")
    except Exception:  # Streamlit raises when no secrets file exists
        value = ""
    return str(value or os.getenv(name, "")).strip()
