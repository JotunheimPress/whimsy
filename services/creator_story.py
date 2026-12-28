"""A whole first story, set up step by step (CLEAR_START_PLAN.md S-6): the kind `story`.

    world      the fiction, and what always holds there
    era        one time in it
    cast       who is there; Whimsy speaks for them
    you        who the player is: someone new, one of the cast, or a persona they have
    beginning  the first campaign: where it opens, and what is happening

Unlike the other kinds nobody is interviewed: each step is a screen of fields to type in, and the AI helps with that one
step when asked (`creator.suggest`, `creator.fill`, or a document). Its prompts hold the steps up to this one, and only
this step's fields. Nothing is made until the player starts playing (D-11).

Who the player is, is theirs to choose: the AI is never asked for `you_kind`, `you_id`, or which of the cast they play.
An open `you_kind` means someone new. For a persona they have, the page sets `you_id` and `you_name`.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from models.schema import Aspect, AspectState, Interview
from services import creator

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
    name = value(iv, "you_name")
    if step == "cast":
        out.append("These are the people the player can meet, not the player.")
    if step == "you" and you_kind(iv) == CAST:
        out.append(f"The player plays {name}, one of the cast. Write what {name} knows, remembers and believes at the moment this "
                   "era starts. Say nothing that happens later or that they haven't found out yet, not even as a hint.")
    elif step == "you":
        out.append("This is the character the player will play, someone new who isn't one of the cast. Describe who they are, never what "
                   "they will choose to do.")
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


def _later(*_a, **_k):
    raise creator.CreatorError("a story can't be started from here yet")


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
        _a("cast", "cast", "Who is there", "Two to five people of this era, one each as: Name - role - what they're like.", 300, 10),
        _a("you", "you_kind", "Who you play", "", 10, shape="choice", choices=[NEW, CAST, MINE], told=False),
        _a("you", "you_name", "Your character's name", "What they are called.", 120),
        _a("you", "you_pronouns", "Your character's pronouns", "she/her, he/him, they/them…", 40),
        _a("you", "you_role", "Your character's role", "Who they are in a few words: a job, a title.", 120),
        _a("you", "you_about", "About your character", "Where they come from, what they are like and what they know at the start.", 1200),
        _a("you", "you_id", "", "", 80, told=False),
        _a("beginning", "campaign_name", "The campaign's name", "A short title for this story.", 120),
        _a("beginning", "start_place", "Where it starts", "The place of the first scene.", 120),
        _a("beginning", "opening", "The opening", "The first moment, as the narrator tells it to the player as \"you\".", 1200,
           required=True),
        _a("beginning", "present", "Who is there at the start", "Names from the cast, only those in the first scene.", 80, 8),
        _a("beginning", "want", "What you want", "What the player's character is after as the story opens, in a sentence.", 300),
    ],
    wanted=_wanted, step_rules=_rules, changed=_changed,
    generate=_later, check=_later, do_import=_later))
