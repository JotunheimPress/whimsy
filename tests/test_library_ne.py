"""The library on narrative_engine templates (WHIMSY_SERVICES_PLAN.md S-4).

Cards live in the player's project (conftest.FakeNE stands in for narrative_engine): the Cast screen,
the profile, the Studio and the card routes read and write them there, keep what Whimsy doesn't model,
and say so when narrative_engine is down or the account has no project.
"""
from __future__ import annotations

import asyncio
import base64
import io

from tests.test_files_ne import CSRF, client as _client

from appcode.bff.library import Library
from appcode.bff.shell import Shell
from appcode.bff.studio import Studio
from models.schema import CharacterBook, CharacterCard, LorebookEntry
from services import card_io, card_template, cards


def run(coro):
    return asyncio.run(coro)


def _png() -> str:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (2, 2), "blue").save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _mara(narrative_engine, cur) -> CharacterCard:  # noqa: F811
    card = CharacterCard(name="Mara", description="The lamplighter.", image=_png(), tags=["harbor"],
                         character_book=CharacterBook(entries=[LorebookEntry(id="vow", keys=["vow"],
                                                                             content="She swore.")]),
                         extensions={"whimsy": {"speech_style": "Clipped."}})
    narrative_engine.put_card(cur.project, card)
    return card


def test_the_cast_and_the_profile_come_from_narrative_engine(narrative_engine, cur):  # noqa: F811
    mara = _mara(narrative_engine, cur)
    shell = run(Shell(_user=cur.claims).shell())
    assert [c["name"] for c in shell["characters"]] == ["Mara"] and shell["cast_error"] == ""
    assert shell["characters"][0]["has_portrait"]
    prof = run(Library(_user=cur.claims).profile(mara.id))
    assert prof["ok"] and prof["card"]["name"] == "Mara"


def test_every_page_of_the_library_is_read(narrative_engine, cur):  # noqa: F811
    for i in range(cards.PAGE + 3):
        narrative_engine.put_card(cur.project, CharacterCard(name=f"C{i:03}"))
    assert len(run(cards.every(cur))) == cards.PAGE + 3
    assert len(narrative_engine.calls("GET", "/templates")) == 2


def test_the_studio_edits_and_keeps_what_whimsy_does_not_model(narrative_engine, cur):  # noqa: F811
    mara = _mara(narrative_engine, cur)
    stored = narrative_engine.templates[cur.project][mara.id]
    stored["extra"]["card"]["unmapped"]["odd_key"] = 7
    stored["extra"]["other_app"] = {"x": 1}
    st = Studio(_user=cur.claims)
    loaded = run(st.load(mara.id))
    assert loaded["ok"] and loaded["card"]["description"] == "The lamplighter."
    r = run(st.save(mara.id, {"description": "Changed."}))
    assert r["ok"] and r["id"] == mara.id
    after = narrative_engine.templates[cur.project][mara.id]
    assert after["description"] == "Changed." and after["speech_style"] == "Clipped."
    assert after["extra"]["card"]["unmapped"]["odd_key"] == 7 and after["extra"]["other_app"] == {"x": 1}
    assert [e["id"] for e in after["lore"]] == ["vow"] and after["image"] == mara.image


def test_a_new_card_and_a_duplicate_are_made_in_narrative_engine(narrative_engine, cur):  # noqa: F811
    mara = _mara(narrative_engine, cur)
    narrative_engine.templates[cur.project][mara.id]["extra"]["other_app"] = {"x": 1}
    st = Studio(_user=cur.claims)
    new = run(st.save("", {"name": "Tom"}))
    assert new["ok"] and narrative_engine.templates[cur.project][new["id"]]["name"] == "Tom"
    dup = run(st.duplicate(mara.id))
    copy = narrative_engine.templates[cur.project][dup["id"]]
    assert copy["name"] == "Mara (copy)" and copy["extra"]["other_app"] == {"x": 1} and dup["id"] != mara.id


def test_deleting_a_card_deletes_its_template(narrative_engine, cur):  # noqa: F811
    mara = _mara(narrative_engine, cur)
    lib = Library(_user=cur.claims)
    assert run(lib.delete_card(mara.id))["ok"]
    assert mara.id not in narrative_engine.templates[cur.project]
    assert run(lib.delete_card(mara.id)) == {"ok": False, "error": "that character no longer exists"}


def test_a_missing_card_is_said_plainly(narrative_engine, cur):  # noqa: F811
    assert run(Library(_user=cur.claims).profile("nope"))["error"] == "that character no longer exists"
    assert run(Studio(_user=cur.claims).save("nope", {"name": "X"}))["error"] == "that character no longer exists"
    assert run(Studio(_user=cur.claims).duplicate("nope"))["error"] == "that character no longer exists"


def test_narrative_engine_down_is_said_and_the_shell_still_loads(narrative_engine, cur):  # noqa: F811
    narrative_engine.down = True
    shell = run(Shell(_user=cur.claims).shell())
    assert shell["ok"] and shell["characters"] == [] and "story engine" in shell["cast_error"]
    for answer in (run(Library(_user=cur.claims).profile("x")), run(Studio(_user=cur.claims).load("x")),
                   run(Studio(_user=cur.claims).save("", {"name": "X"}))):
        assert answer["ok"] is False and answer.get("service_down"), answer


def test_no_project_is_said(narrative_engine, cur, monkeypatch):  # noqa: F811
    from whimsy_web import auth

    real = auth.ctx_for

    async def no_project(claims):
        ctx = await real(claims)
        ctx.project = ""
        return ctx
    monkeypatch.setattr(auth, "ctx_for", no_project)
    answer = run(Studio(_user=cur.claims).save("", {"name": "X"}))
    assert answer["ok"] is False and answer.get("no_project")
    assert not narrative_engine.calls("POST", "/templates")


def test_the_card_routes_import_export_and_draw_from_narrative_engine(narrative_engine, cur):  # noqa: F811
    client = _client(cur)
    original = CharacterCard(name="Wren", description="A courier.", image=_png(),
                             alternate_greetings=["Evening."], creator_notes="by me",
                             extensions={"whimsy": {"goals": ["Deliver"]}, "other_app": {"k": 1}})
    png = card_io.export_card_png(original, version=2)
    r = client.post("/pmedia/import", files={"file": ("wren.png", png, "image/png")}, headers=CSRF)
    assert r.status_code == 200 and r.json()["ok"], r.text
    cid = r.json()["id"]
    assert narrative_engine.templates[cur.project][cid]["goals"] == ["Deliver"]
    pic = client.get(f"/pmedia/card/{cid}.png")
    assert pic.status_code == 200 and pic.headers["content-type"] == "image/png"
    assert client.get(f"/pmedia/card/{cid}.png", headers={"if-none-match": pic.headers["etag"]}).status_code == 304
    out = client.get(f"/pmedia/card/{cid}/export.png?version=2")
    assert out.status_code == 200
    back = card_io.import_card_bytes(out.content, "wren.png")
    for field in ("name", "description", "alternate_greetings", "creator_notes"):
        assert getattr(back, field) == getattr(original, field), field
    assert back.extensions["whimsy"]["goals"] == ["Deliver"] and back.extensions["other_app"] == {"k": 1}
    assert run(Studio(_user=cur.claims).save(cid, {"description": "Retired."}))["ok"]
    again = client.get(f"/pmedia/card/{cid}.png", headers={"if-none-match": pic.headers["etag"]})
    assert again.status_code == 200 and again.headers["etag"] != pic.headers["etag"]     # a save shows anew
    assert client.get("/pmedia/card/nope.png").status_code == 404
    narrative_engine.down = True
    assert client.get(f"/pmedia/card/{cid}.png").status_code == 503


def test_a_file_that_is_not_a_card_still_goes_to_conversion(narrative_engine, cur):  # noqa: F811
    r = _client(cur).post("/pmedia/import", files={"file": ("notes.txt", b"A tall woman.", "text/plain")},
                          headers=CSRF)
    assert r.json() == {"ok": False, "convert": True}
    assert not narrative_engine.calls("POST", "/templates")


def test_the_pickers_list_narrative_engine_cards(narrative_engine, cur):  # noqa: F811
    from appcode.bff.campaigns import Campaigns
    from appcode.bff.people import People

    _mara(narrative_engine, cur)
    assert [c["name"] for c in run(People(_user=cur.claims).presets())["characters"]] == ["Mara"]
    assert [c["name"] for c in run(Campaigns(_user=cur.claims).worlds())["characters"]] == ["Mara"]


def test_a_template_made_elsewhere_reads_as_a_card(narrative_engine, cur):  # noqa: F811
    """A template narrative_engine (or npc_maker) made, with only its own fields, opens in the Studio."""
    narrative_engine.templates.setdefault(cur.project, {})["t1"] = {
        "id": "t1", "project_id": cur.project, "name": "Pell", "description": "A scout.", "lore": [],
        "extra": {}, "goals": ["Map the fen"], "agency": {"can_initiate_scenes": True,
                                                          "can_disagree_with_player": True, "omniscient": False}}
    loaded = run(Studio(_user=cur.claims).load("t1"))
    assert loaded["ok"] and loaded["card"]["name"] == "Pell"
    card = card_template.from_template(narrative_engine.templates[cur.project]["t1"])
    assert card.extensions == {"whimsy": {"goals": ["Map the fen"]}}
