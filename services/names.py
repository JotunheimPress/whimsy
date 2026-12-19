"""Name matching and a model's JSON, for Create with AI (from the in-repo engine's cast and state code, S-12).

Names: "Vivienne Halden" fits Vivienne Ashcroft Halden (each word in order, a one-letter slip in a long word
allowed); "MorganHalden" is two words. `parse_json`: the first JSON object in a model's answer.
"""
from __future__ import annotations

import json
import re
from typing import List, Optional

FUZZY_MIN = 5         # letters a name word needs before a one-letter slip still matches it


def name_words(name: str) -> List[str]:
    """Lower-case words; "MorganHalden" is two (a model ran them together)."""
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name or "")
    return re.findall(r"[\w-]+", re.sub(r"['\u2019]s\b", "", name.lower()))


def _one_off(a: str, b: str) -> bool:
    """At most one letter changed, added or dropped."""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    return any(long_[:i] + long_[i + 1:] == short for i in range(len(long_)))


def same_word(a: str, b: str) -> bool:
    """The same name word, allowing a one-letter slip in a long one. Short words must match exactly, or Mara
    would be Mary."""
    return a == b or (min(len(a), len(b)) >= FUZZY_MIN and _one_off(a, b))


def in_order(part: List[str], whole: List[str]) -> bool:
    """Each word of `part` in `whole`, in order (a one-letter slip in a long word allowed)."""
    it = iter(whole)
    return all(any(same_word(w, x) for x in it) for w in part)


def parse_json(answer: str) -> Optional[dict]:
    """The first JSON object in the answer, or None."""
    text = (answer or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start = text.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                esc = (ch == "\\") and not esc
                if ch == '"' and not esc:
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        out = json.loads(text[start:i + 1])
                    except ValueError:
                        break
                    return out if isinstance(out, dict) else None
        start = text.find("{", start + 1)
    return None
