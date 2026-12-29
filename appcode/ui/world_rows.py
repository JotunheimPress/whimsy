"""What the Worlds page shows, worked out without a browser (WORLD_ERAS_PLAN.md S-2)."""
from __future__ import annotations

from ui.writing_style import waiting

STYLE_WAITS = "Its writing style isn't in use: edit it to read it and turn it on"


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


def tree(data: dict) -> list:
    """The page (CLEAR_START_PLAN.md S-4): `[{id, name, about, eras: [{id, name, about, cast, campaigns}]}]`. A world
    that stands alone is a World with one era, both under its own name, and its `id` is "" (D-13): there is no World
    to edit yet. A campaign is `{name, go, href}`."""
    names = {c["id"]: c["name"] for c in data.get("characters") or []}

    def era(w: dict) -> dict:
        return {"id": w["id"], "name": w["name"], "about": " · ".join(x for x in (dates(w), STYLE_WAITS if waiting(w) else "",
                                                                          w.get("description") or "") if x),
                "cast": [names[c] for c in w.get("cast") or [] if c in names],
                "campaigns": [{"name": c["name"], "go": "Continue" if c.get("latest") else "Play",
                               "href": f"#/campaign/{c['latest']}" if c.get("latest") else f"#/campaigns/start/{c['id']}"}
                              for c in w.get("campaigns") or []]}
    out = []
    for setting, eras in by_setting(data.get("worlds") or []):
        if setting is not None:
            out.append({"id": setting["id"], "name": setting["name"], "about": " · ".join(x for x in (STYLE_WAITS if waiting(setting) else "", setting.get("description") or "") if x),
                        "eras": [era(w) for w in eras]})
        else:
            out += [{"id": "", "name": w["name"], "about": "", "eras": [era(w)]} for w in eras]
    return sorted(out, key=lambda w: w["name"].lower())
