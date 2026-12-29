"""Create with AI kinds (#63): a character (an NPC card) and a player character (a persona).

Each ends in a Whimsy import format that the existing importers read, and goes through
them on Import:

- **character**: a Character Card V2 (`card_io.card_to_spec`) with Whimsy's RPG fields in
  `extensions.whimsy` (speech style, goals, secret ids, agency) and its People in
  `extensions.whimsy.people`. Each secret is a narrator-only lore entry in the card's book,
  listed in `secret_ids`, so in a campaign only they know it. Opens in the Studio.
- **player_character**: a `whimsy_persona` file (`persona_io.export`) with the RPG persona
  fields (age, origin, family, personality, abilities, limitations, secrets, control, guard,
  writing style). Opens in the persona editor.

Started from a world (`Interview.context`), the prompts know the world's rules, cast and
lore, and an imported character joins the world's cast. Relationships to others are People
rows (name, relation, how they feel): in a campaign, a name that matches someone in the cast
links to them (cast.build), so no ids need to be known here.

**Everything is read from and written to narrative_engine** (WHIMSY_SERVICES_PLAN.md S-9, D-39): a character
saves as a template and a player character as a player through Whimsy's mapping (D-34), a world goes in as a seed
pack (`/imports/seed-pack`, its check a dry run there), and a campaign start saves its scenario and starts the
campaign there. The interviews themselves stay Whimsy's (D-6). A kind's `generate`, `check` and `do_import` may be
async; narrative_engine's refusals come back as `CreatorError`, which the page shows.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from models.schema import Aspect, CharacterBook, CharacterCard, LorebookEntry, Persona
from services import card_io, creator, npc, persona_io

# --------------------------------------------------------------------------
# Shared
# --------------------------------------------------------------------------
def values(iv) -> Dict[str, Any]:
    return {k: st.value for k, st in iv.aspects.items() if st.status not in ("open", "skipped") and st.value}


def _people(rows: List[str]) -> List[dict]:
    """ "Name — relation — how they feel" rows (any of - – — : , as separators)."""
    out = []
    for r in rows or []:
        parts = [p.strip() for p in re.split(r"\s+[-–—]\s+|:\s+|\s*\|\s*", r, maxsplit=2) if p.strip()]
        if parts:
            out.append({"name": parts[0][:60], "relation": (parts[1] if len(parts) > 1 else "")[:100],
                        "about": (parts[2] if len(parts) > 2 else "")[:300]})
    return out[:20]


def _secret_entries(name: str, secrets: List[str]) -> List[LorebookEntry]:
    out, seen = [], set()
    for text in secrets or []:
        sid = npc.clean_id(f"{name}_" + "_".join(re.findall(r"[a-z]+", text.lower())[:4]))[:48] or npc.clean_id(name)
        while sid in seen:
            sid += "_x"
        seen.add(sid)
        out.append(LorebookEntry(id=sid, name=f"{name}'s secret: " + " ".join(text.split()[:6]),
                                 keys=[], content=text, visibility="narrator"))
    return out


async def _ne(work):
    """Await narrative_engine `work`; down, a refusal or no project becomes a CreatorError saying so."""
    from whimsy_web.present import ne_failure
    try:
        return await work
    except creator.CreatorError:
        raise
    except Exception as exc:  # noqa: BLE001 - narrative_engine's answer, else re-raised
        if (failed := ne_failure(exc)) is None:
            raise
        raise creator.CreatorError(failed["error"]) from exc


async def _library_names(cur) -> Dict[str, str]:
    from services import cards
    return {c["name"].strip().lower(): c["id"] for c in await _ne(cards.names(cur)) if c["name"].strip()}


# --------------------------------------------------------------------------
# A character (an NPC)
# --------------------------------------------------------------------------
AGENCY = {
    "Starts things and argues back": {"can_initiate_scenes": True, "can_disagree_with_player": True},
    "Starts things, goes along with you": {"can_initiate_scenes": True, "can_disagree_with_player": False},
    "Responds, but argues back": {"can_initiate_scenes": False, "can_disagree_with_player": True},
    "Follows your lead": {"can_initiate_scenes": False, "can_disagree_with_player": False},
}


def _card(iv) -> CharacterCard:
    v = values(iv)
    name = v.get("name") or "New character"
    # "Role: …", not "{name} is {role}": notes give verb phrases ("runs a pawnshop on Gull
    # Street" became "Silas Crane is runs a pawnshop" on the first live run).
    role = v.get("role", "").rstrip(".")
    desc = [x for x in (f"Role: {role[:1].upper()}{role[1:]}." if role else "", v.get("background", ""),
                        f"Age: {v['age']}." if v.get("age") else "",
                        f"Appearance: {v['appearance']}" if v.get("appearance") else "") if x]
    examples = ""
    if v.get("example_lines"):
        examples = "<START>\n" + "\n".join(f"{{{{char}}}}: {line}" for line in v["example_lines"])
    secrets = _secret_entries(name, v.get("secrets") or [])
    card = CharacterCard(name=name, description="\n\n".join(desc), personality=v.get("personality", ""),
                         appearance=v.get("appearance", ""), first_mes=v.get("first_line", ""),
                         mes_example=examples, pronouns=v.get("pronouns", ""), tags=list(v.get("tags") or []),
                         character_book=CharacterBook(entries=secrets) if secrets else None)
    fields: Dict[str, Any] = {"speech_style": v.get("speech", ""), "goals": v.get("goals") or [],
                              "secret_ids": [e.id for e in secrets]}
    if v.get("agency") in AGENCY:
        fields["agency"] = {**npc.AGENCY, **AGENCY[v["agency"]]}
    npc.set_fields(card, fields)
    people = _people(v.get("people") or [])
    if people:
        card.extensions = {**card.extensions, "whimsy": {**(card.extensions.get("whimsy") or {}), "people": people}}
    return card


def _gen_character(iv, cur) -> Dict[str, Any]:
    out: Dict[str, Any] = {"card.json": card_io.card_to_spec(_card(iv), 2)}
    if (iv.context or {}).get("world_id"):
        out["_context"] = {"world_id": iv.context["world_id"]}     # where Import adds it to the cast
    return out


async def _check_character(files, cur) -> Dict[str, Any]:
    card = card_io.card_from_spec(files["card.json"])
    names = await _library_names(cur)
    warnings = []
    if card.name.strip().lower() in names:
        warnings.append(f"There's already a card called {card.name}: this one is imported beside it.")
    if not card.first_mes.strip():
        warnings.append("It has no first line: chats start without a greeting.")
    linked = [p["name"] for p in ((card.extensions.get("whimsy") or {}).get("people") or [])
              if p["name"].strip().lower() in names]
    summary = f"{card.name}" + (f": {card.description.splitlines()[0][:100]}" if card.description else "")
    if linked:
        summary += f" (knows {', '.join(linked[:4])} from your library)"
    return {"warnings": warnings, "summary": summary}


async def _import_character(files, cur) -> Dict[str, Any]:
    from services import cards, catalog
    made = files.setdefault("_made", {})            # a try after a failure: the card made then, if still there
    card = await _ne(cards.get(cur, made["card_id"])) if made.get("card_id") else None
    if card is None:
        card = await _ne(cards.create(cur, card_io.card_from_spec(files["card.json"])))
        made["card_id"] = card.id
    world_id = (files.get("_context") or {}).get("world_id")
    if world_id:                                    # a world that went meanwhile: the character stands alone
        await _ne(catalog.join_world(cur, world_id, [card.id]))
    return {"open": f"#/create/{card.id}", "label": card.name, "card_id": card.id}


CHARACTER = creator.register(creator.Kind(
    name="character", label="a character",
    intro=("Let's make a character for your stories. If you have notes or an old description, add them as "
           "documents and I'll use them; then I'll ask about whatever is still missing."),
    extra_rules=("This is a character the AI will play in role-play: make answers concrete and playable, "
                 "and never decide for the user's own character."),
    aspects=[
        creator.Aspect(key="name", label="Name", hint="What they are called."),
        creator.Aspect(key="role", label="Role in the story", hint="Who they are to the story: a job, a place in the world, why they matter.", max_chars=200),
        creator.Aspect(key="appearance", label="Appearance", hint="How they look: build, face, hair, clothes, one detail people remember.", max_chars=400),
        creator.Aspect(key="personality", label="Personality", hint="Temperament and habits: how they treat people, what they care about.", max_chars=500),
        creator.Aspect(key="speech", label="Way of speaking", hint="How they talk: short or long sentences, accent, favourite words, formal or not.", max_chars=300),
        creator.Aspect(key="goals", label="What they want", shape="list", max_items=5, hint="Their goals and motivations, a few short items."),
        creator.Aspect(key="first_line", label="First line", hint="How they greet someone new, as they would say it.", max_chars=400),
        creator.Aspect(key="pronouns", label="Pronouns", required=False, hint="she/her, he/him, they/them…", max_chars=40),
        creator.Aspect(key="age", label="Age", required=False, hint="An age or a range; free text.", max_chars=60),
        creator.Aspect(key="background", label="Background", required=False, hint="Where they come from and what shaped them.", max_chars=800),
        creator.Aspect(key="secrets", label="Secrets", shape="list", required=False, max_items=4, max_chars=300,
                       hint="Things they hide. Only they (and the narrator) will know these in a story."),
        creator.Aspect(key="people", label="People they know", shape="list", required=False, max_items=8, max_chars=200,
                       hint="Others in their life, one per line as: Name - relation - how they feel about them."),
        creator.Aspect(key="agency", label="How they act", shape="choice", required=False, choices=list(AGENCY),
                       hint="Do they start things, and do they push back?"),
        creator.Aspect(key="example_lines", label="Things they'd say", shape="list", required=False, max_items=5, max_chars=200,
                       hint="A few lines in their own voice, to show how they talk."),
        creator.Aspect(key="tags", label="Tags", shape="list", required=False, max_items=6, max_chars=30,
                       hint="A few words to find them by: genre, mood, role."),
    ],
    generate=_gen_character, check=_check_character, do_import=_import_character))


# --------------------------------------------------------------------------
# A player character (a persona)
# --------------------------------------------------------------------------
CONTROL = {
    "None of it: it's all mine": {"actions": False, "dialogue": False, "thoughts": False},
    "Small actions only": {"actions": True, "dialogue": False, "thoughts": False},
    "Actions and words": {"actions": True, "dialogue": True, "thoughts": False},
    "Everything": {"actions": True, "dialogue": True, "thoughts": True},
}


def _persona(iv) -> Persona:
    v = values(iv)
    data: Dict[str, Any] = {k: v[k] for k in ("name", "pronouns", "title", "age", "origin", "family", "appearance",
                                               "personality", "abilities", "limitations", "background",
                                               "writing_style") if v.get(k)}
    if v.get("secrets"):
        data["secrets"] = [{"text": t} for t in v["secrets"]]
    if v.get("control") in CONTROL:
        data["control"] = CONTROL[v["control"]]
    data = persona_io.clean(data)
    return Persona(**data)


def _gen_player(iv, cur) -> Dict[str, Any]:
    return {"persona.json": persona_io.export(_persona(iv), secrets=True)}


async def _check_player(files, cur) -> Dict[str, Any]:
    from services import catalog
    p = persona_io.parse(files["persona.json"])[0]
    warnings = []
    if any(x.name.strip().lower() == p.name.strip().lower() for x in await _ne(catalog.personas(cur))):
        warnings.append(f"You already have a persona called {p.name}: this one is imported beside it.")
    return {"warnings": warnings, "summary": p.name + (f", {p.title}" if p.title else "")}


async def _import_player(files, cur) -> Dict[str, Any]:
    from services import catalog
    p = await _ne(catalog.save_persona(cur, persona_io.parse(files["persona.json"])[0], None, new=True))
    if p is None:
        raise creator.CreatorError("the player character couldn't be saved")
    return {"open": f"#/personas/{p.id}", "label": p.name, "persona_id": p.id}


PLAYER = creator.register(creator.Kind(
    name="player_character", label="a player character",
    intro=("Let's make the character you'll play. Add notes as documents if you have them; I'll ask about "
           "the rest. Everything here describes who they are; what they say and do in a story stays yours."),
    extra_rules=("This is the character the user plays: describe who they are, never choices they make "
                 "in a story."),
    aspects=[
        creator.Aspect(key="name", label="Name", hint="What they are called."),
        creator.Aspect(key="pronouns", label="Pronouns", hint="she/her, he/him, they/them…", max_chars=40),
        creator.Aspect(key="title", label="Role", hint="Who they are in a word or two: a job, a title.", max_chars=120),
        creator.Aspect(key="age", label="Age", hint="An age or a range; free text.", max_chars=100),
        creator.Aspect(key="appearance", label="Appearance", hint="How they look, briefly.", max_chars=200),
        creator.Aspect(key="personality", label="Personality", hint="Temperament and manner, briefly.", max_chars=300),
        creator.Aspect(key="background", label="Background", hint="Where they come from and what shaped them.", max_chars=1200),
        creator.Aspect(key="abilities", label="Abilities", required=False, hint="What they're good at, or any powers.", max_chars=400),
        creator.Aspect(key="limitations", label="Limitations", required=False, hint="What they can't do, weaknesses.", max_chars=300),
        creator.Aspect(key="origin", label="Where they're from", required=False, max_chars=100),
        creator.Aspect(key="family", label="Family", required=False, hint="Family in a line.", max_chars=100),
        creator.Aspect(key="secrets", label="Secrets", shape="list", required=False, max_items=4, max_chars=400,
                       hint="Truths about them the story keeps hidden; only the narrator sees these, as hints."),
        creator.Aspect(key="writing_style", label="How you write", required=False, max_chars=200,
                       hint="How Write for me should write for them: person, tense, tone."),
        creator.Aspect(key="control", label="What the AI may write for them", shape="choice", required=False,
                       choices=list(CONTROL), hint="By default nothing: their words and actions are yours."),
    ],
    generate=_gen_player, check=_check_player, do_import=_import_player))


# --------------------------------------------------------------------------
# A world (#64): a seed pack, imported by narrative_engine (`/imports/seed-pack`)
# --------------------------------------------------------------------------
_SEP = re.compile(r"\s+(?:—|–|--|\|)\s+|\s+-\s+(?=(?:known by|hidden|narrator|family|everyone|only)\b)", re.I)


def _split_fact(line: str):
    """ "Title: what it is — known by Mara, Tom" -> (title, content, visibility, [names])."""
    head, *tail = _SEP.split(line, maxsplit=1)
    who = (tail[0] if tail else "").strip().lower()
    title, _, content = head.partition(":")
    if not content.strip():
        title, content = " ".join(head.split()[:5]), head
    vis, names = "public", []
    if who.startswith("known by") or who.startswith("only "):
        rest = re.sub(r"^(known by|only)\s+", "", who)
        names = [n.strip() for n in re.split(r",|\band\b", rest) if n.strip() and n.strip() not in ("the narrator",)]
        vis = "restricted" if names else "narrator"
        if "narrator" in rest and not names:
            vis = "narrator"
    elif "hidden" in who or "undiscovered" in who or "until found" in who:
        vis = "undiscovered"
    elif "narrator" in who:
        vis = "narrator"
    elif "family" in who:
        vis = "family"
    return title.strip()[:120], content.strip(), vis, names


def _named(line: str):
    """ "Name: what it is" or "Name - role - what they're like" -> parts."""
    parts = [p.strip() for p in re.split(r"\s+[-–—]\s+|:\s+", line, maxsplit=2) if p.strip()]
    return parts + [""] * (3 - len(parts))


def _world_pack(iv, cur=None) -> Dict[str, Any]:
    v = values(iv)
    name = v.get("name") or "New world"
    seed = npc.clean_id(f"{name}_{iv.id[:6]}")         # its own: another world of the same name stays apart
    cast, by_name = [], {}
    for line in v.get("cast") or []:
        cname, role, about = _named(line)
        if not cname:
            continue
        cid = npc.clean_id(cname)
        if cid in by_name.values():
            continue
        by_name[cname.lower()] = cid
        cast.append({"id": cid, "name": cname, "role": role[:40],
                     "description": "\n\n".join(x for x in (f"Role: {role}." if role else "", about) if x)})
    lore = []

    def who(n: str) -> str:
        """A knower's name as a cast id: the full name, or a shortened one that fits exactly one
        of the cast ("Captain Marrow" for Captain Ilse Marrow, "The Abbess" for The Abbess of
        the Spire; measured on the first live run). Unknown names stay, for the check to report."""
        from services.names import in_order as _in_order, name_words as _name_words
        low = n.lower().strip()
        if low in by_name:
            return by_name[low]
        words = [w for w in _name_words(n) if w != "the"]
        fits = [c["id"] for c in cast if words and _in_order(words, [w for w in _name_words(c["name"]) if w != "the"])]
        return fits[0] if len(fits) == 1 else npc.clean_id(n)

    def add(title, content, vis="public", access=(), keys=()):
        lid = npc.clean_id(title)[:48] or f"note_{len(lore) + 1}"
        while any(e["id"] == lid for e in lore):
            lid += "_x"
        lore.append({"id": lid, "title": title, "content": content, "visibility": vis,
                     "keywords": [k for k in dict.fromkeys(list(keys) + [title]) if k][:6],
                     "access": list(dict.fromkeys(who(n) for n in access))})
    for line in v.get("places") or []:
        pname, what, _ = _named(line)
        add(pname, what or pname, keys=[pname])
    for line in v.get("factions") or []:
        fname, what, _ = _named(line)
        add(fname, what or fname, keys=[fname])
    for line in (v.get("lore") or []) + (v.get("secrets") or []):
        title, content, vis, names = _split_fact(line)
        if line in (v.get("secrets") or []) and vis == "public":
            vis = "narrator"                              # a secret with no knowers named: the narrator's
        add(title, content, vis, names)
    guidance = "\n".join(x for x in (v.get("narration", ""), f"Tone: {v['tone']}." if v.get("tone") else "") if x)
    world = {"id": seed, "name": name,
             "description": "\n\n".join(x for x in (v.get("premise", ""), f"Era: {v['era']}." if v.get("era") else "") if x),
             "rules": v.get("rules") or [], "narrator_guidance": guidance,
             "relationship_mode": "numeric" if v.get("relationships") == "With numbers too" else "qualitative",
             "cast": [c["id"] for c in cast], "lore": lore}
    files: Dict[str, Any] = {"world.json": world}
    for c in cast:
        files[f"characters/{c['id']}.json"] = c
    return files


def _pack_zip(files: Dict[str, Any]) -> bytes:
    """The pack's files (not the `_`-prefixed notes for Whimsy) as the zip `/imports/seed-pack` takes."""
    import io
    import json
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, data in files.items():
            if not rel.startswith("_"):
                z.writestr(rel, json.dumps(data, indent=2, ensure_ascii=False))
    return buf.getvalue()


async def _check_world(files, cur) -> Dict[str, Any]:
    from services.cards import _ne as ne_of
    rep = await _ne(ne_of(cur).import_seed_pack(_pack_zip(files), dry_run=True))
    w = files["world.json"]
    hidden = sum(1 for e in w["lore"] if e["visibility"] != "public")
    return {"warnings": list(rep.get("warnings") or []) + list(rep.get("skipped") or []),
            "summary": f"{w['name']}: {len(w['cast'])} characters, {len(w['lore'])} notes ({hidden} hidden)"}


async def _import_world(files, cur) -> Dict[str, Any]:
    from services.cards import _ne as ne_of
    rep = await _ne(ne_of(cur).import_seed_pack(_pack_zip(files)))
    return {"open": f"#/worlds/{rep['world_id']}", "label": rep.get("world") or files["world.json"]["name"],
            "world_id": rep["world_id"]}


WORLD = creator.register(creator.Kind(
    name="world", label="a world",
    intro=("Let's build a world for your campaigns. If you have notes, documents or a wiki page, add them "
           "and I'll use what they say; I'll ask about the rest. For each fact we'll settle who may know it."),
    extra_rules=("This is a world for role-play campaigns: keep things concrete and playable. For facts, say who "
                 "knows them: everyone, only some characters, the family, the narrator alone, or nobody until "
                 "found."),
    aspects=[
        creator.Aspect(key="name", label="Name", hint="What the world is called.", max_chars=120),
        creator.Aspect(key="premise", label="Premise", hint="The world in two or three sentences: where, when, what's going on.", max_chars=800),
        creator.Aspect(key="tone", label="Genre and tone", hint="Cosy, grim, comic, wondrous, epic…, and the genre.", max_chars=200),
        creator.Aspect(key="rules", label="How it works", shape="list", max_items=8, max_chars=300,
                       hint="Its rules and limits: magic, technology, the supernatural, what's impossible."),
        creator.Aspect(key="narration", label="How to narrate it", max_chars=600,
                       hint="Point of view, pacing, what to dwell on, what to keep off the page."),
        creator.Aspect(key="places", label="Places", shape="list", max_items=8, max_chars=300,
                       hint="Key places, one per line as: Name: what it is."),
        creator.Aspect(key="cast", label="Its people", shape="list", max_items=10, max_chars=300,
                       hint="Characters who live there, one per line as: Name - role - what they're like."),
        creator.Aspect(key="lore", label="Common knowledge", shape="list", max_items=12, max_chars=400,
                       hint="Facts about the world, one per line as: Title: the fact. Add who knows it if not everyone, "
                            "e.g. '— known by Mara' or '— family'."),
        creator.Aspect(key="secrets", label="Secrets", shape="list", required=False, max_items=8, max_chars=400,
                       hint="Hidden truths, one per line as: Title: the truth — known by Name, Name (or '— narrator only', "
                            "or '— hidden until found')."),
        creator.Aspect(key="factions", label="Factions and families", shape="list", required=False, max_items=6, max_chars=300,
                       hint="Groups that matter, one per line as: Name: who they are."),
        creator.Aspect(key="era", label="Era", required=False, max_chars=120, hint="When: a year, an age, a technology level."),
        creator.Aspect(key="relationships", label="Relationships", shape="choice", required=False,
                       choices=["In words", "With numbers too"],
                       hint="How a story tracks how characters feel: notes in words, or numbers as well."),
    ],
    generate=_world_pack, check=_check_world, do_import=_import_world))


# --------------------------------------------------------------------------
# A campaign (#65): a scenario in an existing world, then the campaign started from it
# --------------------------------------------------------------------------
def _fit(name: str, options: Dict[str, str]) -> str:
    """The id of the one option a name means: its full name, or a shortened one that fits only
    it (as for speaker tags and knowers). "" when it fits none, or several."""
    from services.names import in_order as _in_order, name_words as _name_words
    low = " ".join(name.lower().split())
    if low in options:
        return options[low]
    words = [w for w in _name_words(name) if w != "the"]
    fits = {i for n, i in options.items() if words and _in_order(words, [w for w in _name_words(n) if w != "the"])}
    return fits.pop() if len(fits) == 1 else ""


async def _campaign_files(iv, cur) -> Dict[str, Any]:
    from models.schema import OpeningMessage, RelationshipPreset
    from services import adopt, cards as card_store, catalog
    v = values(iv)
    notes: List[str] = []
    world = await _ne(catalog.world_whole(cur, (iv.context or {}).get("world_id", "")))
    if world is None:
        raise creator.CreatorError("the era this campaign is in isn't there any more")
    names = {c["id"]: c["name"] for c in await _ne(card_store.names(cur))}
    by_name = {names[cid].lower(): cid for cid in world.cast if names.get(cid)}
    lore = {e.name.lower(): e.id for e in world.lore if e.name}
    lore.update({e.id.lower().replace("_", " "): e.id for e in world.lore})
    personas = {p.name.lower(): p.id for p in await _ne(catalog.personas(cur))}

    persona_id = _fit(v.get("player", ""), personas) if v.get("player") else ""
    if v.get("player") and not persona_id:
        notes.append(f"No player character called {v['player']}: make one (Personas → Make one with AI), "
                     f"then pick it when you start.")
    me = await _ne(adopt.played(cur, persona_id))        # the card who they play was made from: not one of the cast as well
    present = []
    for n in v.get("present") or []:
        cid = _fit(n, by_name)
        if cid and cid == me:
            continue
        if cid:
            present.append(cid)
        else:
            notes.append(f"{n} isn't in {world.name}'s cast: they join as someone met there, not a side character.")
    people = []
    for n in v.get("present") or []:
        if not _fit(n, by_name):
            people.append({"name": n[:60], "relation": "", "about": "present at the start"})
    for line in v.get("new_people") or []:
        pname, role, about = _named(line)
        if pname:
            people.append({"name": pname[:60], "relation": role[:100], "about": about[:300]})
    relationships = {}
    for line in v.get("relations") or []:
        parts = [p.strip() for p in re.split(r"\s+[-–—]\s+|:\s+", line, maxsplit=2) if p.strip()]
        if not parts:
            continue
        cid = _fit(parts[0], by_name)
        if not cid:
            notes.append(f"How {parts[0]} stands with you is left out: they aren't in the cast.")
            continue
        if cid == me:
            continue
        met = not re.search(r"\b(not|never|hasn't|haven't|stranger)\b", " ".join(parts[1:2]).lower())
        relationships[cid] = {"has_met": met, "note": (parts[2] if len(parts) > 2 else parts[1] if len(parts) > 1 else "")[:300]}
    extra_lore = []

    def fact_ids(lines, vis):
        out = []
        for line in lines or []:
            title, content, _, names = _split_fact(line)
            lid = _fit(title, lore)
            if lid:
                out.append(lid)
                continue
            if ":" not in line:
                notes.append(f"No lore called {title} in {world.name}: left out.")
                continue
            lid = npc.clean_id(title)[:48] or f"fact_{len(extra_lore) + 1}"
            extra_lore.append(LorebookEntry(id=lid, name=title, keys=[title], content=content, visibility=vis,
                                            access=[_fit(n, by_name) for n in names if _fit(n, by_name)]))
            out.append(lid)
        return out
    known = fact_ids(v.get("known"), "public")
    hidden = fact_ids(v.get("hidden"), "undiscovered")
    opening = [OpeningMessage(kind="narrator", text=v["opening"])] if v.get("opening") else []
    if v.get("note"):
        opening.append(OpeningMessage(kind="note_user", text=v["note"]))
    if v.get("setup"):
        opening.append(OpeningMessage(kind="note_ai", text=v["setup"]))
    beats = []
    for line in v.get("buttons") or []:
        label, _, direction = line.partition(":")
        if label.strip() and direction.strip():
            beats.append({"label": label.strip()[:32], "direction": direction.strip()[:300], "target": "narrator", "fill": False})
    preset = RelationshipPreset(
        name=(v.get("name") or iv.title or f"{world.name} campaign")[:120], description=v.get("hook", ""),
        world_id=world.id, persona_id=persona_id, start_location=v.get("start_place", "")[:120],
        start_date=v.get("start_time", "")[:80], cast=present, people=people[:20], lore=extra_lore,
        opening=opening, scene_beats=beats[:6],
        initial_state={k: x for k, x in (("relationships", relationships), ("discovered_secret_ids", known),
                                          ("undiscovered_secret_ids", hidden)) if x})
    core = _fit(v["core_ai"], by_name) if v.get("core_ai") else ""
    if core and core == me:
        notes.append(f"{names[core]} is who you play, so they can't be the core AI: left out.")
        core = ""
    elif v.get("core_ai") and core not in present:
        notes.append(f"{v['core_ai']} can only be the core AI if they're in the opening scene: left out.")
        core = ""
    return {"scenario.json": preset.model_dump(mode="json"),
            "_context": {"world_id": world.id, "persona_id": persona_id, "core_ai": core, "notes": notes}}


def _check_campaign(files, cur) -> Dict[str, Any]:
    from models.schema import RelationshipPreset
    preset = RelationshipPreset(**files["scenario.json"])
    warnings = list((files.get("_context") or {}).get("notes") or [])
    if not (files.get("_context") or {}).get("persona_id"):
        warnings.append("Import needs a player character: say who you play, or make one first.")
    where = ", ".join(x for x in (preset.start_location, preset.start_date) if x)
    return {"warnings": warnings, "summary": f"{preset.name}" + (f": starts at {where}" if where else "")}


async def _import_campaign(files, cur) -> Dict[str, Any]:
    """The scenario saved in narrative_engine, then the campaign started from it as the chosen player character
    (who becomes the one in use if none is), then the core AI promoted. A campaign that doesn't start leaves the
    scenario in Presets, so it can be started from there; the error says so."""
    import logging
    from models.schema import RelationshipPreset
    from services import campaign_view, catalog
    ctx = files.get("_context") or {}
    if not ctx.get("persona_id"):
        raise creator.CreatorError("say who you play first (or make a player character, then generate again)")
    preset = RelationshipPreset(**files["scenario.json"])
    made = files.setdefault("_made", {})            # a try after a failure: the scenario saved then, if still there
    sid = made.get("scenario_id") or ""
    if not sid or await _ne(catalog.raw(cur, "scenario", sid)) is None:
        sid = (await _ne(catalog.put(cur, "scenario", catalog.preset_to_scenario(preset))))["id"]
        made["scenario_id"] = sid
    ne = campaign_view.ne(cur)
    try:
        await _ne(catalog.join_world(cur, ctx["world_id"], preset.members))
        out = await _ne(ne.create_campaign({"world_id": ctx["world_id"], "player_id": ctx["persona_id"],
                                            "scenario_id": sid, "name": preset.name}))
    except creator.CreatorError as exc:
        raise creator.CreatorError(f"the story didn't start: {exc}. Its campaign, {preset.name}, is on "
                                   f"the Campaigns page to start it from") from exc
    cid = out["campaign"]["id"]
    try:
        if not await catalog.default_id(cur):
            await catalog.set_default(cur, ctx["persona_id"])
    except Exception:  # noqa: BLE001 - the campaign stands; only the "in use" mark is missing
        logging.getLogger(__name__).warning("playthrough %s started, but its persona wasn't marked in use", cid,
                                            exc_info=True)
    if ctx.get("core_ai"):
        cast = ((out.get("state") or {}).get("cast") or {}).values()
        member = next((m["id"] for m in cast if m.get("template_id") == ctx["core_ai"]), ctx["core_ai"])
        try:
            await ne.change_cast(cid, member, {"action": "promote", "tier": "core"})
        except Exception:  # noqa: BLE001 - the campaign stands; they can be promoted by hand
            logging.getLogger(__name__).info("playthrough %s: the core AI wasn't promoted", cid, exc_info=True)
    return {"open": f"#/campaign/{cid}", "label": preset.name, "campaign_id": cid, "scenario_id": sid}


CAMPAIGN = creator.register(creator.Kind(
    name="campaign", label="a campaign", needs_world=True,
    intro=("Let's set up where your story begins. Add notes if you have them; then I'll ask about who you play, "
           "the hook, where and when it starts, who is there, and what's known and hidden."),
    extra_rules=("This sets up the start of a role-play campaign in the world below: use its characters and lore "
                 "by name where they fit, and suggest new things only when asked or needed. Never decide what the "
                 "user's own character does."),
    aspects=[
        creator.Aspect(key="player", label="Who you play", max_chars=80,
                       hint="Which of the user's player characters (by name), or that they want a new one."),
        creator.Aspect(key="hook", label="The hook", max_chars=800,
                       hint="What the story is about in a sentence or two, and what's at stake."),
        creator.Aspect(key="start_place", label="Where it starts", max_chars=120, hint="The place of the first scene."),
        creator.Aspect(key="start_time", label="When it starts", max_chars=80, hint="A date, a season, a time of day."),
        creator.Aspect(key="present", label="Who is there", shape="list", max_items=8, max_chars=80,
                       hint="Characters in the first scene, by name, preferably from the world's characters."),
        creator.Aspect(key="opening", label="The opening", max_chars=1200,
                       hint="The first moment, as the narrator would describe it (never the user's own choices)."),
        creator.Aspect(key="name", label="The campaign's name", required=False, max_chars=120),
        creator.Aspect(key="relations", label="How they stand with you", shape="list", required=False, max_items=8, max_chars=300,
                       hint="One per line as: Name - has met you or not - how they feel about you."),
        creator.Aspect(key="known", label="What you already know", shape="list", required=False, max_items=8, max_chars=300,
                       hint="Facts the user's character knows at the start: the world's lore by title, or 'Title: the fact'."),
        creator.Aspect(key="hidden", label="Secrets to find", shape="list", required=False, max_items=8, max_chars=400,
                       hint="Things to discover in play: the world's lore by title, or 'Title: the secret' for a new one."),
        creator.Aspect(key="new_people", label="New faces", shape="list", required=False, max_items=6, max_chars=300,
                       hint="People who aren't in the world yet, one per line as: Name - role - what they're like."),
        creator.Aspect(key="setup", label="Setup only the narrator knows", required=False, max_chars=600,
                       hint="Background the narrator should keep in mind and never state outright."),
        creator.Aspect(key="note", label="A note for you", required=False, max_chars=400,
                       hint="Something shown to the user at the start that the story never hears."),
        creator.Aspect(key="core_ai", label="A core AI for the first scene", required=False, max_chars=80,
                       hint="One character in the opening scene the AI plays from their own point of view, by name."),
        creator.Aspect(key="buttons", label="Scene buttons", shape="list", required=False, max_items=6, max_chars=300,
                       hint="Story directions for the narrator, one per line as: Label: what should happen."),
    ],
    generate=_campaign_files, check=_check_campaign, do_import=_import_campaign))
