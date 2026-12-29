"""The content rating of a card and of a campaign: narrative_engine holds stories to it, Whimsy stores it."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "appcode"))

from appcode.bff.people import People
from appcode.bff.studio import Studio
from models.schema import CharacterCard
from services import cards, catalog
from services.card_fields import CONTENT_RATINGS
from tests.fake_auth import signed_in
from ui.rating_text import HINT, RATINGS


def run(coro):
    return asyncio.run(coro)


def test_the_page_offers_what_the_engine_knows_and_says_who_it_is_not_for():
    assert {v for v, _ in RATINGS} == set(CONTENT_RATINGS)
    assert "under 18" in HINT


def test_a_card_keeps_its_rating_beside_its_other_settings(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    card = run(cards.create(cur, CharacterCard(name="Mara", extensions={"whimsy": {"starters": ["Hi"]}})))
    studio = Studio(_user=cur.claims)

    def stored():
        return narrative_engine.templates[cur.project][card.id]["extra"]["card"]["extensions"]["whimsy"]

    assert run(studio.load(card.id))["card"]["w_content_rating"] == ""
    assert run(studio.save(card.id, {"name": "Mara", "w_content_rating": "pg13"}))["ok"]
    assert stored() == {"starters": ["Hi"], "content_rating": "pg13"}
    assert run(studio.load(card.id))["card"]["w_content_rating"] == "pg13"
    run(studio.save(card.id, {"name": "Mara"}))                           # an old page: not sent, so kept
    assert stored()["content_rating"] == "pg13"
    r = run(studio.save(card.id, {"name": "Mara", "w_content_rating": "x18"}))
    assert not r["ok"] and r["field"] == "w_content_rating"
    run(studio.save(card.id, {"name": "Mara", "w_content_rating": ""}))
    assert stored() == {"starters": ["Hi"]}


def test_a_campaign_keeps_its_rating(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    people = People(_user=cur.claims)
    pid = run(people.save_preset("", {"name": "Storm", "content_rating": "pg"}))["id"]
    assert run(catalog.raw(cur, "scenario", pid))["content_rating"] == "pg"
    assert next(p for p in run(people.presets())["presets"] if p["id"] == pid)["content_rating"] == "pg"
