"""What Play, the home page, shows (ui/play.py), as plain Python so the tests can run it (tests/test_play.py;
CLEAR_START_PLAN.md S-2). It reads what `Shell.shell()` returns and nothing else."""
from __future__ import annotations

CHATS = 5            # recent chats on the home page; the rest are on Chats


def _unplayed(shell: dict) -> list:
    """The campaigns nobody has started: `[{id, name, where}]`, by name."""
    played = set(shell.get("played") or [])
    return sorted(({"id": s["id"], "name": s["name"], "where": w.get("where") or w["name"]}
                   for w in shell.get("worlds") or [] for s in w.get("scenarios") or [] if s["id"] not in played),
                  key=lambda s: s["name"].lower())


def home(shell: dict) -> str:
    """"loading" until the shell is read; "error" when the library or the stories couldn't be, which is not the same
    as having none; "first" with no campaign, no playthrough and no chat, whatever else there is; else "back"."""
    if not shell:
        return "loading"
    if error(shell):
        return "error"
    stories = (shell.get("campaigns") or shell.get("campaign_count") or shell.get("recent")
               or any(w.get("scenarios") for w in shell.get("worlds") or []))
    return "back" if stories else "first"


def error(shell: dict) -> str:
    return shell.get("cast_error") or shell.get("campaigns_error") or ""


def who_where(c: dict) -> str:
    """"You play Corwin. You are here: Flora's house." with what isn't known left out."""
    return " ".join(x for x in (f"You play {c['persona']}." if c.get("persona") else "",
                                f"You are here: {str(c['place']).rstrip('.')}." if c.get("place") else "") if x)


def latest(shell: dict) -> dict | None:
    """The story played last: `{id, name, where, line, preview, again}`. `again` is the address that plays its
    campaign from the start, "" when it has none."""
    c = next(iter(shell.get("campaigns") or []), None)
    if c is None:
        return None
    start = f"#/campaigns/start/{c.get('scenario_id')}/{c.get('player_id') or ''}".rstrip("/")
    return {"id": c["id"], "name": c["name"], "where": c.get("where", ""), "preview": c.get("preview", ""),
            "line": who_where(c) or "The story starts with what you do.",
            "again": start if c.get("scenario_id") else ""}


def drafts(shell: dict) -> list:
    """The stories being set up, each going on where it was left."""
    return [{"name": d.get("name") or "New story", "href": f"#/new-story/{d['id']}", "when": d.get("updated_at", ""),
             "line": f"{d['era']}. Not finished yet." if d.get("era") else "Not finished yet."}
            for d in shell.get("drafts") or []]


def others(shell: dict) -> list:
    """The rows under it, `[{name, line, href, go, when}]`: the other stories being played, then the campaigns
    nobody has started."""
    going = [{"name": c["name"], "href": f"#/campaign/{c['id']}", "go": "Continue", "when": c.get("updated_at", ""),
              "line": " ".join(x for x in (f"{c['where']}." if c.get("where") else "", who_where(c)) if x)}
             for c in (shell.get("campaigns") or [])[1:]]
    return going + [{"name": s["name"], "href": f"#/campaigns/start/{s['id']}", "go": "Play", "when": "",
                     "line": f"{s['where']}. Not played yet."} for s in _unplayed(shell)]


def chats(shell: dict) -> list:
    return [{"name": c["character"], "href": f"#/chat/{c['id']}", "when": c.get("updated_at", ""),
             "line": " ".join(x for x in (f"You are {c['persona']}." if c.get("persona") else "",
                                          c.get("preview") or "No messages yet") if x)}
            for c in (shell.get("recent") or [])[:CHATS]]


def talk(shell: dict) -> str:
    """Where "Just talk to someone" goes: to the cast, or to making the first one."""
    return "#/discover" if shell.get("characters") else "#/create"
