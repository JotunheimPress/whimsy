"""Where the story text goes (appcode/ui/model_note.py, #74): the note shown when the model's text leaves this machine.

    .venv/bin/python -m pytest -q tests/test_model_note.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "appcode"))

from ui.model_note import detail, status_down, status_label  # noqa: E402

LOCAL = {"online": True, "model": "Cydonia", "where": "local", "leaves_machine": False}
AWAY = {"online": True, "model": "Cydonia", "where": "openrouter", "leaves_machine": True}


def test_local_text_shows_the_name_alone():
    assert status_label("Cydonia", LOCAL) == "Cydonia"
    assert detail(LOCAL) == ""
    assert status_label("x" * 40, LOCAL) == "x" * 28 + "…"


def test_text_that_leaves_says_so_and_where():
    assert status_label("Cydonia", AWAY) == "Cydonia · leaves this machine"
    assert detail(AWAY) == "Its text leaves this machine: it is sent to openrouter to be written."
    assert status_label("y" * 40, AWAY) == "y" * 16 + "… · leaves this machine"


def test_an_older_engine_without_the_fields_reads_as_local():
    assert detail({"online": True, "model": "m"}) == "" and status_label("m", {}) == "m"
    assert detail({**AWAY, "where": ""}).endswith("sent to an outside service to be written.")


def test_only_a_literal_true_counts():
    for odd in ("false", "yes", 1, None):
        assert status_label("m", {**AWAY, "leaves_machine": odd}) == "m" and detail({**AWAY, "leaves_machine": odd}) == ""


def test_the_note_stays_while_only_koboldcpp_is_down():
    assert status_down("KoboldCPP offline", AWAY) == "KoboldCPP offline · story text leaves this machine"
    assert status_down("KoboldCPP offline", LOCAL) == "KoboldCPP offline"
    assert status_down("Model offline", {**AWAY, "online": False}) == "Model offline"
