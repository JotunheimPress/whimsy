"""Whether what a card or persona says about age makes them under 18. Ages are free text ("17, or 18 by spring",
"late 30s", "4,000 years"), so this errs toward yes: any age under 18 in it counts."""
from __future__ import annotations

import re

_WORDS = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
          "seventeen").split()
_YOUNG = re.compile(r"\b(?:(?:pre-?)?teen(?:s|age|aged|ager|agers)?|child|kid|toddler|infant|baby|newborn|adolescent|"
                    r"minor|under-?age|(?<![-\w])(?:" + "|".join(_WORDS) + r"))\b", re.I)
_NUMBER = re.compile(r"(?<![\w.])(\d+)(?=$|[^\w]|\s*(?:yo|yrs?|y/o)\b)", re.I)
_YEARS_OLD = re.compile(r"\b(\d{1,3}|" + "|".join(_WORDS) + r")[- ]years?[- ]old\b", re.I)


def under_18(age: str, *texts: str) -> bool:
    """From the age field; without one, from the first "N-year-old" in the texts."""
    age = re.sub(r"(?<=\d),(?=\d{3})", "", str(age or "")).strip()
    if age:
        return bool(_YOUNG.search(age)) or any(int(n) < 18 for n in _NUMBER.findall(age))
    found = next((m for m in map(_YEARS_OLD.search, (str(t or "") for t in texts)) if m), None)
    return found is not None and (not found[1].isdigit() or int(found[1]) < 18)
