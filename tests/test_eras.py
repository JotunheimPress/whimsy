"""Settings, and the worlds that build on them (WORLD_ERAS_PLAN.md S-2).

    .venv/bin/python -m pytest -q tests/test_eras.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from appcode.bff.campaigns import Campaigns
from appcode.bff.library import Library
from appcode.bff.people import People
from appcode.bff.shell import Shell

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "appcode"))
from ui.world_rows import by_setting, dates, inherited, tree  # noqa: E402


def run(coro):
    return asyncio.run(coro)


def _save(camps, world_id="", **fields):
    return run(camps.save_world(world_id, fields))


def _coast(camps):
    s = _save(camps, name="The Coast", kind="setting", rules="Tides are alive.",
              lore=[{"id": "sea", "name": "The sea", "content": "It listens."}])["world"]
    w = _save(camps, name="The Drowned Years", builds_on=s["id"], starts="1912-04-10", ends="1912-04-15")["world"]
    return s, w


def test_a_world_builds_on_a_setting_and_both_survive_a_save(cur, narrative_engine):
    camps = Campaigns(_user=cur.claims)
    s, w = _coast(camps)
    stored = narrative_engine.store("worlds", cur.project)
    assert stored[s["id"]]["kind"] == "setting" and stored[w["id"]]["builds_on"] == s["id"]
    assert (stored[w["id"]]["starts"], stored[w["id"]]["ends"]) == ("1912-04-10", "1912-04-15")
    bell = {"id": "e", "name": "The bell", "on": "1912-04-12", "until": "", "enabled": False}
    stored[w["id"]]["timeline"] = [bell]                    # what this page doesn't edit
    assert _save(camps, w["id"], name="Drowned")["ok"]                                 # an editor that doesn't send them
    kept = stored[w["id"]]
    assert (kept["name"], kept["builds_on"], kept["starts"], kept["timeline"]) == (
        "Drowned", s["id"], "1912-04-10", [bell])
    got = run(camps.worlds())
    assert got["eras"] is True and {x["name"]: x["kind"] for x in got["worlds"]} == {
        "The Coast": "setting", "Drowned": "world"}


def test_a_replaced_entry_keeps_the_settings_id(cur, narrative_engine):
    camps = Campaigns(_user=cur.claims)
    s, w = _coast(camps)
    copy = {**s["lore"][0], "content": "It has gone quiet."}
    saved = _save(camps, w["id"], lore=[copy])["world"]
    assert (saved["lore"][0]["id"], saved["lore"][0]["content"]) == ("sea", "It has gone quiet.")
    assert run(camps.worlds())["worlds"][0]["lore"][0]["content"] == "It listens."     # the setting's own is untouched


def test_what_cant_be_is_refused_in_the_screens_words(cur):
    camps, ppl = Campaigns(_user=cur.claims), People(_user=cur.claims)
    s, w = _coast(camps)
    assert _save(camps, w["id"], starts="spring") == {
        "ok": False, "field": "starts", "error": "the day it starts should be like 1912-04-14"}
    assert _save(camps, w["id"], ends="1912-04-01")["error"] == "this era ends before it starts"
    assert "can only build on a world" in _save(camps, name="X", builds_on=w["id"])["error"]
    assert "can't become an era" in _save(camps, s["id"], kind="world")["error"]
    assert "build on this world: delete them first" in run(camps.delete_world(s["id"]))["error"]
    assert run(ppl.save_preset("", {"name": "The Bell", "world_id": w["id"]}))["ok"]
    assert _save(camps, w["id"], kind="setting", builds_on="")["error"] == (
        "a world isn't played in, and this era has 1 campaign(s) (The Bell)")


def test_a_setting_is_offered_nowhere_as_a_place_to_play(cur):
    camps = Campaigns(_user=cur.claims)
    _coast(camps)
    names = lambda rows: [w["name"] for w in rows]                                     # noqa: E731
    assert names(run(camps.overview())["worlds"]) == ["The Drowned Years"]
    assert names(run(People(_user=cur.claims).presets())["worlds"]) == ["The Drowned Years"]
    assert names(run(Shell(_user=cur.claims).shell())["worlds"]) == ["The Drowned Years"]


def test_a_cast_member_isnt_offered_a_setting(cur):
    from tests.ne_helpers import ne_world
    _, _, _, mara, _ = ne_world(cur)
    _coast(Campaigns(_user=cur.claims))
    got = run(Library(_user=cur.claims).membership(mara.id))
    assert "The Coast" not in [w["name"] for w in got["choices"]] and len(got["choices"]) == 2


def test_an_older_narrative_engine_has_no_settings_to_offer(cur, narrative_engine):
    narrative_engine.campaigns.old_engine = True
    assert run(Campaigns(_user=cur.claims).worlds())["eras"] is False


def test_worlds_are_listed_under_their_setting():
    ws = [{"id": "b", "name": "Later", "builds_on": "s", "starts": "1950-01-01"}, {"id": "u", "name": "Undated", "builds_on": "s"},
          {"id": "a", "name": "Zeal", "builds_on": "s", "starts": "1912-01-01"}, {"id": "x", "name": "Lost", "builds_on": "gone"},
          {"id": "s", "name": "The Coast", "kind": "setting"}, {"id": "t", "name": "Air", "kind": "setting"}]
    assert [(s and s["name"], [w["name"] for w in got]) for s, got in by_setting(ws)] == [
        ("Air", []), ("The Coast", ["Zeal", "Later", "Undated"]), (None, ["Lost"])]
    assert by_setting([]) == []


def test_what_a_world_gets_from_its_setting():
    far = [{"id": "1", "name": "The Sea"}, {"id": "2", "name": "Gulls"}, {"id": "3", "name": ""}]
    assert [e["id"] for e in inherited(far, [{"id": "9", "name": " the  sea"}, {"id": "2", "name": "Birds"}, {"id": "8"}])] == ["3"]
    assert dates({"starts": "1912-04-10", "ends": "1912-04-15"}) == "1912-04-10 to 1912-04-15"
    assert (dates({"starts": "1912-04-10"}), dates({"ends": "1912-04-15"}), dates({})) == ("from 1912-04-10", "until 1912-04-15", "")


def test_creates_ai_knows_the_setting_too(cur):
    import main
    from services import catalog
    camps = Campaigns(_user=cur.claims)
    s, w = _coast(camps)
    assert _save(camps, w["id"], rules="No lamps after dark.", lore=[{"name": "the SEA", "content": "Quiet."}])["ok"]
    whole = run(catalog.world_whole(cur, w["id"]))
    assert whole.rules == "Tides are alive.\n\nNo lamps after dark." and [e.content for e in whole.lore] == ["Quiet."]
    assert "Tides are alive." in main._world_about(whole, [])
    assert run(catalog.world(cur, w["id"])).rules == "No lamps after dark."            # what is stored stays apart
    assert run(catalog.world_whole(cur, s["id"])).name == "The Coast" and run(catalog.world_whole(cur, "none")) is None


# --- the Worlds page as a tree, and a second era (CLEAR_START_PLAN.md S-4) ---
def test_a_world_alone_is_a_world_with_one_era_under_its_own_name():
    data = {"characters": [{"id": "m", "name": "Mara"}, {"id": "t", "name": "Tom"}], "worlds": [
        {"id": "h", "name": "Lantern Harbor", "description": "Fog.", "cast": ["t", "gone", "m"],
         "campaigns": [{"id": "s1", "name": "Arrival", "latest": "c9"}, {"id": "s2", "name": "Low tide", "latest": ""}]},
        {"id": "a", "name": "Amber", "kind": "setting", "description": "One true city."},
        {"id": "e2", "name": "After the war", "builds_on": "a", "starts": "1990-01-01"},
        {"id": "e1", "name": "Where the books start", "builds_on": "a", "starts": "1970-01-01"},
        {"id": "z", "name": "Bare", "kind": "setting"}]}
    amber, bare, harbor = tree(data)
    assert (harbor["id"], harbor["name"], harbor["about"]) == ("", "Lantern Harbor", "")
    era, = harbor["eras"]
    assert (era["id"], era["name"], era["about"], era["cast"]) == ("h", "Lantern Harbor", "Fog.", ["Tom", "Mara"])
    assert [(c["go"], c["href"]) for c in era["campaigns"]] == [("Continue", "#/campaign/c9"), ("Play", "#/campaigns/start/s2")]
    assert [e["name"] for e in amber["eras"]] == ["Where the books start", "After the war"]
    assert amber["eras"][0]["cast"] == [] and amber["eras"][0]["campaigns"] == []           # an era with nobody and nothing
    assert (bare["id"], bare["eras"]) == ("z", []) and tree({}) == []


def test_the_page_gets_each_eras_campaigns_and_the_story_to_go_on_with(cur):
    from tests.ne_helpers import ne_world
    world, persona, sc, _, _ = ne_world(cur)
    camps = Campaigns(_user=cur.claims)
    get = lambda: next(w for w in run(camps.worlds())["worlds"] if w["id"] == world.id)["campaigns"]    # noqa: E731
    assert get() == [{"id": sc.id, "name": sc.name, "latest": ""}]
    run(camps.create(world.id, persona.id, sc.id))
    last = run(camps.create(world.id, persona.id, sc.id))["id"]
    assert get()[0]["latest"] == last


def test_a_second_era_gives_a_world_that_stood_alone_its_world(cur):
    from tests.ne_helpers import ne_world
    world, _, sc, mara, tom = ne_world(cur)
    camps = Campaigns(_user=cur.claims)
    before = next(w for w in run(camps.worlds())["worlds"] if w["id"] == world.id)
    assert run(camps.add_second_era(world.id, "Harbor", " ", "Later")) == {
        "ok": False, "field": "first", "error": "give all three a name"}
    assert len(run(camps.worlds())["worlds"]) == 1
    assert run(camps.add_second_era(world.id, "Lantern Harbor", "The last ferries", "After the flood"))["ok"]
    got = run(camps.worlds())
    harbor, = tree(got)
    assert harbor["id"] and harbor["name"] == "Lantern Harbor"
    assert sorted(e["name"] for e in harbor["eras"]) == ["After the flood", "The last ferries"]
    first = next(w for w in got["worlds"] if w["id"] == world.id)
    kept = ("description", "rules", "lore", "cast", "campaigns", "narrator_guidance")
    assert {k: first[k] for k in kept} == {k: before[k] for k in kept}                      # what was written stays with it
    assert "already" in run(camps.add_second_era(world.id, "A", "B", "C"))["error"]
    assert run(camps.add_second_era("none", "A", "B", "C"))["error"] == "it isn't there any more"


def test_a_second_era_that_fails_leaves_no_empty_world(cur, narrative_engine):
    from tests.ne_campaigns import problem
    from tests.ne_helpers import ne_world
    world, *_ = ne_world(cur)
    camps = Campaigns(_user=cur.claims)
    narrative_engine.answer = lambda req: (problem(400, "refused", "no") if req.method == "PUT"
                                           and req.url.path.endswith(f"/worlds/{world.id}") else None)
    assert run(camps.add_second_era(world.id, "A", "B", "C"))["ok"] is False
    assert [w["name"] for w in run(camps.worlds())["worlds"]] == [world.name]
