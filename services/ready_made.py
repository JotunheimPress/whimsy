"""The story that comes with Whimsy, for playing before anything is made (CLEAR_START_PLAN.md S-3): Lantern Harbor,
a World with its era, cast, persona and campaign, imported as a seed pack.

Importing it again is safe: narrative_engine knows what a pack made by its seed ids, keeps those as they are (with the
player's edits) and only adds what is gone. So nothing here has to remember whether it was imported.
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent / "examples" / "worlds" / "lantern_harbor"
CAMPAIGN = "arrival"                 # the pack's own id for the campaign that is played


class NotHere(Exception):
    """The pack, or what it should have made, isn't there. The message is for the page."""


def pack_zip(folder: Path = PACK) -> bytes:
    """The pack's files as the zip narrative_engine takes."""
    if not (folder / "world.json").is_file():
        raise NotHere("The ready-made story isn't in this copy of Whimsy.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(folder.rglob("*.json")):
            z.write(p, p.relative_to(folder).as_posix())
    return buf.getvalue()


async def add(cur) -> dict:
    """Put it in the player's project: `{world_id, scenario_id, persona_id, name, latest}`. `latest` is the story of it played
    last, "" when there is none."""
    from services import campaign_view, catalog

    report = await campaign_view.ne(cur).import_seed_pack(pack_zip())
    world_id = report["world_id"]
    sc = next((s for s in await catalog.raw_all(cur, "scenario")
               if s.get("world_id") == world_id and s.get("seed_id") == CAMPAIGN), None)
    if sc is None or not sc.get("player_id"):
        raise NotHere("Lantern Harbor was added, but its campaign has nobody to play. Start it from Worlds → Campaigns.")
    latest = next((c["id"] for c in await campaign_view.all_campaigns(cur)
                   if c.get("world_id") == world_id and c.get("scenario_id") == sc["id"]), "")
    return {"world_id": world_id, "scenario_id": sc["id"], "persona_id": sc["player_id"], "latest": latest,
            "name": sc.get("name") or ""}
