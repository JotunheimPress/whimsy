"""Personas, worlds and presets as narrative_engine keeps them (WHIMSY_SERVICES_PLAN.md S-5).

In the player's project a persona is a **player character**, a world a **world**, and a preset (a scenario)
a **scenario**. The page keeps today's shapes (`Persona`, `World`, `RelationshipPreset`, D-9); this module
maps them, as narrative_engine's `adventure.py` does for packs:

| Whimsy                         | narrative_engine                                          |
|--------------------------------|-----------------------------------------------------------|
| `Persona.is_default` ("Use")   | `chat-settings.default_player_id`                         |
| `World.lore`, preset `lore`    | `lore` (a lore entry's `min_stage` in its extensions)     |
| preset `persona_id`            | scenario `player_id`                                      |
| preset sliders, `character_id`, `style`, `scenario_note` | scenario `extra.preset` (`PRESET_ONLY`) |
| scene button target her / me  | `core` / `player`                                         |

What narrative_engine keeps that Whimsy doesn't show (a player's `groups`, a scenario's `premise`, `extra`
from other apps, `seed_id`s) survives a save: each write starts from the stored record.

Everything here takes the request's `Ctx` (its `project`); errors are services/cards.py's (`NoProject`,
`ne_client.ServiceDown`, `ne_client.Refused`); a missing item is None (get) or False (delete).
"""
from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from models.schema import LorebookEntry, Persona, RelationshipPreset, World
from services.card_template import lore_in, lore_out
from services.cards import PAGE, _ne
from services.ne_client import Refused

# narrative_engine's adventure.PRESET_ONLY: a preset's fields a scenario has no place for.
PRESET_ONLY = ("character_id", "power_dynamic", "social_acceptance", "affection", "trust", "attraction",
               "tension", "emotional_intimacy", "physical_willingness", "scenario_note", "style")
PLAYER_FIELDS = ("name", "title", "pronouns", "description", "background", "appearance", "writing_style", "age",
                 "origin", "family", "personality", "abilities", "limitations", "secrets", "control", "guard",
                 "image", "extra", "template_id")
WORLD_FIELDS = ("seed_id", "name", "description", "rules", "narrator_guidance", "writing_style",
                "writing_style_off", "cast", "relationship_mode",
                "kind", "builds_on", "starts", "ends", "timeline", "extra", "created_at", "updated_at")
SCENARIO_FIELDS = ("world_id", "seed_id", "name", "description", "start_date", "start_location", "cast",
                   "members", "people", "opening", "initial_state", "story", "starts_on", "timeline",
                   "rules", "narrator_guidance", "writing_style", "writing_style_off", "content_rating", "leaves_out", "created_at", "updated_at")
TIMELINE_MAX = 200                                       # narrative_engine's models.TIMELINE_MAX
TARGET_OUT = {"her": "core", "me": "player"}
TARGET_IN = {v: k for k, v in TARGET_OUT.items()}
_STORED = ("id", "project_id", "created_at", "updated_at")


# --- storage, any kind ------------------------------------------------------------------------------------
async def raw_all(cur, kind: str) -> List[Dict[str, Any]]:
    """Every item of `kind` ("player", "world", "scenario"), every page."""
    ne, out, cursor = _ne(cur), [], None
    while True:
        got = await getattr(ne, f"list_{kind}")(limit=PAGE, cursor=cursor)
        out += got.get("items") or []
        cursor = got.get("next_cursor")
        if not cursor:
            return out


async def raw(cur, kind: str, item_id: str) -> Optional[Dict[str, Any]]:
    if not item_id:
        return None
    try:
        return await getattr(_ne(cur), f"get_{kind}")(item_id)
    except Refused as exc:
        if exc.status == 404:
            return None
        raise


async def put(cur, kind: str, body: Dict[str, Any], item_id: str = "") -> Optional[Dict[str, Any]]:
    """Replace `item_id` (None when it is gone), or create when there is no id."""
    ne = _ne(cur)
    if not item_id:
        return await getattr(ne, f"create_{kind}")(body)
    try:
        return await getattr(ne, f"replace_{kind}")(item_id, body)
    except Refused as exc:
        if exc.status == 404:
            return None
        raise


async def delete(cur, kind: str, item_id: str) -> bool:
    """False when it was already gone. narrative_engine refuses (`Refused`, 400) a world that still has
    scenarios, and a player character a campaign is played with."""
    try:
        return bool((await getattr(_ne(cur), f"delete_{kind}")(item_id)).get("ok"))
    except Refused as exc:
        if exc.status == 404:
            return False
        raise


def _base(base: Optional[Dict[str, Any]], drop=()) -> Dict[str, Any]:
    return {k: v for k, v in (base or {}).items() if k not in _STORED and k not in drop}


def _lore(entries) -> List[Dict[str, Any]]:
    return [lore_in(e if isinstance(e, LorebookEntry) else LorebookEntry(**e)) for e in entries or []]


def _lore_back(entries) -> List[LorebookEntry]:
    return [lore_out(e) for e in entries or [] if isinstance(e, dict)]


def _beats(items, table: Dict[str, str]) -> List[Dict[str, Any]]:
    return [{**b, "target": table.get(b.get("target"), b.get("target"))} for b in items or [] if isinstance(b, dict)]


# --- personas = player characters ---------------------------------------------------------------------------
def persona_to_player(p: Persona, base: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    d = p.model_dump()
    return {**_base(base), **{k: d[k] for k in PLAYER_FIELDS}, "id": p.id}


def player_to_persona(d: Dict[str, Any], default_id: str = "") -> Persona:
    return Persona(**{k: d[k] for k in PLAYER_FIELDS if d.get(k) is not None or k == "image"},
                   id=d.get("id") or "", is_default=bool(default_id) and d.get("id") == default_id)


async def default_id(cur) -> str:
    """The persona in use ("Use" on Personas): narrative_engine's `default_player_id`."""
    return str((await _ne(cur).get_chat_settings()).get("default_player_id") or "")


async def set_default(cur, player_id: str) -> None:
    """Mark this persona in use; "" clears it."""
    await _ne(cur).change_chat_settings({"default_player_id": player_id or ""})


async def personas(cur) -> List[Persona]:
    """Every persona, by name, with `is_default` on the one in use."""
    in_use = await default_id(cur)
    return sorted((player_to_persona(d, in_use) for d in await raw_all(cur, "player")),
                  key=lambda p: p.name.lower())


async def persona(cur, persona_id: str) -> Optional[Persona]:
    d = await raw(cur, "player", persona_id)
    return player_to_persona(d, await default_id(cur)) if d is not None else None


async def save_persona(cur, p: Persona, base: Optional[Dict[str, Any]] = None, new: bool = False) -> Optional[Persona]:
    """Store `p` (a new one when `new`), then its "Use" mark: marking it takes the mark off any other,
    since narrative_engine keeps one. None when it is gone."""
    d = await put(cur, "player", persona_to_player(p, base), "" if new else p.id)
    if d is None:
        return None
    in_use = await default_id(cur)
    if p.is_default and in_use != d["id"]:
        await set_default(cur, d["id"])
        in_use = d["id"]
    elif not p.is_default and in_use == d["id"]:
        await set_default(cur, "")
        in_use = ""
    return player_to_persona(d, in_use)


def iso_day(v) -> str:
    """An ISO day, or "" for nothing; anything else is a ValueError."""
    from datetime import date

    text = str(v or "").strip()
    return date.fromisoformat(text).isoformat() if text else ""


def clean_timeline(events) -> List[Dict[str, Any]]:
    """Events as narrative_engine takes them, by day, each with an id. A ValueError says what to fix."""
    out, seen = [], set()
    for e in events or []:
        if not isinstance(e, dict):
            continue
        e, name = dict(e), str(e.get("name") or "").strip() or "an event without a name"
        for k in ("on", "until"):
            try:
                e[k] = iso_day(e.get(k))
            except ValueError:
                raise ValueError(f"{name}: its day should be like 1912-04-14") from None
        if not e["on"]:
            raise ValueError(f"{name} needs its day")
        if e["until"] and e["until"] < e["on"]:
            raise ValueError(f"{name} ends before it begins")
        if not e.get("id") or e["id"] in seen:
            e["id"] = uuid.uuid4().hex[:12]
        seen.add(e["id"])
        out.append(e)
    if len(out) > TIMELINE_MAX:
        raise ValueError(f"a timeline has at most {TIMELINE_MAX} events")
    return sorted(out, key=lambda e: (e["on"], e["until"]))


# --- worlds -------------------------------------------------------------------------------------------------
def world_to_ne(w: World, base: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    d = w.model_dump()
    return {**_base(base), **{k: d[k] for k in WORLD_FIELDS}, "id": w.id, "lore": _lore(w.lore)}


def clean_world(world: World) -> World:
    """Lore ids unique within the world (who knows each one points at it)."""
    seen: set = set()
    for e in world.lore:
        if not e.id or e.id in seen:
            e.id = uuid.uuid4().hex[:12]
        seen.add(e.id)
    world.cast = list(dict.fromkeys(c for c in world.cast if c))
    return world


def world_from_ne(d: Dict[str, Any]) -> World:
    return World(**{k: d[k] for k in WORLD_FIELDS if d.get(k) is not None}, id=d.get("id") or "",
                 lore=_lore_back(d.get("lore")))


async def worlds(cur) -> List[World]:
    return sorted((world_from_ne(d) for d in await raw_all(cur, "world")), key=lambda w: w.name.lower())


async def world(cur, world_id: str) -> Optional[World]:
    d = await raw(cur, "world", world_id)
    return world_from_ne(d) if d is not None else None


async def world_whole(cur, world_id: str) -> Optional[World]:
    """A world as its stories have it: its setting's description, rules, narration and lore in it too, its own
    entry standing in for the setting's by id or name (narrative_engine's layers.compose). Only for reading."""
    w = await world(cur, world_id)
    return whole(w, await world(cur, w.builds_on) if w.builds_on else None) if w is not None else None


def whole(w: World, s: Optional[World]) -> World:
    """`w` with its setting `s` in it (`world_whole`)."""
    if s is None or s.kind != "setting":
        return w

    def name(e) -> str:
        return " ".join(e.name.lower().split())
    ids, names = {e.id for e in w.lore}, {name(e) for e in w.lore} - {""}
    both = {k: "\n\n".join(t for t in (getattr(s, k).strip(), getattr(w, k).strip()) if t)
            for k in ("description", "rules", "narrator_guidance")}
    return w.model_copy(update={**both, "lore": [e for e in s.lore if e.id not in ids and name(e) not in names] + w.lore})


def played(all_worlds: List[World]) -> List[World]:
    """The worlds something can be played in: all but the settings (WORLD_ERAS_PLAN.md S-2)."""
    return [w for w in all_worlds if w.kind != "setting"]


# --- presets = scenarios ------------------------------------------------------------------------------------
def preset_to_scenario(p: RelationshipPreset, base: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    d = p.model_dump()
    old = _base(base)
    extra = dict(old.get("extra") or {}) if isinstance(old.get("extra"), dict) else {}
    extra["preset"] = {k: d[k] for k in PRESET_ONLY}
    return {**old, **{k: d[k] for k in SCENARIO_FIELDS}, "id": p.id, "player_id": p.persona_id,
            "lore": _lore(p.lore), "scene_beats": _beats(p.scene_beats, TARGET_OUT), "extra": extra}


def scenario_to_preset(d: Dict[str, Any]) -> RelationshipPreset:
    extra = d.get("extra") if isinstance(d.get("extra"), dict) else {}
    preset = extra.get("preset") if isinstance(extra.get("preset"), dict) else {}
    return RelationshipPreset(**{k: d[k] for k in SCENARIO_FIELDS if d.get(k) is not None},
                              **{k: preset[k] for k in PRESET_ONLY if preset.get(k) is not None},
                              id=d.get("id") or "", persona_id=d.get("player_id") or "",
                              lore=_lore_back(d.get("lore")), scene_beats=_beats(d.get("scene_beats"), TARGET_IN))


async def presets(cur) -> List[RelationshipPreset]:
    return sorted((scenario_to_preset(d) for d in await raw_all(cur, "scenario")), key=lambda p: p.name.lower())


async def preset(cur, preset_id: str) -> Optional[RelationshipPreset]:
    d = await raw(cur, "scenario", preset_id)
    return scenario_to_preset(d) if d is not None else None


# --- cast membership (#90), across worlds and scenarios ------------------------------------------------------
def membership_of(card_id: str, all_worlds: List[World], all_presets: List[RelationshipPreset]) -> dict:
    """The worlds and world scenarios a cast member belongs to, as id lists."""
    return {"worlds": [w.id for w in all_worlds if card_id in w.cast],
            "scenarios": [sc.id for sc in all_presets if sc.world_id and card_id in sc.members]}


async def set_membership(cur, card_id: str, want_worlds, want_scenarios) -> dict:
    """Make `card_id` a member of exactly these worlds and world scenarios (the rules the in-repo engine had):
    joining a scenario joins its world, leaving a world leaves its scenarios, leaving a scenario also leaves
    its cast at the start. Scenarios without a world aren't touched. Only what changes is written."""
    from datetime import datetime

    stored_w = {d["id"]: d for d in await raw_all(cur, "world")}
    stored_s = {d["id"]: d for d in await raw_all(cur, "scenario") if d.get("world_id") in stored_w}
    all_w = {i: world_from_ne(d) for i, d in stored_w.items()}
    all_s = {i: scenario_to_preset(d) for i, d in stored_s.items()}
    want_sc = {str(x) for x in want_scenarios or []} & set(all_s)
    want_w = ({str(x) for x in want_worlds or []} | {all_s[x].world_id for x in want_sc}) & set(all_w)
    now = datetime.now().isoformat()
    for wid, w in all_w.items():
        if (card_id in w.cast) != (wid in want_w):
            w.cast = [c for c in w.cast if c != card_id] + ([card_id] if wid in want_w else [])
            w.updated_at = now
            await put(cur, "world", world_to_ne(w, stored_w[wid]), wid)
    for sid, sc in all_s.items():
        keep = sid in want_sc and sc.world_id in want_w
        if (card_id in sc.members) != keep:
            sc.members = [c for c in sc.members if c != card_id] + ([card_id] if keep else [])
            if not keep:
                sc.cast = [c for c in sc.cast if c != card_id]
            sc.updated_at = now
            await put(cur, "scenario", preset_to_scenario(sc, stored_s[sid]), sid)
    return membership_of(card_id, list(all_w.values()), list(all_s.values()))


async def leave_scenarios(cur, world_id: str, gone: set) -> None:
    """Leaving a world leaves its scenarios (#90): take `gone` out of each of its scenarios."""
    from datetime import datetime

    if not gone:
        return
    for d in await raw_all(cur, "scenario"):
        if d.get("world_id") != world_id:
            continue
        sc = scenario_to_preset(d)
        if gone & set(sc.members):
            sc.members = [c for c in sc.members if c not in gone]
            sc.cast = [c for c in sc.cast if c not in gone]
            sc.updated_at = datetime.now().isoformat()
            await put(cur, "scenario", preset_to_scenario(sc, d), sc.id)


async def join_world(cur, world_id: str, members: List[str]) -> None:
    """A scenario is a storyline in its world: its members are in the world's cast too."""
    from datetime import datetime

    d = await raw(cur, "world", world_id)
    if d is None:
        return
    w = world_from_ne(d)
    missing = [c for c in members if c not in w.cast]
    if missing:
        w.cast = w.cast + missing
        w.updated_at = datetime.now().isoformat()
        await put(cur, "world", world_to_ne(w, d), world_id)
