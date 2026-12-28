"""The guided setup (CLEAR_START_PLAN.md S-8): ``#/new-story``, then ``#/new-story/<id>/<step>``.

Five steps, one a screen: world, era, cast, you, beginning. Each says what it is with two examples, has its fields, and offers
the AI's help: ideas to pick from, writing what is empty, or reading a document. Everything can be typed instead. The words
and what is worked out are in ui/setup_text.py; the draft is the server's (services/creator_story.py).

**What is typed is saved as it is typed**, a moment after the last key and whenever a field is left, so a reload or a closed
page loses nothing. `dirty` holds the fields changed since the last save, and only those are sent: showing a value is not
changing it, and what the AI wrote stays marked as the AI's. The AI works on the server while the fields stay open; when it
is done the step is drawn again with the caret where it was. The draft is made with the first thing that needs it, so looking
at the page leaves nothing behind.
"""
from __future__ import annotations

import asyncio

import js
from pyodide.ffi import create_once_callable
from wapyt import message

from bff.creator import Creator
from ui.common import Listeners, attr, by_id, closest, esc, failed, spawn
from ui.play_as import only_one
from ui.setup_text import (CHECK, KEYS, KINDS, KNOWN, MISSING, NO_AI, OWN, STEPS, THEY_ARE, arrive, beside, explained, kind, line, missing,
                           names, needed, others, person, reachable, so_far, step, tag, title, value)

ACCEPT = ".txt,.md,.markdown,.json,.html,.htm,.docx,.pdf"
SAVE_MS = 900                         # after the last key


class SetupView:
    def __init__(self, app, arg: str = "") -> None:
        self.app = app
        self.iid, _, self.key = arg.partition("/")
        self.root = None
        self.iv: dict = {}
        self.dirty: dict = {}              # key -> the value as it is on the page, not saved yet
        self.saving = asyncio.Lock()
        self.timer = None
        self.busy = ""                     # what the AI is doing: "ideas", "fill", "read", "start", or ""
        self.task = None
        self.ideas: list = []
        self.said, self.wrong = "", False  # the line under the fields, and whether it is a problem
        self.folded: bool | None = None    # the explanation, once the player opened or closed it
        self.other_way = False             # "Another way" was picked, with nothing typed yet
        self.listeners = Listeners()

    # --- mount -----------------------------------------------------------------
    def mount(self, root) -> None:
        self.root = root
        for name, act in (("click", self._on_click), ("input", self._on_input), ("change", self._on_change),
                          ("keydown", self._on_key)):
            self.listeners.on(root, name, act)
        if self.iid:
            root.innerHTML = '<div class="pt-page"><div class="pt-skel-hero" role="status" aria-label="Loading"></div></div>'
            spawn(self._load(), "open the story")
        else:
            self.key = KEYS[0]
            self.render()

    def unmount(self) -> None:
        if self.dirty:
            spawn(self._save(), "save the story")      # what was typed last; read already, so the page can go
        if self.timer is not None:
            js.clearTimeout(self.timer)
        self.listeners.clear()
        self.root = None

    def on_shell(self, _data) -> None:
        if self.root is not None and by_id("ns-what") and self.folded is None:
            by_id("ns-what").open = explained(self.app.shell)
        if self.key == "you" and kind(self.iv) == "mine" and not self.busy:
            self.render()                              # the personas have arrived

    def on_status(self) -> None:
        self._show_help()

    async def _load(self) -> None:
        r = await Creator().get(self.iid)
        if self.root is None:
            return
        if not r.get("ok") or r["data"].get("kind") != "story":
            self.root.innerHTML = ('<div class="pt-page"><div class="pt-empty">'
                                   f'{esc(r.get("error") or "That is not a story being set up.")}'
                                   '<div><a class="pt-btn" href="#/play">Back to Play</a></div></div></div>')
            return
        self.iv = r["data"]
        self._at(arrive(self.iv, self.key), push=False)
        self.render()
        if self.iv.get("working"):                     # left while the AI was at it
            self.busy = "fill"
            self._show_help()
            await self._watch()

    def _at(self, key: str, push: bool = True) -> None:
        """This step's address, without the page being built again. Back in the browser goes a step back."""
        self.key = key
        if not self.iid:
            return
        arg = f"{self.iid}/{key}"
        self.app.route = ("new-story", arg)
        if str(js.window.location.hash) != f"#/new-story/{arg}":
            (js.history.pushState if push else js.history.replaceState)(None, "", f"#/new-story/{arg}")

    # --- drawing ---------------------------------------------------------------
    def render(self) -> None:
        if self.root is None:
            return
        if self.iv.get("status") == "imported":
            made = self.iv.get("imported") or {}
            self.root.innerHTML = (f'<div class="pt-page"><h1 class="pt-h1">{esc(title(self.iv))}</h1><p class="pt-lead">This story has '
                                   f'started.</p><a class="pt-btn primary" href="{esc(made.get("open") or "#/play")}">Play</a></div>')
            return
        s, caret = step(self.key), self._caret()
        open_ = explained(self.app.shell or {}) if self.folded is None else not self.folded
        back, nxt = beside(self.key, -1), beside(self.key, 1)
        self.root.innerHTML = (
            '<div class="pt-page pt-setup"><header class="pt-setup-top"><b id="ns-title"></b>'
            '<ol class="pt-setup-steps" id="ns-steps"></ol>'
            '<button class="pt-btn ghost" data-later="1">Save and finish later</button></header>'
            '<div class="pt-setup-body"><div class="pt-setup-main">'
            f'<div><h1 class="pt-h1" id="ns-q" tabindex="-1">{esc(s["question"])}</h1></div>'
            f'<details class="pt-setup-what" id="ns-what"{" open" if open_ else ""}><summary>What is this?</summary>'
            f'<p>{esc(s["about"])}</p><div class="pt-setup-eg">'
            f'<div><b>{OWN}</b><p>{esc(s["own"])}</p></div><div><b>{KNOWN}</b><p>{esc(s["known"])}</p></div></div></details>'
            f'<div class="pt-setup-fields">{getattr(self, "_" + self.key)()}</div>'
            '<div id="ns-help"></div>'
            '<div class="pt-play-btns">'
            + ('<button class="pt-btn" data-step="' + back + '">Back</button>' if back else "")
            + ('<button class="pt-btn primary" data-next="1">Next</button>' if nxt else
               '<button class="pt-btn primary" data-play="1" id="ns-play">Start playing</button>')
            + '</div></div><aside class="pt-setup-side" aria-label="Your story so far"><h2>Your story so far</h2><dl id="ns-sofar"></dl>'
            '<button class="pt-btn ghost small" data-drop="1" id="ns-drop">Delete this draft</button></aside></div></div>')
        self._show_side()
        self._show_help()
        self._put_caret(caret)

    def _show_side(self) -> None:
        """What follows from the draft around the fields, without touching them."""
        if self.root is None or not by_id("ns-sofar"):
            return
        by_id("ns-title").textContent = title(self.iv)
        by_id("ns-steps").innerHTML = "".join(
            f'<li><button class="pt-pill{" on" if s["key"] == self.key else ""}" data-step="{s["key"]}"'
            + (' aria-current="step"' if s["key"] == self.key else "")
            + ("" if self.iv and reachable(self.iv, s["key"]) or s["key"] == self.key else " disabled")
            + f'>{i}. {esc(s["tab"])}</button></li>' for i, s in enumerate(STEPS, 1))
        by_id("ns-sofar").innerHTML = "".join(
            f'<dt>{esc(k)}</dt><dd{"" if v else " class=none"}>{esc(v or MISSING)}</dd>' for k, v in so_far(self.iv))
        by_id("ns-drop").hidden = not self.iid
        for el in self.root.querySelectorAll("[data-tag]"):
            el.textContent = tag(self.iv, attr(el, "data-tag"))
        notes = by_id("ns-notes")
        if notes:
            notes.innerHTML = "".join(f"<li>{esc(n)}</li>" for n in self.iv.get("notes") or [])

    def _show_help(self) -> None:
        """The help buttons, the ideas, and the line that says how it went."""
        box = by_id("ns-help")
        if self.root is None or not box:
            return
        nothing = self.key == "you" and (kind(self.iv) == "mine" or (kind(self.iv) == "cast" and not value(self.iv, "you_name")))
        off = self.app.ai_up is False
        disabled = " disabled" if off or self.busy or nothing else ""

        def button(act: str, label: str) -> str:
            return f'<button class="pt-btn" data-ai="{act}"{disabled}>{"Thinking…" if self.busy == act else label}</button>'
        said = self.said or (NO_AI if off else "")
        box.innerHTML = (
            '<div class="pt-setup-help" role="group" aria-label="Help from the AI"><b>Need a hand?</b>'
            + button("ideas", "Suggest ideas") + button("fill", "Write it for me")
            + f'<label class="pt-btn{" disabled" if disabled else ""}" title="Text, Markdown, JSON, HTML, Word or PDF">'
            f'{"Reading…" if self.busy == "read" else "Add a document"}'
            f'<input type="file" id="ns-file" accept="{ACCEPT}" class="pt-setup-file"{disabled}></label>'
            + ('<button class="pt-btn ghost" data-stop="1">Stop</button>' if self.busy in ("ideas", "fill", "read") else "")
            + f'</div><p id="ns-say" role="status" class="pt-setup-say{" wrong" if self.wrong else ""}">{esc(said)}</p>'
            + ('<div class="pt-setup-ideas" role="group" aria-label="Ideas">' + "".join(
                f'<button data-idea="{i}">{esc(x["label"])}</button>' for i, x in enumerate(self.ideas)) + '</div>' if self.ideas else ""))
        play = by_id("ns-play")
        if play:
            play.disabled = bool(self.busy)
            play.textContent = "Getting it ready…" if self.busy == "start" else "Start playing"

    def _say(self, text: str = "", wrong: bool = False) -> None:
        self.said, self.wrong = text, wrong
        self._show_help()

    # --- the fields of each step -------------------------------------------------
    def _now(self, key: str):
        """The value to show: typed and not saved yet, else the draft's."""
        return self.dirty[key] if key in self.dirty else value(self.iv, key)

    def _text(self, key: str, label: str, hint: str = "", cap: int = 120, rows: int = 0, star: bool = False, small: str = "") -> str:
        v = self._now(key)
        v = "\n".join(v) if isinstance(v, list) else (v or "")
        head = (f'<span>{esc(label)}{" *" if star else ""} <em class="pt-tag" data-tag="{key}"></em></span>')
        at = f'id="ns-{key}" data-f="{key}" placeholder="{esc(hint)}"' + (' aria-required="true"' if star else "")
        box = (f'<textarea {at} rows="{rows}" maxlength="{cap}">{esc(v)}</textarea>' if rows else
               f'<input type="text" {at} maxlength="{cap}" value="{esc(v)}">')
        return f'<label class="pt-field">{head}{box}' + (f'<small>{esc(small)}</small>' if small else "") + '</label>'

    def _world(self) -> str:
        known = self._now("known_work") == "yes"
        have = ('<p class="pt-play-more">Another story in a world you have? <a href="#/campaigns/start">Start it there</a>.</p>'
                if (self.app.shell or {}).get("worlds") and not self.iid else "")
        return (have + self._text("world_name", "Name", "A book, film, game, or your own idea", star=True)
                + f'<label class="pt-check"><input type="checkbox" id="ns-known_work" data-known="1"{" checked" if known else ""}>'
                'It is from a book, film, show or game</label>'
                + f'<p class="pt-play-more" id="ns-check"{"" if known else " hidden"}>{CHECK}</p>'
                + self._text("world_about", "What is it like?", "What makes it different, and what is possible there", 800, 4, star=True)
                + self._text("world_rules", "What always holds there", "Lanterns keep the memories of the drowned", 2400, 3,
                             small="One a line. True in every era of this world."))

    def _era(self) -> str:
        return (self._text("era_name", "Name", "Where the books start", star=True)
                + self._text("era_about", "What is going on then?", "Who holds power, what has just happened, what people fear", 800, 5, star=True))

    def _cast(self) -> str:
        rows = [person(x) for x in self._now("cast") or []] or [("", "")]
        return ('<div class="pt-setup-people" id="ns-people">' + "".join(self._person(i, *r) for i, r in enumerate(rows))
                + '</div><div class="pt-btnrow"><button class="pt-btn" data-add="1">Add someone</button>'
                '<em class="pt-tag" data-tag="cast"></em></div>')

    def _person(self, i: int, name: str, about: str) -> str:
        return (f'<div class="pt-setup-person" data-p="1"><label class="pt-field"><span>Name</span><input type="text" id="ns-p{i}-name" '
                f'maxlength="80" value="{esc(name)}" placeholder="Mara Vell"></label>'
                f'<label class="pt-field"><span>Who are they?</span><input type="text" id="ns-p{i}-about" maxlength="210" value="{esc(about)}" '
                'placeholder="The lamplighter. Dry, patient, fiercely private"></label>'
                f'<button class="pt-ibtn" data-out="1" aria-label="Take out {esc(name or "this person")}"><i class="mdi mdi-close"></i></button></div>')

    def _you(self) -> str:
        now = self._now("you_kind") or "new"
        cards = "".join(f'<button class="pt-setup-kind" data-kind="{k}" aria-pressed="{"true" if k == now else "false"}"><b>{esc(t)}</b>'
                        f'<span>{esc(d)}</span></button>' for k, t, d in KINDS)
        return f'<div class="pt-setup-kinds" role="group" aria-label="Who you play">{cards}</div>' + {
            "new": self._someone_new, "cast": self._from_cast, "mine": self._mine}[now]()

    def _they_are(self) -> str:
        now = self._now("you_pronouns") or ""
        listed = [p for p, _ in THEY_ARE if p]
        other = self.other_way or bool(now and now not in listed)
        chips = "".join(self._chip("they", p or "other", label, (other if not p else p == now and not other)) for p, label in THEY_ARE)
        return ('<div class="pt-field"><span>They are <em class="pt-tag" data-tag="you_pronouns"></em></span>'
                f'<div class="pt-chips" role="group" aria-label="They are">{chips}</div></div>'
                + (self._text("you_pronouns", "Pronouns", "they/them", 40) if other else ""))

    def _chip(self, what: str, val: str, label: str, on: bool) -> str:
        return f'<button class="pt-pill{" on" if on else ""}" data-{what}="{esc(val)}" aria-pressed="{"true" if on else "false"}">{esc(label)}</button>'

    def _someone_new(self) -> str:
        return (self._text("you_name", "Name", "Wren Hale", star=True) + self._they_are()
                + self._text("you_role", "Who are they here?", "A cartographer, a nurse at the hospital, a lost cousin")
                + self._text("you_about", "About them", "Where they come from, what they are like, what they know as the story opens", 1200, 5))

    def _from_cast(self) -> str:
        cast, you = names(self.iv), self._now("you_name") or ""
        if not cast:
            return '<p class="pt-play-more">Nobody is in the cast yet. Go back a step and add who you want to play.</p>'
        chips = "".join(self._chip("as", n, n, n.lower() == you.lower()) for n in cast)
        who = next((n for n in cast if n.lower() == you.lower()), "")
        return (f'<div class="pt-chips" role="group" aria-label="Play as">{chips}</div>'
                + ((f'<p class="pt-play-more">{esc(only_one(who, self._now("you_pronouns") or ""))}</p>' + self._they_are()
                    + self._text("you_about", f"What does {who} know when the story opens?",
                                 "Only what they know on that first day. Nothing that comes later", 1200, 5)) if who else
                   '<p class="pt-play-more">Who do you want to be?</p>'))

    def _mine(self) -> str:
        mine = (self.app.shell or {}).get("personas") or []
        if not mine:
            return '<p class="pt-play-more">You have no personas yet. The one you make here is kept for other stories.</p>'
        now = self._now("you_id") or ""
        return ('<div class="pt-chips" role="group" aria-label="Your personas">'
                + "".join(self._chip("mine", p["id"], p["name"], p["id"] == now) for p in mine) + '</div>')

    def _beginning(self) -> str:
        here = [str(n).lower() for n in self._now("present") or []]
        boxes = "".join(f'<label class="pt-check"><input type="checkbox" data-here="{esc(n)}"{" checked" if n.lower() in here else ""}>{esc(n)}</label>'
                        for n in others(self.iv))
        return (self._text("opening", "The opening", "You step off the last ferry into the fog, hired to map the bay.", 1200, 5, star=True,
                           small="What you see and what is happening, as the narrator tells it. What you do next is yours.")
                + self._text("start_place", "Where are you?", "The pier")
                + (f'<div class="pt-field"><span>Who is there with you? <em class="pt-tag" data-tag="present"></em></span>'
                   f'<div class="pt-btnrow">{boxes}</div></div>' if boxes else "")
                + self._text("want", "What do you want?", "To find out who I am", 300)
                + self._text("campaign_name", "A name for this campaign", "Arrival", small="Left empty, it is called after the era.")
                + '<ul class="pt-setup-notes" id="ns-notes"></ul>')

    # --- the caret, kept when the step is drawn again ------------------------------
    def _caret(self) -> tuple:
        el = js.document.activeElement
        if not el or not str(el.id or "").startswith("ns-") or el.id == "ns-q":
            return ()
        try:
            return (str(el.id), el.selectionStart, el.selectionEnd)
        except Exception:  # noqa: BLE001 - a checkbox has none
            return (str(el.id), None, None)

    def _put_caret(self, caret: tuple) -> None:
        el = by_id(caret[0]) if caret else None
        if not el:
            return
        el.focus()
        if isinstance(caret[1], int) and hasattr(el, "setSelectionRange"):
            el.setSelectionRange(caret[1], caret[2])

    # --- saving ------------------------------------------------------------------
    async def _ready(self) -> bool:
        """There is a draft to save to; made the first time."""
        if self.iid:
            return True
        r = await Creator().start("story")
        if failed(r, "start a story"):
            return False
        self.iid, self.iv = r["data"]["id"], r["data"]
        if self.root is not None:
            self._at(self.key, push=False)
        spawn(self.app.refresh(), "shell")                    # Play lists it
        return True

    async def _save(self) -> bool:
        """Everything typed and not saved. One save at a time, so an older answer never replaces a newer one."""
        async with self.saving:
            if not await self._ready():
                return False
            while self.dirty:
                key = next((k for k in ("you_kind", "you_id") if k in self.dirty), next(iter(self.dirty)))
                val = self.dirty[key]
                try:
                    r = await Creator().edit(self.iid, key, val)
                except Exception:  # noqa: BLE001 - offline: it stays here, for the next try
                    r = {"ok": False, "error": "Whimsy's server didn't answer. What you typed is still here."}
                if not r.get("ok"):
                    if r.get("signed_out"):
                        failed(r, "save")
                    self._say(r.get("error") or "That couldn't be saved.", wrong=True)
                    return False
                self.iv = r["data"]
                if self.dirty.get(key) == val:                # not typed on meanwhile
                    self.dirty.pop(key, None)
            self._show_side()
            return True

    def _set(self, key: str, val, now: bool = False) -> None:
        self.dirty[key] = val
        if self.timer is not None:
            js.clearTimeout(self.timer)
            self.timer = None
        if now:
            spawn(self._save(), "save the story")
        else:
            self.timer = js.setTimeout(create_once_callable(lambda *_: spawn(self._save(), "save the story")), SAVE_MS)

    async def _choose(self, **values) -> None:
        """A choice that changes which fields there are: saved, then the step drawn again."""
        if not await self._save():                     # what was typed is about the one chosen until now
            return
        self.dirty.update(values)
        self.ideas = []
        if await self._save():
            self.said, self.wrong = "", False
            self.render()

    def _read_people(self) -> list:
        return [x for x in (line(*(str(i.value) for i in row.querySelectorAll("input")))
                            for row in self.root.querySelectorAll("[data-p]")) if x]

    # --- going on ----------------------------------------------------------------
    async def _go(self, key: str, check: bool = False) -> None:
        if not await self._save() or self.root is None:
            return
        lacks = missing(self.iv, self.key) if check else []
        if lacks:
            self._say(needed(self.iv, lacks[0]), wrong=True)
            if by_id(f"ns-{lacks[0]}"):
                by_id(f"ns-{lacks[0]}").focus()
            return
        self.ideas, self.said, self.wrong, self.other_way = [], "", False, False
        self._at(key)
        self.render()
        by_id("pt-view").scrollTop = 0
        by_id("ns-q").focus()

    async def _later(self) -> None:
        if not self.dirty or await self._save():
            self.app.go("play")
            await self.app.refresh()

    async def _drop(self) -> None:
        if not await message.confirm("What you wrote for this story is deleted. Nothing has been made from it yet.",
                                     title="Delete this draft", ok_text="Delete", danger=True):
            return
        self.dirty = {}
        r = await Creator().delete(self.iid)
        if failed(r, "delete it"):
            return
        self.app.go("play")
        await self.app.refresh()

    async def _play(self) -> None:
        if self.busy:
            return
        self.busy = "start"
        self._say()
        r: dict = {}
        try:
            if not await self._save():
                return
            lacks = next((k for k in KEYS if missing(self.iv, k)), "")
            if lacks:
                self.busy = ""
                if lacks != self.key:
                    await self._go(lacks)
                self._say(needed(self.iv, missing(self.iv, lacks)[0]), wrong=True)
                return
            r = await Creator().do_import(self.iid)
            if not r.get("ok"):
                self._say(r.get("error") or "That didn't work. Try again.", wrong=True)
        except Exception:  # noqa: BLE001 - the server didn't answer; another press goes on from what was made
            self._say("Whimsy's server didn't answer. Try again: nothing is made twice.", wrong=True)
        finally:
            self.busy = ""
            self._show_help()
        if r.get("ok"):
            self.iv = r["data"]
            spawn(self.app.refresh(), "shell")
            if self.root is not None:
                js.window.location.hash = self.iv["imported"]["open"]

    # --- the AI's help -------------------------------------------------------------
    async def _help(self, what: str, work) -> None:
        """One piece of help at a time; the fields stay open meanwhile."""
        if self.busy:
            return
        self.busy, self.ideas = what, []
        self._say()
        try:
            if await self._save():
                await work()
        except asyncio.CancelledError:
            self.said, self.wrong = "Stopped. What you typed is still here.", False
        except Exception:  # noqa: BLE001 - the server didn't answer
            self.said, self.wrong = "Whimsy's server didn't answer. Try again.", True
        finally:
            self.busy = ""
        await self._again()

    async def _again(self) -> None:
        """Draw the step with what the AI wrote, after saving what was typed meanwhile: that is the player's."""
        if self.dirty and self.root is not None:
            said = self.said, self.wrong
            await self._save()
            self.said, self.wrong = said
        self.render()

    async def _suggest(self) -> None:
        r = await Creator().suggest(self.iid, self.key)
        if r.get("ok"):
            self.ideas, self.said, self.wrong = r["data"]["ideas"], "Pick one to use it. You can change it after.", False
        else:
            self.said, self.wrong = r.get("error") or "That didn't work. Try again.", True

    async def _use(self, i: int) -> None:
        if self.busy or i >= len(self.ideas) or not await self._save():
            return
        r = await Creator().use(self.iid, self.key, self.ideas[i]["set"])
        if failed(r, "use that"):
            return
        self.iv = r["data"]
        self._say("Used. What you had typed yourself was left as it was.")
        await self._again()

    async def _stream(self, stream, done: str = "") -> None:
        """A step the server does on its own: its progress, then the draft. A cut stream is not a stopped step."""
        ended = False
        try:
            async for ev in stream:
                if not isinstance(ev, dict):
                    continue
                if ev.get("error"):
                    self.said, self.wrong, ended = str(ev["error"]), True, True
                elif ev.get("done"):
                    self.iv, ended = ev["interview"], True
                    self.said, self.wrong = done or self.iv["turns"][-1]["text"], False
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - cut off; see below
            pass
        finally:
            try:
                await stream.aclose()
            except Exception:  # noqa: BLE001
                pass
        if not ended:
            await self._watch()

    async def _watch(self) -> None:
        """The AI is still at it on the server: look every few seconds until it isn't."""
        try:
            while self.root is not None:
                r = await Creator().get(self.iid)
                if not r.get("ok"):
                    self.said, self.wrong = r.get("error") or "That didn't work. Try again.", True
                    return
                if not r["data"].get("working"):
                    self.iv = r["data"]
                    return
                await asyncio.sleep(3)
        finally:
            if self.busy:
                self.busy = ""
                await self._again()

    async def _stop(self) -> None:
        if self.task is not None and not self.task.done():
            self.task.cancel()
        await Creator().stop(self.iid)

    def _read_file(self, file) -> None:
        name, reader = str(file.name), js.FileReader.new()

        def loaded(*_):
            url = str(reader.result)
            data = url.split(",", 1)[1] if "," in url else ""
            self.task = asyncio.ensure_future(self._help("read", lambda: self._stream(
                Creator().add_source(self.iid, name, data, self.key))))
        reader.addEventListener("load", create_once_callable(loaded))
        reader.readAsDataURL(file)

    # --- events ----------------------------------------------------------------
    def _on_input(self, ev) -> None:
        el = ev.target
        key = attr(el, "data-f")
        if key:
            text = str(el.value)
            self._set(key, [x.strip() for x in text.splitlines() if x.strip()] if key == "world_rules" else text)
        elif closest(ev, "[data-p]"):
            self._set("cast", self._read_people())

    def _on_change(self, ev) -> None:
        el = ev.target
        if attr(el, "id") == "ns-file":
            if el.files.length and not self.busy:
                self._read_file(el.files.item(0))
            el.value = ""
        elif attr(el, "data-known"):
            by_id("ns-check").hidden = not el.checked
            self._set("known_work", "yes" if el.checked else "no", now=True)
        elif attr(el, "data-here"):
            self._set("present", [attr(x, "data-here") for x in self.root.querySelectorAll("[data-here]") if x.checked], now=True)
        elif self.dirty:                                   # left a field: no waiting
            self._set(*next(iter(self.dirty.items())), now=True)

    def _on_key(self, ev) -> None:
        if ev.key == "Enter" and not ev.isComposing and attr(ev.target, "type") == "text" and beside(self.key, 1):
            ev.preventDefault()
            if closest(ev, "[data-p]"):
                self._add_person()
            else:
                spawn(self._go(beside(self.key, 1), check=True), "next")

    def _add_person(self) -> None:
        box = by_id("ns-people")
        n = int(js.Date.now())                             # an id of its own: rows come and go
        box.insertAdjacentHTML("beforeend", self._person(n, "", ""))
        by_id(f"ns-p{n}-name").focus()

    def _on_click(self, ev) -> None:
        def hit(name: str) -> str:
            el = closest(ev, f"[data-{name}]")
            return attr(el, f"data-{name}") if el and not el.disabled else ""
        if hit("next"):
            spawn(self._go(beside(self.key, 1), check=True), "next")
        elif hit("step") and hit("step") != self.key:
            spawn(self._go(hit("step")), "another step")
        elif hit("play"):
            spawn(self._play(), "start playing")
        elif hit("later"):
            spawn(self._later(), "save and leave")
        elif hit("drop"):
            spawn(self._drop(), "delete the draft")
        elif hit("stop"):
            spawn(self._stop(), "stop")
        elif hit("ai") == "ideas":
            self.task = asyncio.ensure_future(self._help("ideas", self._suggest))
        elif hit("ai") == "fill":
            self.task = asyncio.ensure_future(self._help("fill", lambda: self._stream(
                Creator().fill(self.iid, self.key), "Written. Change anything you like.")))
        elif hit("idea"):
            spawn(self._use(int(hit("idea"))), "use an idea")
        elif hit("kind"):
            self.other_way = False
            spawn(self._choose(you_kind=hit("kind")), "who you play")
        elif hit("as"):
            self.other_way = False
            spawn(self._choose(you_name=hit("as")), "who you play")
        elif hit("mine"):
            name = next((p["name"] for p in (self.app.shell or {}).get("personas") or [] if p["id"] == hit("mine")), "")
            spawn(self._choose(you_id=hit("mine"), you_name=name), "who you play")
        elif hit("they"):
            self.other_way = hit("they") == "other"
            spawn(self._choose(you_pronouns="" if self.other_way else hit("they")), "their pronouns")
        elif hit("add"):
            self._add_person()
        elif hit("out"):
            closest(ev, "[data-p]").remove()
            self._set("cast", self._read_people(), now=True)
        elif closest(ev, "#ns-what summary"):
            self.folded = bool(by_id("ns-what").open)       # it is about to change
