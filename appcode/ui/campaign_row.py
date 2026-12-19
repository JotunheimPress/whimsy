"""A campaign's row on the Campaigns page (ui/campaigns.py): its subtitle and the search, as plain Python so the
tests can run them (tests/test_campaigns_ne.py; CAMPAIGN_SCENARIO_PLAN.md S-3)."""
from __future__ import annotations


def subtitle(c: dict) -> str:
    """`<world> · <scenario> · <character> — <place> · <date>`, each part left out when empty."""
    what = " · ".join(x for x in (c.get("world"), c.get("scenario"), c.get("persona")) if x)
    where = " · ".join(x for x in (c.get("place"), c.get("date")) if x)
    return what + (" — " + where if where else "")


def matches(c: dict, query: str) -> bool:
    """Every word of the search is in the campaign's name, world, scenario, character or place."""
    hay = " ".join(str(c.get(k) or "") for k in ("name", "world", "scenario", "persona", "place")).lower()
    return all(w in hay for w in str(query or "").lower().split())


def start_choice(arg: str, data: dict) -> tuple | None:
    """`#/campaigns/start/<scenario_id>/<persona_id>` (CAMPAIGN_SCENARIO_PLAN.md S-4): what the wizard opens with,
    `(world_id, scenario_id, persona_id)`, from the page's overview. A scenario or persona that isn't there is left
    out (the player chooses); None when the route isn't a start or there is no world to play in."""
    parts = str(arg or "").split("/")
    if parts[0] != "start" or not data.get("worlds"):
        return None
    sid, pid = (parts + ["", ""])[1:3]
    scen = next((s for s in data.get("scenarios") or [] if s.get("id") == sid), None)
    known = any(p.get("id") == pid for p in data.get("personas") or [])
    return ((scen or {}).get("world_id", ""), scen["id"] if scen else "", pid if known else "")

