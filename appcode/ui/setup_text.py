"""The guided setup's words and what it works out, as plain Python (CLEAR_START_PLAN.md S-8; tests/test_setup.py).
The page is ui/setup.py; the draft is services/creator_story.py's, as `Creator.get` returns it.

The explanations and examples are fixed text, not the AI's (D-8): the same two stories run through all five steps.
"""
from __future__ import annotations

import re

OWN, KNOWN = "Example: an idea of your own", "Example: a story you know"
STEPS = [
    {"key": "world", "tab": "World", "question": "Which world?",
     "about": "The fiction your story lives in, and what is always true there: how it works, what is possible.",
     "own": "Lantern Harbor: a foggy harbour town where lanterns hold the memories of the drowned.",
     "known": "The Chronicles of Amber: one true city, and endless shadow worlds its royal family can walk between."},
    {"key": "era", "tab": "Era", "question": "When does it happen?",
     "about": "One time in that world, with its own people and events, like year four at Hogwarts. A world can have many.",
     "own": "Late autumn, as the last ferries run.",
     "known": "Where the books start: Corwin has lost his memory, and Eric holds Amber."},
    {"key": "cast", "tab": "Cast", "question": "Who is there?",
     "about": "The people you can meet in this era. Whimsy speaks for them. A few is plenty; you can add more later.",
     "own": "Mara Vell, Old Tom and Jory Pike.", "known": "Flora, Random and Eric."},
    {"key": "you", "tab": "You", "question": "Who are you?",
     "about": "Your persona: the one person you speak and act for.",
     "own": "Someone new: Wren Hale, a cartographer come to map the bay.",
     "known": "Someone from the cast: Corwin, knowing only what he knows on that first day."},
    {"key": "beginning", "tab": "Beginning", "question": "How does it begin?",
     "about": "Your first campaign: where you are when the story opens, and what is happening.",
     "own": "You step off the last ferry into the fog, hired to map the bay.",
     "known": "You wake in a private hospital, and nobody will say why you are there."},
]
KEYS = [s["key"] for s in STEPS]
FIELDS = {
    "world": ("world_name", "world_about", "known_work", "world_rules"), "era": ("era_name", "era_about"), "cast": ("cast",),
    "you": ("you_kind", "you_name", "you_pronouns", "you_role", "you_about", "you_id"),
    "beginning": ("campaign_name", "start_place", "opening", "present", "want"),
}
# What to say when a step can't go on without it.
NEEDED = {"world_name": "Give the world a name.", "world_about": "Say what the world is, in a sentence or two.",
          "era_name": "Give the era a name.", "era_about": "Say what is going on then, in a sentence or two.",
          "you_id": "Choose one of your personas.", "opening": "Say what is happening as the story opens."}
KINDS = [("new", "Someone new", "Make your own person in this era."),
         ("cast", "Someone from the cast", "Play a character who is already in it."),
         ("mine", "A persona I have", "Bring one from another story.")]
THEY_ARE = [("she/her", "A woman"), ("he/him", "A man"), ("", "Another way")]
NO_AI = "The AI isn't answering. You can type it yourself."
CHECK = "The AI often gets details of known stories wrong. Check what it writes, or add a document about them."
MISSING = "Not chosen yet"


def step(key: str) -> dict:
    return next((s for s in STEPS if s["key"] == key), STEPS[0])


def beside(key: str, by: int) -> str:
    """The step before (-1) or after (1), "" when there is none."""
    i = KEYS.index(step(key)["key"]) + by
    return KEYS[i] if 0 <= i < len(KEYS) else ""


def value(iv: dict, key: str):
    st = (iv.get("aspects") or {}).get(key) or {}
    return st.get("value") if st.get("status") not in ("open", "skipped", None) else None


def kind(iv: dict) -> str:
    return value(iv, "you_kind") or "new"


def missing(iv: dict, key: str) -> list:
    """What this step still needs before Next: `iv["missing"]` is the server's."""
    return [k for k in iv.get("missing") or [] if k in FIELDS[key]]


def needed(iv: dict, field: str) -> str:
    if field == "you_name":
        return "Choose who you play." if kind(iv) == "cast" else "Give them a name."
    return NEEDED.get(field, "This is needed.")


def reachable(iv: dict, key: str) -> bool:
    """A step opens from the row along the top once the ones before it have what they need."""
    return not any(missing(iv, k) for k in KEYS[:KEYS.index(key)])


def arrive(iv: dict, wanted: str) -> str:
    """The step to show: the one in the address if it can be opened, else the first that needs something, else the last."""
    if wanted in KEYS and reachable(iv, wanted):
        return wanted
    return next((k for k in KEYS if missing(iv, k)), KEYS[-1])


def explained(shell: dict) -> bool:
    """The explanations are open until the account has a campaign, then folded behind "What is this?" (D-9)."""
    return not (shell.get("campaign_count") or shell.get("campaigns")
                or any(w.get("scenarios") for w in shell.get("worlds") or []))


def tag(iv: dict, key: str) -> str:
    """Who wrote a field, "" for the player. In a known work, what the AI wrote was checked against nothing (D-12)."""
    status = ((iv.get("aspects") or {}).get(key) or {}).get("status")
    if status == "ai":
        return "AI, not checked" if value(iv, "known_work") == "yes" else "AI"
    return "From your document" if status == "source" else ""


# --- the cast, one line each: "Name - who they are" ---------------------------------------------------------------
_SEP = re.compile(r"\s+[-–—]\s+|:\s+")


def person(line: str) -> tuple:
    """(name, who they are), split where the server splits it (creator_kinds._named)."""
    parts = [p.strip() for p in _SEP.split(str(line or "").strip(), maxsplit=1) if p.strip()]
    return (parts + ["", ""])[0], (parts + ["", ""])[1]


def line(name: str, about: str) -> str:
    """The line for what was typed, "" without a name. A name can't hold what splits the line."""
    name = " ".join(_SEP.sub(" ", " ".join(str(name or "").split())).split()).strip("-–—: ")
    about = " ".join(str(about or "").split())
    return (f"{name} - {about}" if about else name) if name else ""


def names(iv: dict) -> list:
    return [n for n in dict.fromkeys(person(x)[0] for x in value(iv, "cast") or []) if n]


def others(iv: dict) -> list:
    """Who can be there at the start: the cast without the one who is played."""
    you = str(value(iv, "you_name") or "").lower() if kind(iv) == "cast" else ""
    return [n for n in names(iv) if n.lower() != you]


# --- "Your story so far" ------------------------------------------------------------------------------------------
def _short(text, cap: int = 140) -> str:
    text = str(text or "")
    return text if len(text) <= cap else text[:cap].rsplit(" ", 1)[0] + "…"


def so_far(iv: dict) -> list:
    """`[(label, text)]`, "" for what isn't chosen."""
    you = value(iv, "you_name") or ""
    if you:
        role = value(iv, "you_role") or "someone new"
        you += {"cast": ", from the cast", "mine": ", a persona you have"}.get(kind(iv), f", {role}")
    return [("World", value(iv, "world_name") or ""), ("Era", value(iv, "era_name") or ""), ("Cast", ", ".join(others(iv))),
            ("You", you), ("Beginning", _short(value(iv, "opening")))]


def title(iv: dict) -> str:
    return value(iv, "world_name") or "New story"
