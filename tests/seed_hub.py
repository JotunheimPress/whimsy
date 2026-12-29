"""A hub folder for the browser smoke test: a World, an era in it with two characters and a secret each, and a style.

    .venv/bin/python -m tests.seed_hub DIR          # needs bifrost with its `hub` extra
"""
from __future__ import annotations

import sys
from pathlib import Path

from bifrost.hub import Folder, Item, Manifest, Person, Suggestion, write

WORLD, ERA, STYLE = "smoke-world-00000001", "smoke-winter-00000002", "smoke-ink-00000005"
FIRST, SECOND = "smoke-first-00000003", "smoke-second-00000004"


def items():
    def entry(who, n):
        return {"id": f"s{n}", "name": f"Secret {n}", "content": f"SMOKE-SECRET-{n}", "visibility": "restricted", "access": [who]}
    people = (Person(FIRST, "Smoke First"), Person(SECOND, "Smoke Second"))
    yield dict(kind="setting", id=WORLD, name="Smoke World"), {
        "name": "Smoke World", "description": "A place.", "lore": [{"id": "l1", "name": "Tides", "content": "They turn."}]}
    yield dict(kind="era", id=ERA, name="Smoke Winter", characters=people, suggests=(
        Suggestion("setting", WORLD, "Smoke World", "Tides are explained there."),
        Suggestion("style", STYLE, "Smoke Ink", ""))), {
        "name": "Smoke Winter", "description": "Cold.", "rules": "No thaw.", "narrator_guidance": "Slowly.",
        "writing_style": "SMOKE-STYLE, short and dry.",
        "lore": [entry(FIRST, 1), entry(SECOND, 2)]}
    for hub_id, name in ((FIRST, "Smoke First"), (SECOND, "Smoke Second")):
        yield dict(kind="character", id=hub_id, name=name), {"name": name, "description": "From the hub."}
    yield dict(kind="style", id=STYLE, name="Smoke Ink"), {
        "schema": "npc_maker.portrait_template", "version": 1, "name": "Smoke Ink", "style": {"medium": "ink drawing"},
        "model": {"family": "sdxl", "checkpoint": "smoke.safetensors", "width": 832, "height": 1216, "steps": 30,
                  "sampler": "euler", "scheduler": "normal", "cfg": 6.0, "negative": ""}}


def main(argv: list[str]) -> int:
    to = Path(argv[0])
    to.mkdir(parents=True, exist_ok=True)
    for about, content in items():
        Folder("Halo", to).add(write(Item(Manifest(version=1, by="Smoke", basis="original", licence="CC0", rating="everyone",
                                                   about="From the hub <b>unescaped</b>", **about), content)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
