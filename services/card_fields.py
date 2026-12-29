"""A card's and a persona's own fields, cleaned: People, scene buttons, writing defaults, macros and caps.

What the page edits and shows on a card (the Studio, the profile, the chat's buttons), kept from the prompt code
that went with the in-repo engine (WHIMSY_SERVICES_PLAN.md S-12): narrative_engine writes the prompts now.
"""
from __future__ import annotations

import re

# How replies are written, per chat: "chat" is one short beat, "story" the next passage of a novel.
STYLES = ("chat", "story")


STORY_MAX_TOKENS = 600     # a passage is two to four paragraphs; a beat fits in 220


# A card's reply length (extensions.whimsy.writing.reply_length): a token cap and the
# words the prompt asks for. "" keeps the style's own length: a beat in chat style, two to
# four paragraphs in Story style. Measured as words, not paragraphs (#8): this model puts
# each line of dialogue in a paragraph of its own, so "one paragraph" came back as 1 to 6.
# The cap is what makes a length hold (KoboldCPP finishes the sentence it is in).
REPLY_LENGTHS = {
    "": None,
    "short": (110, "a few sentences (about 60 words)"),
    "paragraph": (200, "about 120 words"),
    "two": (340, "about 220 words"),
    "passage": (STORY_MAX_TOKENS, "about 400 words"),
}


CONTENT_RATINGS = ("g", "pg", "pg13", "r", "")         # narrative_engine's campaign/ratings.py; "" is no limit


def card_rating(card) -> str:
    """The card's own content rating (extensions.whimsy.content_rating)."""
    ext = (getattr(card, "extensions", None) or {}).get("whimsy") or {}
    v = ext.get("content_rating") if isinstance(ext, dict) else ""
    return v if v in CONTENT_RATINGS else ""


def card_writing(card) -> dict:
    """The card's writing defaults, cleaned: {reply_length, start_style}."""
    ext = (getattr(card, "extensions", None) or {}).get("whimsy") or {}
    w = ext.get("writing") if isinstance(ext, dict) else None
    w = w if isinstance(w, dict) else {}
    length, start = w.get("reply_length", ""), w.get("start_style", "chat")
    return {"reply_length": length if length in REPLY_LENGTHS else "",
            "start_style": start if start in STYLES else "chat"}


def substitute_macros(text: str, char_name: str, user_name: str) -> str:
    if not text:
        return ""
    text = re.sub(r"\{\{char\}\}", char_name, text, flags=re.IGNORECASE)
    text = re.sub(r"\{\{user\}\}", user_name, text, flags=re.IGNORECASE)
    return text


WRITING_STYLE_CHARS = 200   # of the persona's "How I write"
APPEARANCE_CHARS = 200      # of the persona's appearance


# One-click narrator directions, the buttons under the roleplay bar. Each is sent as
# the narrator's direction, exactly as if typed in the box before Narrate. A card adds
# its own (whimsy_web.present.scene_beats). `side`: needs side characters on.
SCENE_BEATS = (
    {"id": "time", "label": "Time skip", "icon": "mdi-clock-fast",
     "direction": "Time passes. Skip ahead to later (an hour, that evening, the next morning, "
                  "whatever fits the story) and show where things stand now."},
    {"id": "describe", "label": "Describe the scene", "icon": "mdi-eye-outline",
     "direction": "Describe the place as it is right now, in vivid detail: what can be seen, "
                  "heard and smelled, including one detail nobody has noticed yet."},
    {"id": "arrive", "label": "Someone arrives", "icon": "mdi-account-plus-outline", "side": True,
     "direction": "Someone new arrives or interrupts: a person who fits this setting, who says "
                  "something."},
    {"id": "stakes", "label": "Raise the stakes", "icon": "mdi-fire",
     "direction": "Something complicates the situation: a problem, a deadline, a discovery or "
                  "a surprise that both of them now have to deal with."},
    {"id": "move", "label": "Change of scene", "icon": "mdi-map-marker-path",
     "direction": "The story moves on to a new place that follows naturally from what has "
                  "happened. Describe that place as they arrive."},
)
SCENE_BEAT_MAX = 6          # a card's own beats
SCENE_BEAT_LABEL_CHARS = 32
SCENE_BEAT_DIRECTION_CHARS = 300


PEOPLE_MAX = 20
PEOPLE_NAME_CHARS = 60
PEOPLE_RELATION_CHARS = 100
PEOPLE_ABOUT_CHARS = 300
PEOPLE_ROSTER_CHARS = 900       # the always-on list of names and relations
_TITLES = {"captain", "mother", "father", "brother", "sister", "lord", "lady", "sir", "mr",
           "mrs", "miss", "ms", "dr", "doctor", "professor", "old", "saint", "st", "king",
           "queen", "prince", "princess", "uncle", "aunt", "madam", "master"}


def lore_keys(name: str, person: bool = True) -> list[str]:
    """Trigger keys for a named entry: the name, and for a person the first and last name
    ("Harry", "Potter"; only "Rusk" for Captain Rusk; a place keeps its whole name, since
    "Salt" alone would fire on anything salty). A numbered name ("Rumour 3") gets none, so
    the entry is found by meaning (#20)."""
    name = re.sub(r"^(the|a|an)\s+", "", (name or "").strip(), flags=re.I)
    if not name or re.search(r"\d\s*$", name):
        return []
    keys = [name]
    words = name.split()
    if person and len(words) >= 2:
        titled = words[0].lower().strip(".") in _TITLES
        for short in ([words[-1]] if titled else [words[0], words[-1]]):
            if len(short) >= 3 and short.lower().strip(".") not in _TITLES and short not in keys:
                keys.append(short)
    return keys


def clean_people(items, limit: int = PEOPLE_MAX) -> list[dict]:
    """People rows, cleaned: [{name, relation, about}], named, at most `limit`."""
    out = []
    for p in items or []:
        if not isinstance(p, dict):
            continue
        name = " ".join(str(p.get("name") or "").split())[:PEOPLE_NAME_CHARS]
        if not name:
            continue
        out.append({"name": name,
                    "relation": " ".join(str(p.get("relation") or "").split())[:PEOPLE_RELATION_CHARS],
                    "about": " ".join(str(p.get("about") or "").split())[:PEOPLE_ABOUT_CHARS]})
    return out[:limit]


def card_people(card) -> list[dict]:
    """The card's People; in a scenario chat, joined with the scenario's (with_scenario_people)."""
    ext = (getattr(card, "extensions", None) or {}).get("whimsy") or {}
    if not isinstance(ext, dict):
        return []
    # A card holds up to PEOPLE_MAX; joined with its scenario's, up to twice that.
    return clean_people(ext.get("people"), PEOPLE_MAX * (2 if ext.get("people_joined") else 1))


PERSONA_SHORT_CHARS = 100     # age, origin, family
PERSONA_TRAIT_CHARS = 300     # personality, limitations
PERSONA_ABILITY_CHARS = 400
PERSONA_SECRET_MAX = 10
PERSONA_SECRET_CHARS = 400
