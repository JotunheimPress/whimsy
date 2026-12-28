"""Words for the Hub page (ui/hub.py), from what narrative_engine answers. Plain Python with no browser imports, so the
tests can run it (tests/test_hub.py). Nothing here is escaped: ui/hub.py does that."""
from __future__ import annotations

KIND = {"setting": "World", "era": "Era", "character": "character", "style": "portrait style"}
RATING = {"everyone": "for everyone", "teen": "for teens and up", "mature": "for adults"}


def many(n: int, one: str, more: str = "") -> str:
    return f"{n} {one if n == 1 else more or one + 's'}"


def byline(i: dict) -> str:
    return " · ".join(x for x in (f'version {i["version"]}', f'by {i["by"]}', ", ".join(x for x in (i["basis"], i["licence"]) if x),
                                  RATING.get(i.get("rating"), ""), i["source"]) if x)


def holds(counts: dict) -> str:
    """"12 notes, 3 of them secret, and 4 events": how much there is, never what (D-21)."""
    notes, secrets, events = (int(counts.get(k) or 0) for k in ("lore", "secrets", "events"))
    said = many(notes, "note") + (f", {secrets} of them secret" if secrets else "") if notes else ""
    return " and ".join(x for x in (said, many(events, "event") if events else "") if x)


def without_world(s: dict) -> str:
    """What an era loses when it is added with no World."""
    got = holds(s.get("counts") or {})
    return (f'What holds in every era of {s["name"]} stays out' + (f': {got}, and its rules.' if got else ", its rules included.")
            + (f' The author says: {s["why"]}' if s.get("why") else ""))


def listed(items: list, tab: str, query: str = "") -> list:
    """A tab's items: on Worlds the eras under the World they were written for, then Worlds and eras on their own."""
    words = query.lower().split()

    def fits(i: dict) -> bool:
        text = f'{i["name"]} {i.get("about") or ""} {i["by"]}'.lower()
        return all(w in text for w in words)
    if tab != "era":
        return [("", [i for i in items if i["kind"] == tab and fits(i)])]
    names: dict = {}
    groups: dict = {}
    for i in items:
        if i["kind"] == "setting":
            names[i["id"]] = i["name"]
            groups.setdefault(i["id"], []).insert(0, i)
        elif i["kind"] == "era":
            s = next((s for s in i.get("suggests") or [] if s["kind"] == "setting"), None)
            if s:
                names.setdefault(s["id"], s.get("name") or "")
            groups.setdefault(s["id"] if s else "", []).append(i)
    out = [(names.get(k, ""), [i for i in g if fits(i)]) for k, g in groups.items()]
    return sorted(((n, g) for n, g in out if g), key=lambda g: (not g[0], g[0].lower()))


def plan(d: dict) -> list:
    """What an add would do, or did: one line each."""
    out = []
    if d.get("era"):
        out.append(f'Era: {d["era"]["name"]}')
    s = d.get("setting")
    if s:
        out.append(f'World: {s["name"]}' + ("" if s["how"] == "added" else ", which you have already"))
    elif d.get("era"):
        out.append("No World")
    for c in d.get("characters") or []:
        mine = (c.get("here") or {}).get("name") or c["name"]
        what = {"added": "", "kept": f", as your own {mine}", "replaced": f", in place of your {mine}"}[c["how"]]
        out.append(f'Character: {c["name"]}{what}')
    return out


def waits(rows: list) -> str:
    """Secrets of characters who weren't picked (D-10)."""
    if not rows:
        return ""
    each = ", ".join(f'{w["name"] or "someone"} ({w["secrets"]})' for w in rows)
    n = sum(w["secrets"] for w in rows)
    return (f'{many(n, "secret")} {"waits" if n == 1 else "wait"} for characters who aren\'t here: {each}. Until you add them, '
            'only the narrator knows.')


def review(texts: list) -> tuple:
    """What goes out, for its author to read: (texts, ids and settings), what a portrait is drawn from first, since that
    can name a real person (D-20)."""
    def drawn(t: dict) -> bool:
        return any(part in ("look", "appearance") for part in t["where"].split(" › "))
    words = [t for t in texts if not t.get("id")]
    return ([t for t in words if drawn(t)] + [t for t in words if not drawn(t)], [t for t in texts if t.get("id")])


def not_there(names: list) -> str:
    """What an item names that nobody could add with it yet."""
    return (f"Not in the hub yet: {', '.join(names)}. Share them too, or whoever adds this gets it without them."
            if names else "")


def update_note(u: dict) -> str:
    if not u["edited"]:
        return ""
    return ("You changed yours, so it is left as it is." if u["kind"] == "setting" else
            "You changed yours, so the new version can only be added beside it.")
