"""A playthrough's row on the Campaigns page (ui/campaigns.py): its subtitle and the search, as plain Python so the
tests can run them (tests/test_campaigns_ne.py; CAMPAIGN_SCENARIO_PLAN.md S-3)."""
from __future__ import annotations

from ui.play_as import CAST


def subtitle(c: dict) -> str:
    """`<world> · <scenario> · <character> — <place> · <date>`, each part left out when empty."""
    what = " · ".join(x for x in (c.get("world"), c.get("scenario"), c.get("persona")) if x)
    where = " · ".join(x for x in (c.get("place"), c.get("date")) if x)
    return what + (" — " + where if where else "")


def matches(c: dict, query: str) -> bool:
    """Every word of the search is in the campaign's name, world, scenario, character or place."""
    hay = " ".join(str(c.get(k) or "") for k in ("name", "world", "scenario", "persona", "place")).lower()
    return all(w in hay for w in str(query or "").lower().split())


NO_CAMPAIGN = "Without a campaign"
DELETED = "From campaigns that were deleted"


def groups(data: dict, query: str = "") -> list:
    """The page's sections: each campaign with its playthroughs under it, the one played last first, then those
    nobody has played, by name; then playthroughs without one. `[{id, name, world, about, plays}]`: `id` is "" when
    there is nothing to start. A search keeps the playthroughs it matches, and campaigns whose own name or world do."""
    known = {s["id"]: {"id": s["id"], "name": s["name"], "world": s.get("world", ""),
                       "about": s.get("description", ""), "plays": []} for s in data.get("scenarios") or []}
    rest = {name: {"id": "", "name": name, "world": "", "about": "", "plays": []} for name in (NO_CAMPAIGN, DELETED)}
    for c in sorted(data.get("campaigns") or [], key=lambda c: c.get("updated_at") or "", reverse=True):
        if matches(c, query):
            sid = c.get("scenario_id") or ""
            (known.get(sid) or rest[DELETED if sid else NO_CAMPAIGN])["plays"].append(c)
    played = sorted((g for g in known.values() if g["plays"]), key=lambda g: g["plays"][0].get("updated_at") or "",
                    reverse=True)
    unplayed = [g for g in known.values() if not g["plays"] and matches({"scenario": g["name"], "world": g["world"]}, query)]
    return played + unplayed + [g for g in rest.values() if g["plays"]]


def play_words(g: dict) -> tuple:
    """A campaign's two buttons, "" for none: going on with the one time it is played, and playing from the start.
    Played more than once, each is in the list under it (CLEAR_START_PLAN.md D-2)."""
    n = len(g["plays"])
    return ("Continue" if n == 1 else ""), ("" if not g["id"] else "Play it again from the start" if n else "Play")


def lead_text(data: dict) -> str:
    """The page's first line. "Playthrough" is only there once a campaign has more than one."""
    camps, n = data.get("campaigns") or [], len(data.get("scenarios") or [])
    ids = [c.get("scenario_id") for c in camps if c.get("scenario_id")]
    out = f"{n} campaign{'' if n == 1 else 's'}"
    if len(ids) == len(set(ids)):
        return f"{out}. A campaign is a story you play in an era of a world."
    return f"{out}, {len(camps)} playthroughs. A playthrough is one time you play a campaign."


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
    if pid.startswith(CAST):                              # one of the cast: their persona when there is one, in their era
        cid = pid[len(CAST):]
        mine = next((p["id"] for p in data.get("personas") or [] if p.get("template_id") == cid), "")
        eras = [w["id"] for w in data["worlds"] if any(c["id"] == cid for c in w.get("people") or [])]
        era = scen["world_id"] if scen else next(iter(eras), "")
        return (era, scen["id"] if scen else "", mine or (pid if era in eras else ""))
    return ((scen or {}).get("world_id", ""), scen["id"] if scen else "", pid if known else "")

