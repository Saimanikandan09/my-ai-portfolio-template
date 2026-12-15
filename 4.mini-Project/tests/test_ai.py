"""Checks the guardrails with a fake Groq client. No API key or internet needed."""
import json
from types import SimpleNamespace as NS

import groq
import httpx
import pytest

import ai
import attendance as a


class FakeGroq:
    """Returns the given replies in order and records what was sent."""
    def __init__(self, *replies):
        self.replies, self.sent = list(replies), []
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kw):
        self.sent.append(kw)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return NS(choices=[NS(message=NS(content=r))])


def row(held=40, attended=26, remaining=20, subject="DBMS"):
    raw = f"student_id,section,subject,classes_held,classes_attended,remaining_classes\nS001,A,{subject},{held},{attended},{remaining}\n"
    return a.analyse(a.load_csv(raw.encode())[0]).to_dict("records")[0]


def reply(r, kind="student", extra=""):
    return json.dumps({"body": " ".join(ai.key_sentences(r, kind)) + " We are here to help. " + extra})


@pytest.mark.parametrize("kind", ["student", "parent"])
def test_good_draft_has_exact_numbers_and_hides_student_id_from_groq(kind):
    r, c = row(), FakeGroq(reply(row(), kind))
    text = ai.draft_message(c, "m", r, kind)
    assert "the next 16 classes in a row" in text and "at least 19 of the 20" in text and "S001" in text
    assert "S001" not in json.dumps(c.sent[0]["messages"])


@pytest.mark.parametrize("bad", [
    "not json", "[]", "", '{"body": ""}', '{"body": "Attend 15 classes."}',
    reply(row(), extra="That is 12 more than last month."),
    reply(row(), extra="You will fail if you miss these."),
    reply(row(), extra="Come for sixteen classes."),
    reply(row(), extra="Regards, [Name]"),
])
def test_bad_draft_is_retried_once_then_refused(bad):
    c = FakeGroq(bad, reply(row()))
    assert "16 classes" in ai.draft_message(c, "m", row(), "student")
    with pytest.raises(ai.AIError, match="rejected twice"):
        ai.draft_message(FakeGroq(bad, bad), "m", row(), "student")


def test_subject_with_digits_is_allowed():
    r = row(subject="CS301")
    assert "CS301" in ai.draft_message(FakeGroq(reply(r, extra="CS301 is worth the effort.")), "m", r, "student")


def test_not_recoverable_wording():
    r = row(40, 22, 8)
    assert "would take 32 classes in a row, but only 8 classes remain" in " ".join(ai.key_sentences(r, "parent"))
    assert "all 8 remaining classes would bring attendance to 62.5%" in " ".join(ai.key_sentences(r, "student"))
    assert "no classes left" in " ".join(ai.key_sentences(row(40, 22, 0), "parent"))
    assert "the next 1 class to" in " ".join(ai.key_sentences(row(3, 2, 5), "student"))


def _error(cls, code):
    req = httpx.Request("POST", "https://api.groq.com")
    return cls("x", response=httpx.Response(code, request=req), body=None)


@pytest.mark.parametrize("error, words", [
    (_error(groq.AuthenticationError, 401), "API key"), (_error(groq.RateLimitError, 429), "rate limit"),
    (_error(groq.NotFoundError, 404), "not available"), (_error(groq.InternalServerError, 500), "problem answering"),
    (groq.APITimeoutError(httpx.Request("POST", "https://api.groq.com")), "Could not reach"),
])
def test_api_errors_are_readable(error, words):
    with pytest.raises(ai.AIError, match=words):
        ai.draft_message(FakeGroq(error), "m", row(), "student")


def test_hod_summary_rejects_invented_totals():
    raw = open("data/attendance.csv", "rb").read()
    f = a.section_facts(a.analyse(a.load_csv(raw)[0]), "A")
    good = json.dumps({"body": ai.hod_sentence(f) + " DBMS is lowest at 71.2%."})
    bad = json.dumps({"body": ai.hod_sentence(f) + " DBMS is lowest at 70%."})
    assert "71.2%" in ai.draft_hod_summary(FakeGroq(bad, good), "m", f)
    c = FakeGroq(good)
    ai.draft_hod_summary(c, "m", f)
    assert "S001" not in json.dumps(c.sent[0]["messages"])
