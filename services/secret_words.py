"""The words that give a shared secret away (SHARED_SECRETS_PLAN.md D-2): what to suggest from the truth, and which are
too common. narrative_engine leaves every sentence with one of them out of what the others' prompts hold, matching from
the start of a word, so a word half the sheets use would take harmless text with it."""
from __future__ import annotations

import re
from typing import Iterable, List

COMMON = 5                 # in more sentences than this, a word is said to be too common
SUGGEST = 8
SHORTEST = 3               # "a" would be in nearly every sentence
COVER_MAX = 600            # narrative_engine's models.COVER_MAX
_PLAIN = set("""about above after again against also always among another around because become becomes been before began being
below between both came come could does doing done down during each either else even ever every everyone from gave gets give given
goes gone have having here hers herself himself into itself just keep kept knew know known knows like made make makes many might
more most much must name named never none nobody only other others over really same shall should since some someone something
still such take taken than that their them then there these they thing this those though through told took true truth under
until upon very want wants went were what when where which while whom whose will with without would your
born brother child children daughter father find found friend grandfather grandmother hidden hide husband left lost mother parent parents real secret sister wife years""".split())


def _pattern(word: str) -> re.Pattern:
    return re.compile(r"(?<!\w)" + r"\s+".join(re.escape(w) for w in word.split()), re.I)


def count(word: str, texts: Iterable[str]) -> int:
    """How many different sentences of `texts` hold `word`."""
    if not word.strip():
        return 0
    found = _pattern(word)
    said = {" ".join(s.split()) for t in texts for s in re.split(r"(?<=[.!?…])\s+|\n+", t or "") if s.strip()}
    return sum(1 for s in said if found.search(s))


def common(words: Iterable[str], texts: List[str]) -> List[dict]:
    """[{word, count}] for those in more than COMMON sentences."""
    got = [{"word": w, "count": count(w, texts)} for w in words]
    return [x for x in got if x["count"] > COMMON]


def suggest(truth: str, cover: str, names: Iterable[str], texts: List[str]) -> List[str]:
    """Words of the truth that mark it: not a plain word, nobody's name, not in the cover story (that is said aloud),
    and not common. Those written with a capital inside a sentence come first, then the longer ones."""
    people = {p.lower() for n in names for p in re.findall(r"\w+", n or "")}
    seen: dict = {}
    for m in re.finditer(r"[^\W\d_][\w-]*", truth or ""):
        w, low = m[0], m[0].lower()
        if len(w) < 4 or low in _PLAIN or low in people or low in seen or _pattern(w).search(cover or ""):
            continue
        inside = bool(re.search(r"[^\s.!?…][ \t]+$", truth[:m.start()]))
        seen[low] = (w, not (w[0].isupper() and inside), -len(w))
    ranked = [w for w, *_ in sorted(seen.values(), key=lambda x: x[1:])]
    return [w for w in ranked if count(w, texts) <= COMMON][:SUGGEST]


def wrong(entries) -> str:
    """Why these lore entries' shared secrets can't be saved, or ""."""
    for e in entries or []:
        if not isinstance(e, dict) or not e.get("guarded"):
            continue
        name = str(e.get("name") or "").strip()
        which = f"the shared secret “{name}”" if name else "a shared secret"
        words = [str(k).strip() for k in e.get("keys") or [] if str(k).strip()]
        if not str(e.get("content") or "").strip():
            return f"{which} needs the truth"
        if not e.get("access"):
            return f"say who knows {which}: with nobody ticked, nobody can keep it"
        if not words:
            return (f"{which} needs at least one word that gives it away. Sentences with those words are kept from "
                    "everyone who doesn't know it")
        if short := next((w for w in words if len(w) < SHORTEST), ""):
            return f"“{short}” is too short to give {which} away: it would be found in nearly every sentence"
        if len(str(e.get("cover") or "")) > COVER_MAX:
            return f"what they say instead, for {which}, can be {COVER_MAX} characters at most"
    return ""
