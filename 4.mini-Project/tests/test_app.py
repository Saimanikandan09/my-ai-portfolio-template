"""Runs the real Streamlit screens with a fake Groq client."""
import json
from types import SimpleNamespace as NS

import pytest
from streamlit.testing.v1 import AppTest

import ai


def fake_client(_key):
    def create(messages, **_):
        facts = json.loads(messages[1]["content"])
        return NS(choices=[NS(message=NS(content=json.dumps({"body": " ".join(facts["key_sentences"])})))])
    return NS(chat=NS(completions=NS(create=create)))


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setattr(ai, "make_client", fake_client)
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception and "Upload an attendance CSV" in at.info[0].value
    at.sidebar.toggle[0].set_value(True).run()
    assert not at.exception
    return at


def button(at, label):
    return next(b for b in at.button if b.label == label)


def test_totals_and_filter(app):
    assert [m.value for m in app.metric] == ["30", "14", "21", "10"]
    app.sidebar.multiselect[0].set_value(["C"]).run()
    assert [m.value for m in app.metric] == ["10", "3", "1", "4"]


def test_nothing_at_risk(app):
    app.sidebar.multiselect[1].set_value(["Career Skills"]).run()
    assert not app.exception and "No one is below 75%" in app.success[0].value


def test_draft_messages_and_summary(app):
    next(m for m in app.multiselect if "Students to write" in m.label).set_value([("S001", "DBMS")]).run()
    button(app, "Draft messages").click().run()
    button(app, "Write HOD summary").click().run()
    text = " ".join(c.value for c in app.code)
    assert not app.exception and not app.error
    assert text.count("the next 16 classes in a row") == 2 and "Students at risk: 6 of 10" in text


def test_missing_key_is_explained(app, monkeypatch):
    monkeypatch.setattr(ai, "get_setting", lambda *_: "")
    button(app, "Write HOD summary").click().run()
    assert "No Groq API key" in app.error[0].value


def test_wrong_file_is_explained(app):
    app.sidebar.file_uploader[0].upload("x.csv", b"name,age\nA,3\n", "text/csv").run()
    assert "Missing column" in app.error[0].value
