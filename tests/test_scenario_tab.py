"""A campaign's Scenario tab (appcode/ui/scenario_tab.py; CAMPAIGN_SCENARIO_PLAN.md S-2): what it shows in each case.

    .venv/bin/python -m pytest -q tests/test_scenario_tab.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "appcode"))

from ui.scenario_tab import tab_html  # noqa: E402

CAMP = {"scenario_id": "sc1", "persona_id": "wren", "branched_from": {}}
SC = {"name": "Arrival", "premise": "Wren comes home.", "start_location": "The pier", "start_date": "Spring",
      "at_start": ["Mara Vell"], "storyline": ["Old Tom"], "people": [{"name": "Jory", "relation": "apprentice"}],
      "opening": [{"kind": "narrator", "text": "The ferry docks."}, {"kind": "note_user", "text": "You bow."}],
      "lore": [{"name": "The harbor", "content": "Busy at dawn.", "visibility": "public"}],
      "setup_hidden": 1, "lore_hidden": 2}


def answer(**kw) -> dict:
    return {"ok": True, "kept": True, "scenario": SC, "current": {"id": "sc1", "name": "Arrival"}, "changed": False,
            "deleted": False, "secrets_included": False, **kw}


def test_a_kept_copy_shows_the_scenario_and_offers_another_campaign():
    h = tab_html(answer(), CAMP)
    for text in ("Arrival", "Wren comes home.", "Starts at The pier, Spring", "In the opening scene:</b> Mara Vell",
                 "In this storyline:</b> Old Tom", "Jory (apprentice)", "Narrator</span> The ferry docks.",
                 "Note: only you see it</span> You bow.", "The harbor", "+ 2 hidden",
                 "AI-only: 1 setup line and 2 world notes hidden.", "data-scen-secrets",
                 'href="#/campaigns/start/sc1/wren"'):
        assert text in h, text
    assert "changed since" not in h and "deleted" not in h and "before Whimsy kept" not in h


def test_changed_deleted_and_no_copy_each_say_so():
    h = tab_html(answer(changed=True), CAMP)
    assert "has changed since this playthrough started" in h and 'href="#/presets/sc1"' in h
    h = tab_html(answer(deleted=True, current=None), CAMP)
    assert "has been deleted. This is what it started from." in h
    assert "#/campaigns/start/" not in h                                    # nothing to start from
    h = tab_html(answer(kept=False), CAMP)
    assert "started before Whimsy kept a copy" in h and "Arrival" in h
    h = tab_html(answer(kept=False, deleted=True, current=None, scenario=None), CAMP)
    assert "Nothing of it was kept." in h


def test_the_setup_shown_and_no_button_then():
    sc = {**SC, "opening": SC["opening"] + [{"kind": "note_ai", "text": "Tom saw the wreck."}], "setup_hidden": 0,
          "lore_hidden": 0}
    h = tab_html(answer(scenario=sc, secrets_included=True), CAMP)
    assert "Setup: only the AI sees it</span> Tom saw the wreck." in h
    assert "data-scen-secrets" not in h


def test_a_branch_no_scenario_a_failure_and_loading():
    assert "This playthrough is a branch" in tab_html(answer(), {**CAMP, "branched_from": {"campaign_id": "c0"}})
    assert "with no campaign" in tab_html(answer(), {**CAMP, "scenario_id": ""})
    assert "This needs a newer narrative_engine." in tab_html({"ok": False, "error": "This needs a newer narrative_engine."},
                                                              CAMP)
    assert "pt-spin" in tab_html({}, CAMP)
    assert "<script>" not in tab_html(answer(scenario={**SC, "premise": "<script>x</script>"}), CAMP)
