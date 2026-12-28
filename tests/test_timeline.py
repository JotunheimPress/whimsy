"""Timelines: saved with a world or a campaign, edited, and followed in a playthrough (WORLD_ERAS_PLAN.md S-4).

    .venv/bin/python -m pytest -q tests/test_timeline.py
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

from tests.ne_helpers import ne_world

from appcode.bff.campaigns import Campaigns
from appcode.bff.people import People

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "appcode"))
from ui import timeline as tl  # noqa: E402


def run(coro):
    return asyncio.run(coro)


STORM = {"name": "The storm", "on": "1912-04-12", "what": "Boats are lost.", "access": ["mara"], "after": "public"}


def test_a_worlds_events_are_saved_by_day_with_ids(cur, narrative_engine):
    camps = Campaigns(_user=cur.claims)
    r = run(camps.save_world("", {"name": "Harbor", "starts": "1912-04-10", "timeline": [
        STORM, {"id": "bell", "name": "The bell", "on": "1912-04-11", "enabled": False, "depends_on": ["x"]}]}))
    got = narrative_engine.store("worlds", cur.project)[r["world"]["id"]]["timeline"]
    assert [e["name"] for e in got] == ["The bell", "The storm"] and got[1]["id"] and got[1]["access"] == ["mara"]
    assert got[0]["enabled"] is False and got[0]["depends_on"] == ["x"]                  # what the form doesn't show stays
    assert run(camps.worlds())["worlds"][0]["timeline"] == got


def test_what_is_wrong_with_an_event_is_said_by_name(cur):
    camps, ppl = Campaigns(_user=cur.claims), People(_user=cur.claims)
    for change, why in (({"on": ""}, "The storm needs its day"), ({"on": "spring"}, "The storm: its day should be like 1912-04-14"),
                        ({"until": "1912-04-01"}, "The storm ends before it begins"),
                        ({"name": "", "on": ""}, "an event without a name needs its day")):
        want = {"ok": False, "field": "timeline", "error": why}
        assert run(camps.save_world("", {"name": "Harbor", "timeline": [{**STORM, **change}]})) == want
        assert run(ppl.save_preset("", {"name": "Docks", "timeline": [{**STORM, **change}]})) == want
    many = [{**STORM, "id": str(i)} for i in range(201)]
    assert run(camps.save_world("", {"name": "H", "timeline": many}))["error"] == "a timeline has at most 200 events"


def test_a_campaign_has_events_of_its_own(cur):
    ppl = People(_user=cur.claims)
    pid = run(ppl.save_preset("", {"name": "Docks", "timeline": [STORM]}))["id"]
    assert run(ppl.save_preset(pid, {"name": "Docks at night"}))["ok"]
    assert [e["name"] for e in run(ppl.presets())["presets"][0]["timeline"]] == ["The storm"]


def _played(cur, narrative_engine):
    world, persona, sc, *_ = ne_world(cur)
    camps = Campaigns(_user=cur.claims)
    cid = run(camps.create(world.id, persona.id, sc.id))["id"]
    c = narrative_engine.campaigns.store(cur.project)[cid]
    c["state"]["on"] = "1912-04-13"
    c["timeline"] = {"events": [{"id": "s", "name": "The storm", "on": "1912-04-12", "text": "Boats are lost.", "status": "happened"}],
                     "coming": [{"id": "f", "name": "The fair", "on": "1912-04-20", "text": "Stalls."}]}
    return camps, cid


def test_the_page_never_asks_for_what_is_hidden(cur, narrative_engine):
    camps, cid = _played(cur, narrative_engine)
    r = run(camps.timeline(cid))
    assert (r["on"], [e["id"] for e in r["events"]], [e["id"] for e in r["coming"]]) == ("1912-04-13", ["s"], ["f"])
    assert "THE-SECRET" not in json.dumps([r, run(camps.open(cid))])
    assert all("secrets" not in str(q.url.query) for q in narrative_engine.calls("GET", "/timeline"))


def test_the_player_says_what_became_of_an_event(cur, narrative_engine):
    camps, cid = _played(cur, narrative_engine)
    assert run(camps.mark_event(cid, "s", "changed", " It turned north. "))["event"]["note"] == "It turned north."
    assert run(camps.mark_event(cid, "f", "prevented"))["error"] == "no such event has happened yet"


def test_a_scene_can_be_given_its_day(cur, narrative_engine):
    camps, cid = _played(cur, narrative_engine)
    sent = lambda: json.loads(narrative_engine.calls("POST", "/scene")[-1].content)     # noqa: E731
    assert run(camps.scene(cid, "Pier", "dusk", [], "1912-04-14"))["ok"] and sent()["on"] == "1912-04-14"
    assert run(camps.scene(cid, "Pier", "dusk", []))["ok"] and "on" not in sent()


def test_the_tab():
    r = {"ok": True, "on": "1912-04-13", "coming": [], "events": [
        {"id": "a", "name": "<The bell>", "on": "1912-04-11", "text": "It rings.", "status": "happened"},
        {"id": "b", "name": "Storm", "on": "1912-04-12", "until": "1912-04-13", "text": "It didn't happen.", "status": "prevented"}]}
    h = tl.tab_html(r)
    assert "Today is Saturday 13 April 1912." in h and "&lt;The bell&gt;" in h
    assert h.index("Storm") < h.index("The bell") and "Friday 12 April 1912 to Saturday 13 April 1912" in h     # newest first
    assert "coming" not in h                                    # nothing known: it isn't said that there may be more
    bell = h[h.index("The bell"):]
    assert "It went differently…" in bell and "It didn't happen" in bell and "As it was written" not in bell
    storm = h[:h.index("The bell")]
    assert "As it was written" in storm and 'data-ev-mark="prevented"' not in storm
    assert "What you know is coming" in tl.tab_html({**r, "coming": [{"name": "The fair", "on": "1912-04-20"}]})
    assert "pt-spin" in tl.tab_html({}) and "down" in tl.tab_html({"ok": False, "error": "it is down"})


def test_only_the_open_event_has_a_form():
    class Root:
        innerHTML = ""

        def querySelector(self, _s):
            return None
    events = [{"id": str(i), "name": f"E{i}", "on": f"1912-{1 + i % 12:02d}-10"} for i in range(200)]
    root, people = Root(), [(f"p{i}", f"P{i}") for i in range(60)]
    began = time.perf_counter()
    ed = tl.TimelineEditor(root, events, people)
    assert root.innerHTML.count("data-ev-open") == 200 and "data-ev-form" not in root.innerHTML
    ed.open = 199
    ed.render()
    assert root.innerHTML.count("data-ev-form") == 1 and root.innerHTML.count("data-ev-who") == 60
    assert time.perf_counter() - began < 1 and len(ed.value()) == 200


def test_what_an_event_can_depend_on_isnt_after_it():
    others = [{"id": "a", "name": "Before", "on": "1912-01-01"}, {"id": "b", "name": "Later", "on": "1913-01-01"}, {"id": "me", "on": "1912-02-01"}]
    h = tl.form_html({"id": "me", "on": "1912-02-01"}, 0, [], others)
    assert "Before" in h and "Later" not in h and 'data-ev-needs="me"' not in h
    assert "Later" in tl.form_html({"id": "me", "on": "1912-02-01", "depends_on": ["b"]}, 0, [], others)      # already ticked: shown
    assert tl.day_name("spring") == "" and tl.day_name("1994-10-04") == "Tuesday 4 October 1994"
