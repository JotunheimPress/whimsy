"""Words for the Adventure packs page (ui/packs.py), from narrative_engine's answers.

Plain Python with no browser imports, so the tests can run it (tests/test_packs.py).
"""
from __future__ import annotations

from typing import List, Set

SHOWN = 12                              # characters named in the delete dialog before "and N more"


def _names(rows, cap: int = SHOWN) -> str:
    names = [r["name"] or "(unnamed)" for r in rows]
    more = len(names) - cap
    return ", ".join(names[:cap]) + (f" and {more} more" if more > 0 else "")


def delete_text(d: dict) -> str:
    """The delete dialog's text, from narrative_engine's dry run."""
    gone = d["delete"]
    lines = [f"{label}: {_names(rows)}" for label, rows in (
        ("Playthroughs", gone["campaigns"]), ("World", [gone["world"]] if gone.get("world") else []),
        ("Campaigns", gone["scenarios"]), ("Characters", gone["characters"]), ("Persona", gone["personas"]))
        if rows]
    text = "This deletes:\n" + "\n".join(f"• {x}" for x in lines) if lines else "Nothing of it is left to delete."
    if d["keep"]:
        text += "\n\nKept, because they're in use:\n" + "\n".join(f'• {k["name"]}: {k["reason"]}' for k in d["keep"])
    return text


def imported_again(rows: List[dict]) -> Set[str]:
    """The imports that are a later copy of a pack imported before (rows newest first, as narrative_engine lists
    them): each but the oldest of those sharing a `pack_id`."""
    seen: Set[str] = set()
    again: Set[str] = set()
    for row in reversed(rows):
        if row.get("pack_id") and row["pack_id"] in seen:
            again.add(row["import_id"])
        seen.add(row.get("pack_id") or "")
    return again
