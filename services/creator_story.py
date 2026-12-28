"""A whole first story, set up step by step (CLEAR_START_PLAN.md S-6): the kind `story`.

    world      the fiction, and what always holds there
    era        one time in it
    cast       who is there; Whimsy speaks for them
    you        who the player is: someone new, one of the cast, or a persona they have
    beginning  the first campaign: where it opens, and what is happening

Unlike the other kinds nobody is interviewed: each step is a screen of fields to type in, and the AI helps with that one
step when asked (`creator.suggest`, `creator.fill`, or a document). Its prompts hold the steps up to this one, and only
this step's fields. Nothing is made until the player starts playing (D-11).

**Start playing** (`creator.play`) makes, in this order: the World; the era with its cast and campaign, as a seed pack; the
era's place in the World; the persona; the story. Each id is kept in the draft as it is made, so a try after a failure goes on
from there, with the draft as it is by then: until the story starts, everything can still be changed.

Who the player is, is theirs to choose: the AI is never asked for `you_kind`, `you_id`, or which of the cast they play.
An open `you_kind` means someone new. For a persona they have, the page sets `you_id` and `you_name`.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

from models.schema import Aspect, AspectState, Interview, Persona, World
from services import creator, npc
from services.creator_kinds import _fit, _named, _ne, _pack_zip, values

log = logging.getLogger(__name__)
CAMPAIGN = "beginning"                       # the campaign's id in the pack

NEW, CAST, MINE = "new", "cast", "mine"
YOU = ("you_name", "you_pronouns", "you_role", "you_about", "you_id")


def value(iv: Interview, key: str) -> Any:
    st = iv.aspects.get(key) or AspectState()
    return st.value if st.status not in ("open", "skipped") else None


def you_kind(iv: Interview) -> str:
    return value(iv, "you_kind") or NEW


def _wanted(iv: Interview, step: str) -> List[str]:
    """What the AI may write in a step. For someone from the cast, only what goes with who they are, once chosen."""
    if step == "you":
        if you_kind(iv) == MINE or (you_kind(iv) == CAST and not value(iv, "you_name")):
            return []
        if you_kind(iv) == CAST:
            return ["you_pronouns", "you_about"]
    return [a.key for a in STORY.aspects if a.step == step]


def _rules(iv: Interview, step: str) -> str:
    out = []
    if value(iv, "known_work") == "yes":
        out.append("The world is from a known work. Keep to what is true in that work at this time in it, use its own names, "
                   "and leave out anything you aren't sure of.")
    if step == "world" and value(iv, "known_work") != "yes" and not value(iv, "world_name"):
        out.append("Make up a new world, not one from an existing book, film, show or game.")
    name = value(iv, "you_name")
    if step == "cast":
        out.append("These are the people the player can meet, not the player.")
    if step == "you" and you_kind(iv) == CAST:
        out.append(f"The player plays {name}, one of the cast. Write what {name} knows, remembers and believes at the moment this "
                   "era starts. Say nothing that happens later or that they haven't found out yet, not even as a hint. Write it in the third person.")
    elif step == "you":
        out.append("This is the character the player will play, someone new who isn't one of the cast. Describe who they are, never what "
                   "they will choose to do. Write it in the third person.")
    if step == "beginning":
        out.append((f"The player plays {name}. " if name else "") + "Never decide what the player's character does, says or "
                   "feels, and don't list them among who is there.")
    return " ".join(out)


def _who(kind: str, name: Any) -> str:
    return f"{CAST}:{str(name or '').lower()}" if kind == CAST else kind


def _changed(iv: Interview, key: str, before: Any) -> None:
    """Another choice of who to play: what was written belongs to the one before. It is kept beside the draft, and comes
    back if they are chosen again, so trying another choice loses nothing."""
    if key == "you_kind":
        was, now = _who(before or NEW, value(iv, "you_name")), you_kind(iv)
        kept = YOU
    elif key == "you_name" and you_kind(iv) == CAST:
        was, now = _who(CAST, before), _who(CAST, value(iv, "you_name"))
        kept = tuple(k for k in YOU if k != "you_name")
    else:
        return
    if was == now:
        return
    drafts: Dict[str, Any] = iv.context.setdefault("you", {})
    drafts[was] = {k: iv.aspects[k].model_dump() for k in kept if k in iv.aspects}
    back = drafts.get(now) or {}
    for k in kept:
        iv.aspects[k] = AspectState(**back[k]) if k in back else AspectState()


# --- what is still needed, and what will be left out ------------------------------------------------------------
def people(iv: Interview) -> List[Dict[str, str]]:
    """The cast's lines as `{id, name, role, about}`, each name once."""
    out: List[Dict[str, str]] = []
    for line in value(iv, "cast") or []:
        name, role, about = _named(line)
        if name and name.lower() not in [p["name"].lower() for p in out]:
            cid = npc.clean_id(name)
            if not cid or cid in [p["id"] for p in out]:
                cid = f"person_{len(out) + 1}"
            out.append({"id": cid, "name": name[:80], "role": role, "about": about})
    return out


def _played(iv: Interview) -> Dict[str, str]:
    """Who of the cast the player plays, {} when none (or they aren't in the cast any more)."""
    name = str(value(iv, "you_name") or "").lower()
    return next((p for p in people(iv) if p["name"].lower() == name), {}) if you_kind(iv) == CAST else {}


def _present(iv: Interview) -> tuple:
    """`([ids], [names that aren't in the cast])` of who is there at the start, without the one who is played."""
    ids = {p["name"].lower(): p["id"] for p in people(iv)}
    you = _played(iv).get("id") or str(value(iv, "you_name") or "").lower()
    here, unknown = [], []
    for line in value(iv, "present") or []:
        # The model copies the whole line from the cast, or writes "Sera (you)": only the name counts.
        name = re.sub(r"\s*\([^)]*\)\s*$", "", _named(line)[0]) or line
        cid = _fit(name, ids)
        if you and you in (cid, name.lower()):
            continue
        if cid and cid not in here:
            here.append(cid)
        elif not cid:
            unknown.append(name)
    return here, unknown


def ready(iv: Interview) -> Dict[str, List[str]]:
    """`missing`: the fields to fill before starting. `notes`: what will happen that the player may not expect."""
    missing = [a.key for a in STORY.aspects if a.required and value(iv, a.key) is None]
    if you_kind(iv) == MINE:
        missing += [] if value(iv, "you_id") else ["you_id"]
    elif not (_played(iv) if you_kind(iv) == CAST else value(iv, "you_name")):
        missing.append("you_name")
    notes = [f"{n} isn't in the cast, so they are left out of the first scene." for n in _present(iv)[1]]
    name = value(iv, "you_name")
    if you_kind(iv) != CAST and name and str(name).lower() in [p["name"].lower() for p in people(iv)]:
        notes.append(f"{name} is also in the cast, so there would be two. Take them out of the cast, or play them from it.")
    order = [a.key for a in STORY.aspects]
    return {"missing": sorted(missing, key=order.index), "notes": notes}


# --- Start playing ----------------------------------------------------------------------------------------------
def _files(iv: Interview, cur=None) -> Dict[str, Any]:
    """The era, its cast and its campaign as a seed pack, and beside it the World and who is played."""
    if missing := ready(iv)["missing"]:
        labels = {a.key: a.label.lower() for a in STORY.aspects} | {"you_id": "who you play"}
        raise creator.CreatorError("Still needed: " + ", ".join(labels[k] for k in missing) + ".")
    v, cast = values(iv), people(iv)
    seed = npc.clean_id(f"story_{iv.id}")       # not from a name: those may change between two tries
    files: Dict[str, Any] = {"world.json": {"id": seed, "name": v["era_name"], "description": v["era_about"],
                                            "cast": [p["id"] for p in cast], "lore": []}}
    for p in cast:
        files[f"characters/{p['id']}.json"] = {
            "id": p["id"], "name": p["name"], "role": p["role"][:40],
            "description": "\n\n".join(x for x in (f"Role: {p['role']}." if p["role"] else "", p["about"]) if x)}
    here = _present(iv)[0]
    files[f"scenarios/{CAMPAIGN}.json"] = {
        "id": CAMPAIGN, "name": v.get("campaign_name") or v["era_name"], "world_id": seed, "premise": v.get("want", ""),
        "start_location": v.get("start_place", ""), "cast": here, "initial_state": {"active_npc_ids": here},
        "opening": [{"kind": "narrator", "text": v["opening"]}]}
    you = {k: v.get(k, "") for k in YOU}
    files["_world"] = {"name": v["world_name"], "description": v["world_about"], "rules": "\n".join(v.get("world_rules") or [])}
    files["_you"] = {**you, "kind": you_kind(iv), "you_name": _played(iv).get("name") or you["you_name"]}
    return files


def _check(files: Dict[str, Any], cur=None) -> Dict[str, Any]:
    return {"warnings": [], "summary": files["_world"]["name"]}


async def _world(cur, want: Dict[str, str], made: Dict[str, Any]) -> str:
    """The World: the one an earlier try made, as the draft has it now, or a new one."""
    from services import catalog

    stored = await catalog.raw(cur, "world", made.get("world") or "")
    if stored is None and (sent := made.get("world_sent")):     # the answer to an earlier try never came: it may be there
        stored = next((w for w in await catalog.raw_all(cur, "world") if w.get("kind") == "setting"
                       and all((w.get(k) or "") == x for k, x in sent.items())), None)
    if stored is None:
        made["world_sent"] = want
    base = catalog.world_from_ne(stored) if stored is not None else World(kind="setting")
    body = catalog.world_to_ne(base.model_copy(update=want), stored)
    saved = await catalog.put(cur, "world", body, stored["id"] if stored is not None else "")
    if saved is None:
        raise creator.CreatorError("The world couldn't be saved. Try again.")
    made["world"] = saved["id"]
    return saved["id"]


async def _persona(cur, you: Dict[str, str], era: Dict[str, Any], made: Dict[str, Any]) -> str:
    """Who is played: theirs, one of the cast (`adopt`), or someone new. The one an earlier try made is used again if it
    is still who they play, with what the draft says now."""
    from services import adopt, cards, catalog, persona_io

    if you["kind"] == MINE:
        if await catalog.raw(cur, "player", you["you_id"]) is None:
            raise creator.CreatorError("That persona isn't there any more. Choose again who you play.")
        return you["you_id"]
    who = _who(you["kind"], you["you_name"])
    if you["kind"] == CAST:
        names = {c["id"]: c["name"] for c in await cards.names(cur)}
        card = next((c for c in era.get("cast") or [] if names.get(c, "").lower() == you["you_name"].lower()), "")
        try:
            p = await adopt.adopt(cur, card, you["you_about"] or None)
        except adopt.CantPlay as exc:
            raise creator.CreatorError(str(exc)) from exc
        want = {k: x for k, x in (("background", you["you_about"]), ("pronouns", you["you_pronouns"])) if x}
    else:
        want = persona_io.clean({"name": you["you_name"], "pronouns": you["you_pronouns"], "title": you["you_role"],
                                 "background": you["you_about"]})
        before = made.get("persona") or {}
        p = await catalog.persona(cur, before.get("id") or "") if before.get("who") == who else None
        if p is None and before.get("who") == who and (sent := before.get("sent")):                    # as the World
            p = next((x for x in await catalog.personas(cur) if all(getattr(x, k) == v for k, v in sent.items())), None)
        if p is None:
            made["persona"] = {"who": who, "id": "", "sent": want}
            p = await catalog.save_persona(cur, Persona(**want), None, new=True)
    if p is not None and any(getattr(p, k) != x for k, x in want.items()):
        p = await catalog.save_persona(cur, p.model_copy(update=want), await catalog.raw(cur, "player", p.id))
    if p is None:
        raise creator.CreatorError("Your persona couldn't be saved. Try again.")
    made["persona"] = {"who": who, "id": p.id}
    return p.id


async def _start(files: Dict[str, Any], cur) -> Dict[str, Any]:
    return await _ne(_make(files, cur))


async def _make(files: Dict[str, Any], cur) -> Dict[str, Any]:
    from services import campaign_view, catalog

    made, ne = files.setdefault("_made", {}), campaign_view.ne(cur)
    world_id = await _world(cur, files["_world"], made)
    # Found again by its seed id; `replace` brings what was changed since the last try.
    again = "era" in made
    made.setdefault("era", "")
    report = await ne.import_seed_pack(_pack_zip(files), replace=True if again else None)
    era_id = made["era"] = report["world_id"]
    era = await catalog.raw(cur, "world", era_id)
    if era is not None and era.get("builds_on") != world_id:
        era = await catalog.put(cur, "world", {**era, "builds_on": world_id}, era_id)
    sc = next((s for s in await catalog.raw_all(cur, "scenario")
               if s.get("world_id") == era_id and s.get("seed_id") == CAMPAIGN), None)
    if era is None or sc is None:
        raise creator.CreatorError("The story engine didn't keep all of it. Try again.")
    name = files[f"scenarios/{CAMPAIGN}.json"]["name"]
    story = next((c["id"] for c in await campaign_view.all_campaigns(cur) if c.get("scenario_id") == sc["id"]), "")
    if not story:
        persona_id = await _persona(cur, files["_you"], era, made)
        story = (await ne.create_campaign({"world_id": era_id, "player_id": persona_id, "scenario_id": sc["id"],
                                           "name": name}))["campaign"]["id"]
        try:
            if not await catalog.default_id(cur):
                await catalog.set_default(cur, persona_id)
        except Exception:  # noqa: BLE001 - the story stands; only the "in use" mark is missing
            log.warning("story %s started, but its persona wasn't marked in use", story, exc_info=True)
    return {"open": f"#/campaign/{story}", "label": name, "campaign_id": story, "scenario_id": sc["id"], "world_id": era_id}


def _a(step: str, key: str, label: str, hint: str, chars: int, items: Optional[int] = None, **more) -> Aspect:
    return Aspect(step=step, key=key, label=label, hint=hint, max_chars=chars, required=more.pop("required", False),
                  **({"shape": "list", "max_items": items} if items else {}), **more)


STORY = creator.register(creator.Kind(
    name="story", label="a story to play", intro="Let's set up your story.",
    extra_rules="Be concrete, and write in plain words.",
    aspects=[
        _a("world", "world_name", "The world's name", "What the fiction is called.", 120, required=True),
        _a("world", "world_about", "What it is", "What this world is like and what is possible there, in any time.", 800, required=True),
        _a("world", "world_rules", "What always holds there", "Rules that are true in every time of this world, one each.", 300, 8),
        _a("world", "known_work", "From a known work", "Whether it is from an existing book, film, show or game.", 10,
           shape="choice", choices=["yes", "no"]),
        _a("era", "era_name", "The era's name", "One time in this world, named in a few words.", 120, required=True),
        _a("era", "era_about", "What is going on then", "Where things stand at that time: events, tensions, who holds power.", 800,
           required=True),
        _a("cast", "cast", "Who is there", "Two to five people of this era, one each as: Name - role - what they're like.", 500, 10),
        _a("you", "you_kind", "Who you play", "", 10, shape="choice", choices=[NEW, CAST, MINE], told=False),
        _a("you", "you_name", "Your character's name", "What they are called.", 120),
        _a("you", "you_pronouns", "Your character's pronouns", "she/her, he/him, they/them…", 40),
        _a("you", "you_role", "Your character's role", "Who they are in a few words: a job, a title.", 120),
        _a("you", "you_about", "About your character", "Where they come from, what they are like and what they know at the start.", 1200),
        _a("you", "you_id", "", "", 80, told=False),
        _a("beginning", "campaign_name", "The campaign's name", "A short title for this story.", 120),
        _a("beginning", "start_place", "Where it starts", "The place of the first scene.", 120),
        _a("beginning", "opening", "The opening", "Two to four sentences, said to the player as \"you\": where they are, and "
           "what they see and hear happening. End where they can act.", 1200,
           required=True),
        _a("beginning", "present", "Who is there at the start", "Only their names, as in the cast, and only those in the first scene.", 80, 8),
        _a("beginning", "want", "What you want", "What the player's character is after as the story opens, in a sentence.", 300),
    ],
    wanted=_wanted, step_rules=_rules, changed=_changed, ready=ready,
    generate=_files, check=_check, do_import=_start))
