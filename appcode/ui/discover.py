"""Cast — the home screen (#90, was Discover): Ember's hero, a "pick up where you left
off" rail, and the 3:4 portrait grid of your cast, filtered by **world** (All worlds · each
world · No world), then by that world's scenarios, then by tag. Each card shows the worlds
its member belongs to. Cast with no world shows under All worlds and under No world.

Clicking a card opens its profile (ui/profile.py), as on Ember — a card is never a
one-click chat, because which greeting, persona or scenario to start with is the
decision the profile is for. The corner pill is the shortcut: **Continue →** the latest
chat, or **Chat →** a fresh one for someone you have not talked to yet.

The top bar's search filters this grid live (name, tagline, tags). ``#/character/<id>``
opens a profile directly.
"""
from __future__ import annotations

import random

import js

from bff.library import Library
from ui.common import Listeners, ago, attr, closest, esc, failed, persona_url, portrait_url, spawn
from ui.profile import ProfileModal


NO_WORLD = "_none"


def _card_html(c: dict, world_names: dict | None = None) -> str:
    art = (f'<img src="{esc(portrait_url(c["id"], c.get("updated_at", "")))}" alt="" loading="lazy">'
           if c.get("has_portrait") else
           f'<span class="pt-card-letter">{esc((c["name"] or "?")[:1].upper())}</span>')
    pill = ("Continue →", "continue") if c.get("latest_chat") else ("Chat →", "new")
    meta = [f'{c["chats"]} chat{"s" if c["chats"] != 1 else ""}' if c.get("chats") else "new"]
    if c.get("tags"):
        meta.append(f'<span class="pt-tag">{esc(c["tags"][0])}</span>')
    worlds = [world_names[w] for w in c.get("worlds") or [] if w in (world_names or {})]
    chips = ("<span class=\"pt-card-worlds\">" + "".join(
        f'<span class="pt-chip"><i class="mdi mdi-earth"></i>{esc(w)}</span>' for w in worlds[:3])
        + (f'<span class="pt-chip">+{len(worlds) - 3}</span>' if len(worlds) > 3 else "") + "</span>"
        if worlds else "")
    return (
        f'<article class="pt-card" data-open="{esc(c["id"])}" tabindex="0" '
        f'aria-label="{esc(c["name"])}">'
        f'<div class="pt-card-art">{art}</div>'
        f'<button class="pt-card-pill" data-quick="{esc(c["id"])}" data-kind="{pill[1]}">{pill[0]}</button>'
        '<div class="pt-card-foot">'
        f'<b>{esc(c["name"])}</b>'
        f'<span class="pt-card-tag">{esc(c.get("tagline") or "")}</span>'
        f'<span class="pt-card-meta">{" · ".join(meta)}</span>'
        f'{chips}</div></article>')


class DiscoverView:
    def __init__(self, app, arg: str = "") -> None:
        self.app = app
        self.open_id = arg
        self.tag = ""
        self.world = ""           # "" = all worlds, NO_WORLD, or a world id
        self.scenario = ""        # "" = the whole world, or one of its scenarios' ids
        self.listeners = Listeners()
        self.root = None
        self.modal = None

    # --- mount -----------------------------------------------------------------
    def mount(self, root) -> None:
        self.root = root
        self.listeners.on(root, "click", self._on_click)
        self.listeners.on(root, "keydown", self._on_key)
        self.render()
        if self.open_id and self.app.shell:
            self.open_profile(self.open_id)
        if self.app.shell:
            # Campaign turns don't refresh the shell the way chats do, so the "pick up where
            # you left off" rail would show the campaign as it was when the page loaded.
            spawn(self.app.refresh(), "shell")

    def unmount(self) -> None:
        self.listeners.clear()
        if self.modal is not None:
            self.modal.close()

    def on_shell(self, _data) -> None:
        self.render()
        if self.open_id and self.modal is None:
            self.open_profile(self.open_id)

    def on_query(self, _query: str) -> None:
        self._render_grid()

    # --- render ----------------------------------------------------------------
    def render(self) -> None:
        shell = self.app.shell or {}
        chars = shell.get("characters") or []
        recent = shell.get("recent") or []
        if not shell:
            self.root.innerHTML = '<div class="pt-page"><div class="pt-skel-hero"></div></div>'
            return
        if not chars and shell.get("cast_error"):
            # narrative_engine down, or no project yet: the cast isn't empty, it couldn't be read.
            self.root.innerHTML = (
                '<div class="pt-page"><section class="pt-hero">'
                '<div class="pt-kicker">Your cast couldn\'t be loaded</div>'
                f'<p class="pt-lead">{esc(shell["cast_error"])}</p></section></div>')
            return
        if not chars:
            self.root.innerHTML = (
                '<div class="pt-page"><section class="pt-hero">'
                '<div class="pt-kicker">Your cast is empty</div>'
                '<h1 class="pt-h1 big">Make someone. <em>Then go somewhere together.</em></h1>'
                '<p class="pt-lead">Write a cast member in the studio, or import a V2/V3 card '
                'from SillyTavern or Chub.</p>'
                '<div class="pt-hero-btns"><a class="pt-btn primary" href="#/create">'
                '<i class="mdi mdi-plus"></i>Create one</a></div></section></div>')
            return
        n_chats = sum(c.get("chats", 0) for c in chars)
        tags: dict[str, int] = {}
        for c in chars:
            for t in c.get("tags") or []:
                tags[t] = tags.get(t, 0) + 1
        top_tags = sorted(tags, key=lambda t: (-tags[t], t.lower()))[:12]
        pills = "".join(
            f'<button class="pt-pill{" on" if self.tag == t else ""}" data-tag="{esc(t)}">{esc(t or "All tags")}</button>'
            for t in ["", *top_tags])
        self.root.innerHTML = (
            '<div class="pt-page">'
            '<section class="pt-hero">'
            '<div class="pt-kicker">campaigns · chat scenes · adventure packs</div>'
            '<h1 class="pt-h1 big">Play a campaign. <em>Make the story yours.</em></h1>'
            '<p class="pt-lead">Step into a world as your own character: a narrator runs the story, '
            'and what each of the people in it knows stays theirs. '
            'Or just talk with one of your cast in a chat scene.</p>'
            '<div class="pt-hero-btns">'
            '<a class="pt-btn primary" href="#/campaigns"><i class="mdi mdi-sword-cross"></i>Your campaigns</a>'
            '<button class="pt-btn" data-act="browse"><i class="mdi mdi-cards-outline"></i>Browse your cast</button>'
            '<a class="pt-btn" href="#/create"><i class="mdi mdi-plus"></i>Create one</a>'
            '<button class="pt-btn" data-act="surprise"><i class="mdi mdi-shuffle-variant"></i>Surprise me</button>'
            '</div>'
            '<div class="pt-hero-stats">'
            + "".join(f'<span><b>{n}</b> {word}{"" if n == 1 else "s"}</span>'
                      for n, word in ((shell.get("campaign_count", 0), "playthrough"), (len(chars), "cast member"),
                                      (n_chats, "chat scene"), (len(shell.get("personas") or []), "persona")))
            + '</div></section>'
            + self._continue_rail(recent, shell.get("campaigns"))
            + '<div class="pt-section-h" id="dc-cast"><h2>Cast</h2>'
            f'<span id="dc-count"></span></div>'
            '<div class="pt-pills" id="dc-worlds"></div>'
            '<div class="pt-pills" id="dc-scenarios"></div>'
            f'<div class="pt-pills">{pills}</div>'
            '<div class="pt-grid" id="dc-grid"></div>'
            '</div>')
        self._render_grid()

    def _continue_rail(self, recent: list, campaigns: list | None = None) -> str:
        """The latest chat per character and the campaigns being played, newest first."""
        seen, items = set(), []
        for c in recent:
            if c["character_id"] not in seen:
                seen.add(c["character_id"])
                items.append(("chat", c))
        items += [("campaign", c) for c in campaigns or []]
        items.sort(key=lambda kc: kc[1].get("updated_at") or "", reverse=True)
        tiles = []
        for kind, c in items[:6]:
            if kind == "chat":
                name, href = c["character"], f'#/chat/{c["id"]}'
                url = portrait_url(c["character_id"]) if c.get("has_portrait") else ""
                badge = ""
            else:
                name, href = c["name"], f'#/campaign/{c["id"]}'
                url = (portrait_url(c["card_id"]) if c.get("card_id") else
                       persona_url(c["persona_id"]) if c.get("persona_id") else "")
                badge = '<span class="pt-rtile-kind"><i class="mdi mdi-sword-cross"></i>Playthrough</span>'
            art = (f'<img src="{esc(url)}" alt="" loading="lazy">' if url else
                   f'<span class="pt-card-letter">{esc((name or "?")[:1].upper())}</span>')
            line = " · ".join(x for x in (ago(c.get("updated_at", "")),
                                          c.get("place") if kind == "campaign" else "",
                                          c.get("preview") or "") if x)
            tiles.append(
                f'<a class="pt-rtile" href="{esc(href)}">'
                f'<span class="pt-rtile-art">{art}</span>{badge}'
                f'<span class="pt-rtile-txt"><b>{esc(name)}</b>'
                f'<span>{esc(line)}</span></span>'
                '<span class="pt-card-pill static">Continue →</span></a>')
        if not tiles:
            return ""
        return ('<div class="pt-section-h"><h2>Pick up where you left off</h2></div>'
                f'<div class="pt-rail">{"".join(tiles)}</div>')

    def _render_filters(self, worlds: list) -> None:
        """The world pills, and the chosen world's scenario pills."""
        box = self.root.querySelector("#dc-worlds")
        if not box:
            return
        if self.world and self.world != NO_WORLD and not any(w["id"] == self.world for w in worlds):
            self.world, self.scenario = "", ""          # that world was deleted
        opts = [("", "All worlds")] + [(w["id"], w["name"]) for w in worlds] + [(NO_WORLD, "No world")]
        box.innerHTML = "".join(
            f'<button class="pt-pill{" on" if self.world == wid else ""}" data-world="{esc(wid)}">'
            + ('<i class="mdi mdi-earth"></i>' if wid and wid != NO_WORLD else "")
            + f'{esc(name)}</button>' for wid, name in opts) if worlds else ""
        world = next((w for w in worlds if w["id"] == self.world), None)
        scen = self.root.querySelector("#dc-scenarios")
        scenarios = (world or {}).get("scenarios") or []
        if not any(sc["id"] == self.scenario for sc in scenarios):
            self.scenario = ""
        scen.innerHTML = "".join(
            f'<button class="pt-pill small{" on" if self.scenario == sid else ""}" data-scenario="{esc(sid)}">'
            f'{esc(name)}</button>'
            for sid, name in [("", f"All of {world['name']}")] + [(x["id"], x["name"]) for x in scenarios]
        ) if world and scenarios else ""

    def _render_grid(self) -> None:
        grid = self.root.querySelector("#dc-grid") if self.root else None
        if not grid:
            return
        shell = self.app.shell or {}
        chars = shell.get("characters") or []
        worlds = shell.get("worlds") or []
        self._render_filters(worlds)
        names = {w["id"]: w["name"] for w in worlds}
        q = (self.app.query or "").strip().lower()

        def match(c: dict) -> bool:
            if self.world == NO_WORLD and c.get("worlds"):
                return False
            if self.world and self.world != NO_WORLD and self.world not in (c.get("worlds") or []):
                return False
            if self.scenario and self.scenario not in (c.get("scenarios") or []):
                return False
            if self.tag and self.tag not in (c.get("tags") or []):
                return False
            if not q:
                return True
            hay = " ".join([c["name"], c.get("tagline") or "", *(c.get("tags") or [])]).lower()
            return all(word in hay for word in q.split())

        shown = [c for c in chars if match(c)]
        count = self.root.querySelector("#dc-count")
        if count:
            count.textContent = (f"{len(shown)} of {len(chars)}" if len(shown) != len(chars)
                                 else f"{len(chars)} cast member{'s' if len(chars) != 1 else ''}")
        grid.innerHTML = "".join(_card_html(c, names) for c in shown) or (
            '<div class="pt-empty" style="grid-column:1/-1">'
            '<div class="pt-empty-ico"><i class="mdi mdi-magnify"></i></div>'
            + ("Nobody in this world yet. Add cast from a profile's <b>Worlds and campaigns</b>, "
               "or from the world's editor." if self.world and self.world != NO_WORLD and not q and not self.tag
               else 'No one matches. Try another filter or search — or <a href="#/create">create someone</a>.')
            + '</div>')

    # --- events ----------------------------------------------------------------
    def _on_click(self, ev) -> None:
        quick = closest(ev, "[data-quick]")
        if quick:
            ev.stopPropagation()
            spawn(self._quick(attr(quick, "data-quick")), "quick chat")
            return
        world = closest(ev, "[data-world]")
        if world:
            self.world, self.scenario = attr(world, "data-world"), ""
            self._render_grid()
            return
        scenario = closest(ev, "[data-scenario]")
        if scenario:
            self.scenario = attr(scenario, "data-scenario")
            self._render_grid()
            return
        tag = closest(ev, "[data-tag]")
        if tag:
            self.tag = attr(tag, "data-tag")
            for el in self.root.querySelectorAll(".pt-pill"):
                el.classList.toggle("on", attr(el, "data-tag") == self.tag)
            self._render_grid()
            return
        act = closest(ev, "[data-act]")
        if act:
            which = attr(act, "data-act")
            if which == "browse":
                cast = self.root.querySelector("#dc-cast")
                if cast:
                    cast.scrollIntoView(js.JSON.parse('{"behavior":"smooth","block":"start"}'))
            elif which == "surprise":
                chars = (self.app.shell or {}).get("characters") or []
                if chars:
                    self.app.go(f"character/{random.choice(chars)['id']}")
            return
        card = closest(ev, "[data-open]")
        if card:
            self.app.go(f"character/{attr(card, 'data-open')}")

    def _on_key(self, ev) -> None:
        if ev.key in ("Enter", " "):
            card = closest(ev, "[data-open]")
            if card and ev.target == card:
                ev.preventDefault()
                self.app.go(f"character/{attr(card, 'data-open')}")

    async def _quick(self, card_id: str) -> None:
        c = next((c for c in (self.app.shell or {}).get("characters") or [] if c["id"] == card_id), None)
        if c and c.get("latest_chat"):
            self.app.go(f"chat/{c['latest_chat']}")
            return
        r = await Library().start_chat(card_id)
        if failed(r, "start a chat"):
            return
        await self.app.refresh()
        self.app.go(f"chat/{r['session_id']}")

    # --- profile ---------------------------------------------------------------
    def open_profile(self, card_id: str) -> None:
        if self.modal is not None and self.modal.card_id == card_id:
            return
        if self.modal is not None:
            self.modal.close()

        def closed() -> None:
            self.modal = None
            self.open_id = ""
            # Closing the profile returns the URL to plain Discover, so a reload does
            # not reopen it — unless the close was itself a navigation elsewhere (a
            # Start chat moves the hash to #/chat/… before this runs, so read the URL,
            # not the app's route, which still names the profile at that moment).
            if str(js.window.location.hash).startswith("#/character/"):
                self.app.go("discover")

        self.open_id = card_id
        self.modal = ProfileModal(self.app, card_id, on_close=closed)
