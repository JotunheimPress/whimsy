"""The storyteller in Whimsy (STORY_CIRCLE_PLAN.md S-1 and S-2): starting a campaign with one, its switch, and the
Story tab, against the fake in tests/ne_campaigns.py. What it plans must reach no answer.

    .venv/bin/python -m pytest -q tests/test_story_tab.py
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "appcode"))

from tests.ne_helpers import ne_world as _world  # noqa: E402

from appcode.bff.campaigns import Campaigns  # noqa: E402
from appcode.bff.people import People  # noqa: E402
from ui.story_tab import tab_html  # noqa: E402

MARK = "ZZ-PLANNED-ZZ"
TOLD = {"told": [{"circle": "c1", "kind": "main", "title": "", "text": "The harbor closed.", "on": "Spring", "seq": 3,
                  "event_id": "ev3"},
                 {"circle": "c2", "kind": "episode", "title": "The lost bell", "text": "Mara asked for help.",
                  "on": "", "seq": 5, "event_id": "ev5"},
                 {"circle": "c2", "kind": "episode", "title": "The lost bell", "text": "The bell was found.",
                  "on": "", "seq": 7, "event_id": "ev7"}],
        "complete": [{"circle": "c2", "kind": "episode", "title": "The lost bell", "want": "to find it",
                      "need": "to be forgiven", "beats": [{"name": "You", "text": ""}, {"name": "Need", "text": "Mara asked."}]}]}


def run(coro):
    return asyncio.run(coro)


def start(cur, **kw):
    world, persona, sc, _mara, _tom = _world(cur)
    b = Campaigns(_user=cur.claims)
    return b, run(b.create(world.id, persona.id, sc.id, "", **kw)), sc


def options(ne, cur, cid):
    return ne.campaigns.store(cur.project)[cid]["campaign"]["options"]


# ---- S-1: starting one, the switch, the scenario's fields ----
def test_a_campaign_starts_with_the_storyteller_and_what_the_player_wants(cur, narrative_engine):  # noqa: F811
    b, r, _sc = start(cur, story=True, story_want="  to go home  ")
    assert r["ok"] and "story_off" not in r
    o = options(narrative_engine, cur, r["id"])
    assert (o["story"], o["story_want"]) == ("hidden", "to go home")


def test_without_it_nothing_is_sent(cur, narrative_engine):  # noqa: F811
    b, r, _sc = start(cur)
    assert r["ok"] and not narrative_engine.calls("PATCH", f"/campaigns/{r['id']}/options")
    assert options(narrative_engine, cur, r["id"])["story"] == "off"


def test_a_campaign_stands_when_the_storyteller_cant_be_turned_on(cur, narrative_engine):  # noqa: F811
    narrative_engine.campaigns.old_engine = True
    b, r, _sc = start(cur, story=True)
    assert r["ok"] and r["story_off"] is True


def test_the_switch_is_the_campaigns(cur, narrative_engine):  # noqa: F811
    b, r, _sc = start(cur)
    assert run(b.set_options(r["id"], story=True))["options"]["story"] == "hidden"
    assert run(b.set_options(r["id"], story_want="to be left alone"))["options"]["story_want"] == "to be left alone"
    after = run(b.set_options(r["id"], story=False))["options"]
    assert (after["story"], after["story_want"], after["guard"]) == ("off", "to be left alone", True)


def test_the_controls_are_offered_only_where_the_engine_has_it(cur, narrative_engine):  # noqa: F811
    b, r, _sc = start(cur)
    p = People(_user=cur.claims)
    assert run(b.overview())["storyteller"] is True and run(p.presets())["storyteller"] is True
    narrative_engine.campaigns.old_engine = True
    assert run(b.overview())["storyteller"] is False and run(p.presets())["storyteller"] is False
    assert run(b.story(r["id"]))["old_engine"] is True


def test_a_scenario_keeps_its_story_through_the_editor(cur, narrative_engine):  # noqa: F811
    _b, _r, sc = start(cur)
    p = People(_user=cur.claims)
    story = {"question": "Who is home for?", "want": "a bed", "need": "to be known"}
    assert run(p.save_preset(sc.id, {"story": story}))["ok"]
    assert narrative_engine.store("scenarios", cur.project)[sc.id]["story"] == story
    assert run(p.save_preset(sc.id, {"description": "Later."}))["ok"]             # an editor without the fields
    assert narrative_engine.store("scenarios", cur.project)[sc.id]["story"] == story
    r = run(p.save_preset(sc.id, {"story": {**story, "want": "x" * 301}}))
    assert r["ok"] is False


# ---- S-2: the tab ----
def test_what_is_planned_reaches_no_answer(cur, narrative_engine):  # noqa: F811
    b, r, _sc = start(cur, story=True)
    cid = r["id"]
    narrative_engine.campaigns.planned = [{"id": "c1", "need": MARK, "beats": [{"n": 5, "intent": MARK}]}]
    narrative_engine.campaigns.store(cur.project)[cid]["story"] = TOLD
    s = run(b.story(cid))
    assert s["ok"] and s["mode"] == "hidden" and s["told"] == TOLD["told"]
    for answer in (s, run(b.open(cid)), run(b.scenario(cid)), run(b.scenario(cid, True)), run(b.debug(cid)),
                   run(b.overview())):
        assert MARK not in json.dumps(answer, default=str)
    assert all("secrets" not in str(q.url) for q in narrative_engine.calls("GET", f"/campaigns/{cid}/story"))


def test_the_tab_before_anything_has_happened():
    h = tab_html({"ok": True, "mode": "off", "told": [], "complete": []}, {"story": "off"})
    assert "Your story will gather here as you play." in h
    assert 'id="cg-story-on"' in h and "checked" not in h
    assert "Told to the end" not in h


def test_the_tab_tells_in_order_and_each_line_opens_its_turn():
    h = tab_html({"ok": True, "mode": "hidden", **TOLD}, {"story": "hidden", "story_want": 'a "home"'})
    assert h.index("The harbor closed.") < h.index("Mara asked for help.") < h.index("The bell was found.")
    assert 'data-turn-link="ev3"' in h and 'data-turn-link="ev7"' in h
    assert h.split("Told to the end")[0].count("The lost bell") == 1          # its title once, over its lines
    assert "to be forgiven" in h and "<b>Need</b> · Mara asked." in h
    assert " checked" in h and "a &quot;home&quot;" in h


def test_the_tab_escapes_and_says_errors():
    x = {**TOLD["told"][0], "text": "<script>", "event_id": '"><b>'}
    h = tab_html({"ok": True, "mode": "gm", "told": [x], "complete": []}, {})
    assert "<script>" not in h and '"><b>' not in h
    assert "cg-story-on" not in h                                             # the GM's to switch
    assert "no answer" in tab_html({"ok": False, "error": "no answer"}, {})
    assert "pt-spin" in tab_html({}, {})
