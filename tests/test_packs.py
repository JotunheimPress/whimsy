"""Adventure packs as things of their own (ADVENTURE_PACKS_PLAN.md S-1): the `Packs` BFF over narrative_engine's
pack routes, against the fake in tests/ne_files.py. What is kept on a delete, and why, is narrative_engine's (its
campaign/tests/test_packs.py); these check what Whimsy sends and what it tells the page.

    .venv/bin/python -m pytest -q tests/test_packs.py
"""
from __future__ import annotations

import asyncio

import httpx


from appcode.bff.packs import OLD_ENGINE, Packs
from tests.ne_files import adventure_pack
from tests.test_files_ne import put


def run(coro):
    return asyncio.run(coro)


def made(ne, project):
    w = put(ne, "worlds", project, name="Harbor")
    p = put(ne, "players", project, name="Wren", secrets=[{"id": "a"}, {"id": "b"}])
    return put(ne, "scenarios", project, name="Tides", world_id=w["id"], player_id=p["id"])


def imported(cur, ne, persona="Wren"):  # noqa: F811
    from whimsy_web import media
    return run(media._ne(cur, "import_adventure", adventure_pack(persona=persona)))


def test_a_scenario_is_made_into_a_pack_changed_and_unmarked(cur, narrative_engine):  # noqa: F811
    packs, sc = Packs(_user=cur.claims), made(narrative_engine, cur.project)
    offer = run(packs.offer(sc["id"]))
    assert offer == {"ok": True, "scenario": {"id": sc["id"], "name": "Tides"}, "world": "Harbor",
                     "persona": {"name": "Wren", "secrets": 2}, "pack": None}
    r = run(packs.save(sc["id"], "  Tides  ", " Fog. ", True, True))
    assert r["ok"] and (r["pack"]["name"], r["pack"]["about"], r["pack"]["persona_secrets"]) == ("Tides", "Fog.", True)
    again = run(packs.save(sc["id"], "Tides, revised", "", False, True))
    assert again["pack"]["pack_id"] == r["pack"]["pack_id"] and again["pack"]["persona_secrets"] is False
    assert run(packs.offer(sc["id"]))["pack"]["name"] == "Tides, revised"
    [row] = run(packs.list())["made"]
    assert (row["pack"]["name"], row["world"], row["persona_gone"]) == ("Tides, revised", "Harbor", False)
    assert run(packs.unmark(sc["id"])) == {"ok": True}
    assert run(packs.list())["made"] == [] and narrative_engine.store("scenarios", cur.project)[sc["id"]]["name"] == "Tides"


def test_what_cant_be_a_pack_says_why(cur, narrative_engine):  # noqa: F811
    packs, sc = Packs(_user=cur.claims), made(narrative_engine, cur.project)
    assert run(packs.save(sc["id"], "  ")) == {"ok": False, "error": "give the pack a name", "field": "name"}
    assert not narrative_engine.calls("PUT", f"/scenarios/{sc['id']}/pack")             # not even asked
    plain = put(narrative_engine, "scenarios", cur.project, name="Loose")
    assert run(packs.offer(plain["id"]))["error"] == "Pick a world to make this campaign an adventure pack."
    assert "needs a world" in run(packs.save(plain["id"], "X"))["error"]
    sc["player_id"] = "gone"
    assert run(packs.offer(sc["id"]))["persona"] is None
    assert run(packs.save(sc["id"], "X", persona=True))["error"] == "this campaign has no persona to include"
    assert run(packs.offer("nope"))["gone"]
    assert run(Packs(_user={}).list())["signed_out"]


def test_a_pack_whose_persona_is_gone_is_flagged(cur, narrative_engine):  # noqa: F811
    packs, sc = Packs(_user=cur.claims), made(narrative_engine, cur.project)
    run(packs.save(sc["id"], "Tides", "", True))
    del narrative_engine.store("players", cur.project)[sc["player_id"]]
    assert run(packs.list())["made"][0]["persona_gone"] is True


def test_imported_packs_are_listed_newest_first(cur, narrative_engine):  # noqa: F811
    first, second = imported(cur, narrative_engine), imported(cur, narrative_engine, persona="")
    rows = run(Packs(_user=cur.claims).list())["imported"]
    assert [r["import_id"] for r in rows] == [second["import_id"], first["import_id"]]
    assert (rows[1]["player_id"], rows[1]["scenario_id"], rows[0]["player_id"]) == (first["player_id"], first["scenario_id"], "")


def test_an_imported_pack_is_checked_then_deleted(cur, narrative_engine):  # noqa: F811
    packs, r = Packs(_user=cur.claims), imported(cur, narrative_engine)
    narrative_engine.files.keep = {r["player_id"]: "has chats"}
    dry = run(packs.check_delete(r["import_id"]))
    assert dry["ok"] and dry["done"] is False and dry["delete"]["world"]["name"] == "Harbor"
    assert dry["keep"] == [{"kind": "persona", "id": r["player_id"], "name": "Wren", "reason": "has chats"}]
    assert narrative_engine.calls("DELETE", f"/imports/adventure/{r['import_id']}")[-1].url.params["dry_run"] == "true"
    assert r["world_id"] in narrative_engine.store("worlds", cur.project)                 # nothing changed
    narrative_engine.files.fail = {r["scenario_id"]}
    got = run(packs.delete(r["import_id"]))
    assert got["ok"] and got["done"] is False and got["failed"][0]["kind"] == "scenario"
    assert "dry_run" not in narrative_engine.calls("DELETE", f"/imports/adventure/{r['import_id']}")[-1].url.params
    assert run(packs.delete(r["import_id"]))["done"] is True                               # again finishes it
    assert run(packs.list())["imported"] == []
    assert run(packs.delete(r["import_id"]))["gone"]


def test_an_engine_from_before_the_packs_says_so(cur, narrative_engine):  # noqa: F811
    narrative_engine.answer = lambda req: httpx.Response(404, json={"detail": "Not Found"}) \
        if req.url.path.endswith("/packs") else None
    r = run(Packs(_user=cur.claims).list())
    assert r == {"ok": False, "error": OLD_ENGINE, "old_engine": True}
    narrative_engine.down = True
    assert run(Packs(_user=cur.claims).list())["service_down"]


def test_editing_what_a_pack_brought_in_keeps_it_part_of_the_pack(cur, narrative_engine):  # noqa: F811
    """Whimsy's editors start each save from the stored record, so the import's tag survives, and the pack can
    still be deleted as one."""
    from appcode.bff.campaigns import Campaigns
    from appcode.bff.people import People
    from appcode.bff.studio import Studio
    r = imported(cur, narrative_engine)
    tag = narrative_engine.store("worlds", cur.project)[r["world_id"]]["extra"]["adventure_pack"]["import_id"]
    card = put(narrative_engine, "templates", cur.project, name="Mara", extra={"adventure_pack": {"import_id": tag}})
    assert run(Campaigns(_user=cur.claims).save_world(r["world_id"], {"name": "Harbor, edited"}))["ok"]
    assert run(People(_user=cur.claims).save_persona(r["player_id"], {"name": "Wren, edited"}))["ok"]
    assert run(Studio(_user=cur.claims).save(card["id"], {"name": "Mara, edited"}))["ok"]
    for kind, item_id in (("worlds", r["world_id"]), ("players", r["player_id"]), ("templates", card["id"])):
        item = narrative_engine.store(kind, cur.project)[item_id]
        assert item["name"].endswith("edited") and item["extra"]["adventure_pack"]["import_id"] == tag, kind


# ---- S-2: the scenario editor and the pack dialog -------------------------------------------------------------
UI = __import__("pathlib").Path(__file__).resolve().parent.parent / "appcode" / "ui"


def test_a_scenario_saved_in_presets_stays_a_pack(cur, narrative_engine):  # noqa: F811
    from appcode.bff.people import People
    sc = made(narrative_engine, cur.project)
    pack = run(Packs(_user=cur.claims).save(sc["id"], "Tides", "Fog.", True))["pack"]
    assert run(People(_user=cur.claims).save_preset(sc["id"], {"name": "Tides, edited",
                                                              "world_id": sc["world_id"]}))["ok"]
    stored = narrative_engine.store("scenarios", cur.project)[sc["id"]]
    assert stored["name"] == "Tides, edited" and stored["pack"] == pack
    sent = narrative_engine.calls("PUT", f"/scenarios/{sc['id']}")[-1]
    assert __import__("json").loads(sent.content)["pack"] == pack      # Whimsy sends it back, not null


def test_the_saves_tab_no_longer_shares_and_the_editor_makes_packs():
    campaign = (UI / "campaign.py").read_text()
    assert "data-adventure" not in campaign and "ShareDialog" not in campaign
    people = (UI / "people.py").read_text()
    assert "Create adventure pack" in people and "Pick a world to make this campaign an adventure pack." in people
    assert "open_pack_dialog(self.p[\"id\"], self._pack_changed)" in people
    after = people.split("await Packs().list()", 1)[1].split("self.render()", 1)[0]
    assert "if self.root is None:" in after                     # left while the packs were loading: no render


def test_the_pack_dialog_defaults():
    """D-3: the persona ticked when the scenario names one, its secrets not; Save, then Export and Unmark."""
    src = (UI / "adventure.py").read_text()
    dialog = src[src.index("class PackDialog"):src.index("async def open_pack_dialog")]
    assert 'checked" if pack.get("persona", True)' in dialog
    assert 'checked" if pack.get("persona_secrets")' in dialog
    assert 'maxlength="80"' in dialog and 'maxlength="600"' in dialog
    assert 'data-unmark="1" hidden' in dialog and 'data-export="1" hidden' in dialog
    assert "if self.busy:" in dialog                                    # one request at a time
    assert "if not await self._save():" in dialog                       # Export downloads what is shown
    assert "ShareDialog" not in src


# ---- S-3: the Adventure packs page ----------------------------------------------------------------------------
def _pack_text():
    import sys
    sys.path.insert(0, str(UI.parent))
    from ui import pack_text
    return pack_text


def test_the_delete_dialog_says_what_goes_and_what_stays():
    t = _pack_text()
    chars = [{"id": str(n), "name": f"C{n}"} for n in range(15)]
    text = t.delete_text({"delete": {"campaigns": [{"id": "c", "name": "My run"}], "world": {"id": "w", "name": "Harbor"},
                                     "scenarios": [{"id": "s", "name": "Tides"}], "characters": chars,
                                     "personas": [{"id": "p", "name": "Wren"}]},
                          "keep": [{"kind": "character", "id": "k", "name": "Tom", "reason": "has chats"}]})
    assert text.splitlines()[:6] == ["This deletes:", "• Playthroughs: My run", "• World: Harbor", "• Campaigns: Tides",
                                     "• Characters: " + ", ".join(f"C{n}" for n in range(12)) + " and 3 more",
                                     "• Persona: Wren"]
    assert text.endswith("Kept, because they're in use:\n• Tom: has chats")
    empty = {"campaigns": [], "world": None, "scenarios": [], "characters": [], "personas": []}
    assert t.delete_text({"delete": empty, "keep": []}) == "Nothing of it is left to delete."


def test_a_later_copy_of_a_pack_says_so():
    t = _pack_text()
    rows = [{"import_id": "3", "pack_id": "a"}, {"import_id": "2", "pack_id": "b"}, {"import_id": "1", "pack_id": "a"},
            {"import_id": "0", "pack_id": ""}, {"import_id": "-1", "pack_id": ""}]
    assert t.imported_again(rows) == {"3"}


def test_the_page_is_a_tile_after_campaigns_and_acts_once():
    shell = (UI.parent / "whimsy.py").read_text()
    assert shell.index('("campaigns", "Campaigns"') < shell.index('("packs", "Adventure packs", "mdi-package-variant")')
    assert '"packs": PacksView' in shell
    page = (UI / "packs.py").read_text()
    assert "made a pack yet. Open a campaign in Presets and choose Create" in page
    assert "Nothing imported yet." in page and 'id="cp-adv-file"' in page
    assert "if self.busy:" in page and "self.busy = True" in page
    assert "await play_pack(self, row[\"world_id\"]" in page
    assert "Delete again to finish." in page and "spawn(self.app.refresh(), \"shell\")" in page
