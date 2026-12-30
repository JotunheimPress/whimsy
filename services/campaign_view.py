"""narrative_engine's campaign answers in the shapes Whimsy's campaign screen reads (WHIMSY_SERVICES_PLAN.md
S-6, D-9).

narrative_engine's campaign code is a port of Whimsy's, so the shapes are the same but for its names: a
campaign's and a cast member's `player_id` is Whimsy's `persona_id`, a cast member's `template_id` its
`card_id` (D-25). Everything else passes through. `tests/test_campaigns_ne.py` checks the two models still
differ by only these names when narrative_engine's checkout is beside this one.

A plain module: the BFF imports it inside its methods.
"""
from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator, Dict, Optional

PING_S = 10.0          # silence before a ping: pytincture closes a BFF stream after 30 s without an item

MEMBER_NAMES = {"template_id": "card_id", "player_id": "persona_id"}
CAMPAIGN_NAMES = {"player_id": "persona_id"}


def _renamed(d: Dict[str, Any], names: Dict[str, str]) -> Dict[str, Any]:
    return {names.get(k, k): v for k, v in d.items()}


def member(m: Dict[str, Any]) -> Dict[str, Any]:
    return _renamed(m, MEMBER_NAMES)


def cast(c: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    return {mid: member(m) for mid, m in (c or {}).items()}


def campaign(c: Dict[str, Any]) -> Dict[str, Any]:
    return _renamed(c, CAMPAIGN_NAMES)


def state(st: Dict[str, Any]) -> Dict[str, Any]:
    return {**st, "cast": cast(st.get("cast"))}


def beats(items) -> list:
    """The scene buttons with Whimsy's targets: narrative_engine's `core` and `player` are `her` and `me`
    (catalog.TARGET_IN, D-23)."""
    from services.catalog import TARGET_IN

    return [{**b, "target": TARGET_IN.get(b.get("target"), b.get("target"))} for b in items or []
            if isinstance(b, dict)]


def view(v: Dict[str, Any]) -> Dict[str, Any]:
    """`GET …/campaigns/{id}`: campaign, world, state, events, beats, drift, retake_id."""
    return {**v, "campaign": campaign(v.get("campaign") or {}), "state": state(v.get("state") or {}),
            "beats": beats(v.get("beats"))}


def turn_event(event: str, data: Any) -> Optional[Dict[str, Any]]:
    """One SSE event of a turn or Write for me as the dict the page reads: `{"token"}` for text, `{"retry":
    True}` (the shown text starts again), `{"writing": name}` before each character's part of a turn a shared secret is
    kept in ("" for the narrator), `done` and `update` with their cast renamed, `{"error"}`. None for
    anything else."""
    data = data if isinstance(data, dict) else {}
    if event == "text":
        return {"token": str(data.get("delta") or "")}
    if event == "retry":
        return {"retry": True}
    if event == "writing":
        return {"writing": str(data.get("name") or "")}
    if event == "error":
        from services.ne_client import screen_words
        return {"error": screen_words(str(data.get("error") or data.get("detail") or "the story engine stopped"))}
    if event == "done":
        return {**data, "done": True, **({"cast": cast(data["cast"])} if "cast" in data else {})}
    if event == "update":
        return {**data, "update": True, **({"cast": cast(data["cast"])} if "cast" in data else {})}
    return None


async def relay(events) -> AsyncIterator[dict]:
    """A narrative_engine stream (a campaign's or a chat's) as the page's events (`turn_event`); its failure
    as `{"error"}` with the page's words. Anything that isn't narrative_engine's answer is re-raised."""
    from whimsy_web.present import ne_failure

    try:
        async for event, data in events:
            out = turn_event(event, data)
            if out is not None:
                yield out
    except Exception as exc:  # noqa: BLE001 - narrative_engine's answer, else re-raised
        failed = ne_failure(exc)
        if failed is None:
            raise
        yield {"error": failed["error"]}


# ---- reading campaigns -------------------------------------------------------------------------------------
async def has_storyteller(cur) -> bool:
    """Whether this narrative_engine has the storyteller (STORY_CIRCLE_PLAN.md S-1)."""
    return await _has(cur, "campaign_story")


async def has_eras(cur) -> bool:
    """Whether it has settings, eras and timelines (WORLD_ERAS_PLAN.md S-2)."""
    return await _has(cur, "campaign_timeline")


async def has_secrets(cur) -> bool:
    """Whether it keeps a shared secret from those who don't know it (SHARED_SECRETS_PLAN.md S-1)."""
    from services import ne_client

    return await ne_client.keeps_secrets()


async def _has(cur, route: str) -> bool:
    """Whether this narrative_engine has a campaign's route, so what needs it is only offered where it does
    something. Asked of a campaign that can't exist: an engine with the route refuses it with its own
    code, one without answers a bare 404. Any other trouble is a no: a hidden field is no loss."""
    from services.ne_client import Refused

    try:
        await getattr(ne(cur), route)("none")
    except Refused as exc:
        return exc.status == 404 and bool(exc.code)
    except Exception:  # noqa: BLE001
        return False
    return True


def ne(cur):
    """The player's narrative_engine (cards.NoProject without a project)."""
    from services.cards import _ne

    return _ne(cur)


async def pinged(events: AsyncIterator[dict], every: Optional[float] = None) -> AsyncIterator[dict]:
    """`events` with `{"ping": True}` after every PING_S of silence (a long prompt before the first token, the
    extraction between `done` and `update`), as main._keepalive does for Create with AI. The page ignores
    pings. The source is read in its own task and cancelled when the reader goes (Stop, a closed tab)."""
    q: asyncio.Queue = asyncio.Queue()
    end = object()

    async def pump():
        try:
            async for item in events:
                await q.put(item)
        except BaseException as exc:  # noqa: BLE001 - handed to the reader
            await q.put(exc)
        finally:
            await q.put(end)

    task = asyncio.create_task(pump())
    try:
        while True:
            try:
                item = await asyncio.wait_for(q.get(), every or PING_S)
            except asyncio.TimeoutError:
                yield {"ping": True}
                continue
            if item is end:
                return
            if isinstance(item, BaseException):
                raise item
            yield item
    finally:
        if not task.done():
            task.cancel()


async def all_campaigns(cur) -> list:
    """Every campaign record in the project (`GET …/campaigns`, every page), newest first."""
    from services.cards import PAGE

    client, out, cursor = ne(cur), [], None
    while True:
        page = await client.list_campaigns(limit=PAGE, cursor=cursor)
        out += page.get("items") or []
        cursor = page.get("next_cursor")
        if not cursor:
            break
    return sorted(out, key=lambda c: c.get("updated_at") or "", reverse=True)


def turns(events: list) -> int:
    return sum(1 for e in events or [] if e.get("type") == "narration")


def preview(events: list) -> str:
    """The last narration or action, for the rail: speaker tags out, at most 80 characters."""
    import re

    for e in reversed(events or []):
        text = e.get("text") or ""
        if e.get("type") in ("narration", "player_action") and text.strip():
            return " ".join(re.sub(r"^\s*\[[^\]]{1,60}\]\s*", "", text, flags=re.M).split())[:80]
    return ""


def scenario_page(sc: Optional[Dict[str, Any]], names: Dict[str, str], secrets: bool) -> Optional[Dict[str, Any]]:
    """A scenario as a campaign's Scenario tab shows it (CAMPAIGN_SCENARIO_PLAN.md S-1): a kept copy from
    narrative_engine (already the player's view unless `secrets`), or the live scenario for a campaign that
    kept none, filtered here the same way. `names`: card id -> name, the copy's first, then the library's."""
    if not sc:
        return None
    opening = [o for o in sc.get("opening") or [] if isinstance(o, dict)]
    lore = [e for e in sc.get("lore") or [] if isinstance(e, dict)]
    shown_open = opening if secrets else [o for o in opening if o.get("kind") != "note_ai"]
    shown_lore = lore if secrets else [e for e in lore if e.get("visibility", "public") == "public"]
    name = lambda t: names.get(t) or "(gone)"                       # noqa: E731
    cast = [str(t) for t in sc.get("cast") or []]
    return {"name": sc.get("name", ""), "premise": sc.get("description", ""),
            "start_location": sc.get("start_location", ""), "start_date": sc.get("start_date", ""),
            "at_start": [name(t) for t in cast],
            # Who else belongs to the story is the author's until they turn up (narrative_engine #145).
            "storyline": [name(t) for t in sc.get("members") or [] if str(t) not in cast] if secrets else [],
            "people": [{"name": p.get("name", ""), "relation": p.get("relation", "")}
                       for p in sc.get("people") or [] if isinstance(p, dict)],
            "opening": [{"kind": o.get("kind", "narrator"), "text": o.get("text", "")} for o in shown_open],
            "lore": [{"name": e.get("name") or e.get("id", ""), "content": e.get("content", ""),
                      "visibility": "shared secret" if e.get("guarded") else e.get("visibility", "public")}
                     for e in shown_lore],
            "setup_hidden": int(sc.get("setup_hidden", len(opening) - len(shown_open))),
            "lore_hidden": int(sc.get("lore_hidden", len(lore) - len(shown_lore)))}
