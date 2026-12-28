"""What the Worlds page shows, worked out without a browser (WORLD_ERAS_PLAN.md S-2)."""
from __future__ import annotations


def key(e: dict) -> str:
    return " ".join(str(e.get("name") or "").lower().split())


def by_setting(worlds: list) -> list:
    """`[(setting, its worlds)]`: settings by name, each with its eras, the earliest first; then `(None, …)`, the
    worlds that build on nothing, or on a setting that is gone."""
    settings = {w["id"]: w for w in worlds if w.get("kind") == "setting"}
    eras: dict = {sid: [] for sid in settings}
    alone = []
    for w in worlds:
        if w["id"] not in settings:
            eras.get(w.get("builds_on") or "", alone).append(w)
    out = [(s, sorted(eras[s["id"]], key=lambda w: (not w.get("starts"), w.get("starts") or "", w["name"].lower())))
           for s in sorted(settings.values(), key=lambda s: s["name"].lower())]
    return out + ([(None, sorted(alone, key=lambda w: w["name"].lower()))] if alone else [])


def inherited(far: list, near: list) -> list:
    """The setting's entries this world doesn't have its own version of, by id or by name (narrative_engine's
    layers.without)."""
    ids, names = {e.get("id") for e in near}, {key(e) for e in near} - {""}
    return [e for e in far if e.get("id") not in ids and key(e) not in names]


def dates(w: dict) -> str:
    """"1912-04-10 to 1912-04-15", or what there is of it."""
    a, b = w.get("starts") or "", w.get("ends") or ""
    return f"{a} to {b}" if a and b else f"from {a}" if a else f"until {b}" if b else ""
