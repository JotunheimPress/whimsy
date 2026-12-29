"""BFF: the content hubs, for ui/hub.py (jp-parent docs/spec-content-hub.md S-7): what they hold, and adding from them.

Worlds, eras and characters are narrative_engine's to add, portrait styles npc_maker's (D-17); this class calls the two and
never reads a hub itself. Everyone signed in may look and add to their own project (D-23). What it tells the page
about an item holds no secrets, only how many there are (D-21): whoever adds it may be about to play it.

On screen a setting is a World and a world an Era; the code keeps narrative_engine's names. Holds nothing between calls.
"""
from __future__ import annotations

from pytincture.dataclass import backend_for_frontend

SIGNED_OUT = {"ok": False, "error": "not signed in", "signed_out": True}
OLD_ENGINE = "The story engine needs updating before it can read a hub."
OLD_MAKER = "npc_maker needs updating before it can use the hub."

ONLY_ADMINS = "Only an admin shares to the hub."
STYLE_IDS = {"kind", "id", "basis", "rating", "published_at", "schema", "family", "sampler", "scheduler", "fallback"}
ASKED = (("by", "who it is by"), ("basis", "what it is"), ("rating", "who it is for"))


def _failed(exc) -> dict:
    from whimsy_web.present import npc_failure

    failed = npc_failure(exc)
    if failed is None:
        raise exc
    if failed.get("error"):
        failed["error"] = failed["error"][:1].upper() + failed["error"][1:]
    return failed


def _ref(p) -> dict:
    """An item as the page names it: exactly the version it was shown, from the hub it was shown in."""
    p = p if isinstance(p, dict) else {}
    return {"id": str(p.get("id") or ""), "version": p.get("version"), "source": p.get("source")}


def _body(era, setting, characters, dry_run: bool) -> dict:
    """narrative_engine's HubAddRequest from the page's picks, and nothing else the page may have sent."""
    out = {"characters": [{**_ref(c), "name_taken": str(c.get("name_taken") or "keep"),
                           "into": [str(w) for w in c.get("into") or []]} for c in characters or []], "dry_run": dry_run}
    if era:
        out["era"] = _ref(era)
    if setting:
        use = str(setting.get("use") or "none")
        out["setting"] = {"use": use, **({"world_id": str(setting.get("world_id") or "")} if use == "mine" else
                                         _ref(setting) if use == "suggested" else {})}
    return out


def _marks(items: list) -> dict:
    """Hub id -> the project's copy: {id, name, version, source}. `version` 0: the one it was published from."""
    out: dict = {}
    for x in items:
        h = (x.get("extra") or {}).get("hub")
        h = h if isinstance(h, dict) else {}
        pub = h.get("published") if isinstance(h.get("published"), dict) else {}
        if h.get("id"):
            out.setdefault(h["id"], {"id": x["id"], "name": x["name"], "version": h.get("version") or 0,
                                     "source": h.get("source") or ""})
        if pub.get("id") and pub.get("of") == x["id"]:
            out.setdefault(pub["id"], {"id": x["id"], "name": x["name"], "version": 0, "source": ""})
    return out


def _find(items: list, kind: str, hub_id: str, source: str = "") -> dict | None:
    """The listed item, from `source` if it is there."""
    found = [i for i in items if i["kind"] == kind and i["id"] == hub_id]
    return next((i for i in found if i["source"] == source), found[0] if found else None)


def _read_mark(preview: dict) -> str:
    """A mark of the texts a preview showed. Not of the ids: one not minted yet is another each time."""
    import hashlib
    import json

    texts = [[t["where"], t["text"]] for t in preview["texts"] if not t.get("id")]
    return hashlib.sha256(json.dumps([texts, bool(preview["picture"])]).encode()).hexdigest()


@backend_for_frontend
class HubPage:
    def __init__(self, _user: dict = None) -> None:
        self._user = _user or {}

    async def _ne(self):
        from services import campaign_view
        from whimsy_web.auth import ctx_for

        self._cur = await ctx_for(self._user)
        return None if self._cur is None else campaign_view.ne(self._cur)

    async def _styles(self, cur) -> dict:
        """The hubs' portrait styles and which of them the project has; {} when its portraits aren't npc_maker's. A
        npc_maker that is down or old is said on the page, and the rest of the hub still shows."""
        import asyncio

        from services import npc_client, npc_move

        if not npc_move.on_npc_maker(cur.user.id, cur.project):
            return {}
        c = npc_client.for_player(cur)
        try:
            got, own = await asyncio.gather(c.hub_styles(), c.templates())
        except npc_client.NpcRefused as exc:
            return {"error": OLD_MAKER if exc.status == 404 else _failed(exc)["error"]}
        except npc_client.NpcDown as exc:
            return {"error": str(exc)}
        have = {}
        for t in own.get("templates") or []:
            h = t.get("hub") if isinstance(t.get("hub"), dict) else {}
            if h.get("id") and h.get("version", 0) >= have.get((h["id"], h.get("source")), {}).get("version", 0):
                have[(h["id"], h.get("source"))] = {"id": t["id"], "name": (t.get("template") or {}).get("name", ""),
                                                    "version": h.get("version") or 0}
        return {"items": [{**i, "have": have.get((i["id"], i["source"]))} for i in got.get("items") or []],
                "problems": got.get("problems") or []}

    async def list(self) -> dict:
        """Everything the hubs hold, each with the project's own copy (`have`); hubs that can't be read
        (`problems`); copies with a newer version (`updates`)."""
        import asyncio

        from services import cards, catalog
        from services.ne_client import Refused

        try:
            ne = await self._ne()
            if ne is None:
                return SIGNED_OUT
            cur = self._cur
            got, updates, worlds, people, styles = await asyncio.gather(
                ne.list_hub_items(), ne.list_hub_updates(), catalog.raw_all(cur, "world"), cards.raw_all(cur),
                self._styles(cur))
        except Refused as exc:
            return {"ok": False, "error": OLD_ENGINE} if exc.status == 404 else _failed(exc)
        except Exception as exc:  # noqa: BLE001 - every failure is an answer the page shows
            return _failed(exc)
        here = {"character": _marks(people), "setting": _marks([w for w in worlds if w.get("kind") == "setting"]),
                "era": _marks([w for w in worlds if w.get("kind") != "setting"])}
        items = [{**i, "have": here[i["kind"]].get(i["id"])} for i in got.get("items") or [] if i["kind"] in here]
        problems = {(p["source"], p["detail"]): p for p in [*(got.get("problems") or []), *(styles.get("problems") or [])]}
        return {"ok": True, "items": items + (styles.get("items") or []), "problems": list(problems.values()),
                "updates": updates.get("items") or [], "styles": bool(styles), "styles_error": styles.get("error") or ""}

    async def era(self, pick: dict) -> dict:
        """What the three questions about an era need: its World and what that brings, the project's own Worlds, and its
        characters: in the hub or not, here already or not, and how many secrets of the era are theirs."""
        import asyncio

        from services import catalog

        ref = _ref(pick)
        try:
            ne = await self._ne()
            if ne is None:
                return SIGNED_OUT
            item, listed, worlds, alone = await asyncio.gather(
                ne.hub_item("era", ref["id"], ref["version"], ref["source"]), ne.list_hub_items(),
                catalog.raw_all(self._cur, "world"), ne.hub_add(_body(ref, None, [], True)))
            items = listed.get("items") or []
            people = []
            for p in item.get("characters") or []:
                x = _find(items, "character", p["id"], ref["source"] or "")
                people.append({"id": p["id"], "name": p.get("name") or (x or {}).get("name") or p["id"],
                               "in_cast": p.get("in_cast", True), "about": (x or {}).get("about") or "",
                               "version": (x or {}).get("version"), "source": (x or {}).get("source"),
                               "in_hub": x is not None})
            found = [p for p in people if p["in_hub"]]
            # "beside" only asks who is here already: two of them may share one name of the project's.
            asked = await ne.hub_add(_body(ref, None, [{**p, "name_taken": "beside"} for p in found], True)) if found else {}
            here = {c["id"]: c.get("here") for c in asked.get("characters") or []}
            secrets = {w["id"]: w["secrets"] for w in alone.get("waiting") or []}
            suggested = next((s for s in item.get("suggests") or [] if s["kind"] == "setting"), None)
            if suggested is not None:
                x = _find(items, "setting", suggested["id"], ref["source"] or "")
                have = _marks([w for w in worlds if w.get("kind") == "setting"]).get(suggested["id"])
                suggested = {"id": suggested["id"], "name": (x or suggested).get("name") or suggested["id"],
                             "why": suggested.get("why") or "", "have": have, "in_hub": x is not None,
                             "version": (x or {}).get("version"), "source": (x or {}).get("source"),
                             "counts": (await ne.hub_item("setting", x["id"], x["version"], x["source"]))["counts"]
                             if x is not None else {}}
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "era": {k: item.get(k) for k in ("id", "version", "source", "name", "about", "counts")},
                "suggested": suggested, "styles": [s for s in item.get("suggests") or [] if s["kind"] == "style"],
                "mine": sorted(({"id": w["id"], "name": w["name"]} for w in worlds if w.get("kind") == "setting"),
                               key=lambda w: w["name"].lower()),
                "people": [{**p, "here": here.get(p["id"]), "secrets": secrets.get(p["id"], 0)} for p in people]}

    async def rules(self, kind: str, pick: dict) -> dict:
        """What an era or a World tells the narrator, in full and only when asked for (D-22): it steers the story, and
        may give some of it away. Its lore and events aren't in the answer."""
        ref = _ref(pick)
        try:
            ne = await self._ne()
            if ne is None:
                return SIGNED_OUT
            got = await ne.hub_item(kind, ref["id"], ref["version"], ref["source"], True)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        c = got.get("item") or {}
        return {"ok": True, "description": str(c.get("description") or ""), "rules": str(c.get("rules") or ""),
                "guidance": str(c.get("narrator_guidance") or ""), "style": str(c.get("writing_style") or "")}

    async def add(self, era: dict | None, setting: dict | None, characters: list, dry_run: bool) -> dict:
        """Add what was picked, or (`dry_run`) say what that would be."""
        try:
            ne = await self._ne()
            if ne is None:
                return SIGNED_OUT
            got = await ne.hub_add(_body(era, setting, characters, dry_run))
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, **got}

    async def update(self, kind: str, item_id: str) -> dict:
        """The project's copy brought up to its hub's newest version, in place."""
        try:
            ne = await self._ne()
            if ne is None:
                return SIGNED_OUT
            return {"ok": True, **(await ne.hub_update(kind, item_id))}
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)

    async def add_style(self, pick: dict, again: bool = False) -> dict:
        """A portrait style as one of the project's own. The default stays what it was (D-2)."""
        from services import npc_client, npc_move

        ref = _ref(pick)
        try:
            if await self._ne() is None:
                return SIGNED_OUT
            if not npc_move.on_npc_maker(self._cur.user.id, self._cur.project):
                return {"ok": False, "error": "Portrait styles are for a project on npc_maker."}
            got = await npc_client.for_player(self._cur).add_style(ref["id"], ref["version"], ref["source"], again)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "added": got["styles"][0], "notes": got.get("notes") or []}

    # --- sharing (admins; S-8) ------------------------------------------------------------------------------------
    async def _admin(self):
        """(narrative_engine, None) for an admin, else (None, why not). npc_maker checks again before it writes; asked
        first here because making the file uses up a version."""
        ne = await self._ne()
        if ne is None:
            return None, SIGNED_OUT
        if self._cur.user.role != "admin":
            return None, {"ok": False, "error": ONLY_ADMINS}
        return ne, None

    def _maker(self):
        from services import npc_client

        return npc_client.for_player(self._cur)

    async def _make(self, ne, kind: str, item_id: str, said: dict, preview: bool):
        """The item's file, or its preview: a style from npc_maker, anything else from narrative_engine."""
        said = said if isinstance(said, dict) else {}
        body = {k: str(said.get(k) or "").strip() for k in ("by", "about", "basis", "rating", "notes")}
        if kind == "style":
            got = await self._maker().style_hub_item(item_id, body, preview)
            if not preview:
                return got
            # npc_maker doesn't say which are words for programs; its id and date are new in every preview.
            return {"left_out": [], "picture": False, **got, "texts": [
                {**t, "id": t["where"].rsplit(" › ", 1)[-1] in STYLE_IDS} for t in got["texts"]]}
        if said.get("style"):
            body["suggests"] = [{"kind": "style", "id": str(said["style"]), "name": str(said.get("style_name") or "")}]
        make = ne.template_hub_item if kind == "character" else ne.world_hub_item
        return await make(item_id, body, True if preview else None)

    async def _named(self, ne, said: dict) -> dict:
        """What was said, with the suggested style's name from the hub."""
        if not isinstance(said, dict) or not said.get("style"):
            return said
        x = _find((await ne.list_hub_items("style")).get("items") or [], "style", str(said["style"]))
        return {**said, "style_name": x["name"] if x else ""}

    async def share_start(self, kind: str, item_id: str) -> dict:
        """What the form starts with: the item's name, what was said of its last version (`last`), the hub's styles."""
        ne, no = None, None
        try:
            ne, no = await self._admin()
            if no:
                return no
            if kind == "style":
                own = (await self._maker().templates()).get("templates") or []
                t = next((t for t in own if t["id"] == item_id and not t.get("built_in")), None)
                if t is None:
                    return {"ok": False, "error": "Only a style of your own can be shared: copy this one first."}
                got = {"id": t["id"], "name": (t.get("template") or {}).get("name"), "extra": {"hub": t.get("hub")}}
            else:
                got = await (ne.get_template(item_id) if kind == "character" else ne.get_world(item_id))
            items = (await ne.list_hub_items()).get("items") or []
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        what = kind if kind in ("character", "style") else "setting" if got.get("kind") == "setting" else "era"
        h = (got.get("extra") or {}).get("hub")
        pub = h.get("published") if isinstance(h, dict) and isinstance(h.get("published"), dict) else {}
        last = _find(items, what, pub["id"]) if pub.get("id") and pub.get("of") == got["id"] else None
        return {"ok": True, "name": got.get("name") or "", "kind": what,
                "last": {k: last.get(k) for k in ("version", "by", "about", "basis", "rating")} if last else None,
                "suggested": [s["id"] for s in (last or {}).get("suggests") or [] if s["kind"] == "style"],
                "styles": [{"id": i["id"], "name": i["name"]} for i in items if i["kind"] == "style"]}

    async def share_preview(self, kind: str, item_id: str, said: dict) -> dict:
        """Every text that would go out, what stays, and what it names that isn't in the hub (`missing`). Saves
        nothing. `read` marks exactly this, for `share`."""
        try:
            ne, no = await self._admin()
            if no:
                return no
            if blank := [label for k, label in ASKED if not str((said or {}).get(k) or "").strip()]:
                return {"ok": False, "error": f"Say {', '.join(blank)} first."}
            got = await self._make(ne, kind, item_id, await self._named(ne, said), True)
            items = (await ne.list_hub_items()).get("items") or []
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        m = got["manifest"]
        named = [("character", p) for p in m.get("characters") or []] + [(s["kind"], s) for s in m.get("suggests") or []]
        return {"ok": True, "texts": got["texts"], "left_out": got["left_out"], "picture": bool(got["picture"]),
                "missing": [p.get("name") or p["id"] for k, p in named if _find(items, k, p["id"]) is None],
                "read": _read_mark(got)}

    async def share(self, kind: str, item_id: str, said: dict, read: str) -> dict:
        """The item's next version, into the hub: only what was read (`changed` when it isn't that any more)."""
        from services import npc_client

        try:
            ne, no = await self._admin()
            if no:
                return no
            said = await self._named(ne, said)
            if _read_mark(await self._make(ne, kind, item_id, said, True)) != read:
                return {"ok": False, "changed": True, "error": "It changed since you looked: here it is again."}
            data = await self._make(ne, kind, item_id, said, False)
            return {"ok": True, "item": await npc_client.for_player(self._cur).publish_hub_item(data)}
        except npc_client.NpcRefused as exc:
            return {"ok": False, "error": ONLY_ADMINS if exc.status == 403 else OLD_MAKER if exc.status == 404
                    else _failed(exc)["error"]}
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
