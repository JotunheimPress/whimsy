"""Play, the home page (CLEAR_START_PLAN.md S-2): `#/play`, and where an empty address goes.

With nothing to play yet it says what Whimsy is for and offers the ways to start; otherwise it is the story played
last, the other campaigns, and the latest chats. No cast cards: those are on People. What shows is decided in
ui/play_rows.py.
"""
from __future__ import annotations

from bff.campaigns import Campaigns
from ui.play_rows import chats, error, home, latest, others, talk
from ui.common import Listeners, ago, closest, esc, failed as told, spawn

FIRST = "Play a story as one of the people in it."
LEAD = ("You pick a world and who you are. You write what your character does, and Whimsy tells what happens and "
        "speaks for everyone else.")


def _way(title: str, text: str, button: str) -> str:
    return f'<section class="pt-way"><h2>{esc(title)}</h2><p>{esc(text)}</p>{button}</section>'


def _row(r: dict, go: str) -> str:
    when = f'<span class="pt-play-when">{esc(ago(r["when"]))}</span>' if r["when"] else ""
    return (f'<li class="pt-play-row"><span class="pt-play-txt"><b>{esc(r["name"])}</b><span>{esc(r["line"])}</span></span>'
            f'{when}<a class="pt-btn" href="{esc(r["href"])}" aria-label="{esc(go)}: {esc(r["name"])}">{esc(go)}</a></li>')


class PlayView:
    def __init__(self, app, arg: str = "") -> None:
        self.app = app
        self.root = None
        self.starting = False
        self.failed = ""                  # the page's data couldn't be read at all (offline, or signed out)
        self.listeners = Listeners()

    def mount(self, root) -> None:
        self.root = root
        self.listeners.on(root, "click", self._on_click)
        self.render()
        if self.app.shell:
            spawn(self.app.refresh(), "shell")        # a campaign's turns don't refresh it the way chats do

    def unmount(self) -> None:
        self.listeners.clear()
        self.root = None

    def on_shell(self, _data) -> None:
        self.failed = ""
        self.render()

    def on_shell_failed(self, error: str) -> None:
        self.failed = error
        self.render()

    def render(self) -> None:
        if self.root is None:
            return
        shell = self.app.shell or {}
        state = home(shell)
        if state == "error" or (state == "loading" and self.failed):
            html = self._error(error(shell) or self.failed)
        else:
            html = {"loading": self._loading, "first": self._first, "back": self._back}[state](shell)
        self.root.innerHTML = f'<div class="pt-page pt-play">{html}</div>'

    def _loading(self, _shell: dict) -> str:
        return '<div class="pt-skel-hero" role="status" aria-label="Loading"></div>'

    def _error(self, text: str) -> str:
        return ('<h1 class="pt-h1">Your stories couldn\'t be loaded</h1>'
                f'<p class="pt-lead">{esc(text)}</p>'
                '<button class="pt-btn primary" data-retry="1">Try again</button>')

    def _first(self, shell: dict) -> str:
        return (f'<h1 class="pt-h1 big">{esc(FIRST)}</h1><p class="pt-lead">{esc(LEAD)}</p><div class="pt-ways">'
                + _way("Play a ready-made story", "Lantern Harbor: a foggy harbour town where lanterns hold the memories of "
                       "the drowned. World, cast and opening are done.",
                       '<button class="pt-btn primary" data-ready="1">Play Lantern Harbor</button>')
                + _way("Build a world", "From a book, film or game you love, or your own idea. The AI asks one question "
                       "at a time and can answer for you.",
                       '<button class="pt-btn" data-build="1">Build a world</button>')
                + _way("Just talk to someone", "No world, no plot. Make or import one character and start a chat.",
                       f'<a class="pt-btn" href="{talk(shell)}">Start a chat</a>')
                + '</div><p class="pt-play-more">Have a file from someone? <a href="#/packs">Import a world, story or '
                  'character</a>. Began building one earlier? <a href="#/create-ai">Go on with it</a>.</p>')

    def _back(self, shell: dict) -> str:
        c = latest(shell)
        hero = "" if c is None else (
            '<section class="pt-play-hero">'
            + (f'<p class="pt-play-where">{esc(c["where"])}</p>' if c["where"] else "")
            + f'<h1 class="pt-h1">{esc(c["name"])}</h1><p>{esc(c["line"])}</p>'
            + (f'<p class="pt-play-last">{esc(c["preview"])}</p>' if c["preview"] else "")
            + f'<div class="pt-play-btns"><a class="pt-btn primary" href="#/campaign/{esc(c["id"])}">Continue</a>'
            + (f'<a class="pt-btn" href="{esc(c["again"])}">Play it again from the start</a>' if c["again"] else "")
            + '</div></section>')
        rows = others(shell)
        new = ('<a class="pt-btn" href="#/campaigns/start">New story</a>' if shell.get("worlds") else
               '<button class="pt-btn" data-build="1">Build a world</button>')
        title = "Your other campaigns" if hero and rows else "Your campaigns"
        none = ("Nothing else yet." if hero else "None yet. A campaign is a story you play in an era of a world.")
        recent = chats(shell)
        head = "h2" if hero else "h1"
        return (hero + f'<section><div class="pt-play-h"><{head}>{title}</{head}>{new}</div>'
                + (f'<ul class="pt-play-rows">{"".join(_row(r, r["go"]) for r in rows)}</ul>' if rows else
                   f'<p class="pt-play-more">{none}</p>')
                + '<p class="pt-play-more"><a href="#/campaigns">All campaigns</a></p></section>'
                + '<section><div class="pt-play-h"><h2>Recent chats</h2>'
                f'<a class="pt-btn" href="{talk(shell)}">Talk to someone</a></div>'
                + (f'<ul class="pt-play-rows">{"".join(_row(r, "Open") for r in recent)}</ul>' if recent else
                   '<p class="pt-play-more">None yet. A chat is just you and one of your cast.</p>')
                + '</section>')

    def _on_click(self, ev) -> None:
        if closest(ev, "[data-retry]"):
            spawn(self.app.refresh(), "shell")
        elif closest(ev, "[data-build]") and not self.starting:
            self.starting = True                      # a double click starts one interview
            spawn(self._build(), "build a world")
        elif closest(ev, "[data-ready]") and not self.starting:
            self.starting = True
            spawn(self._ready_made(closest(ev, "[data-ready]")), "play Lantern Harbor")

    async def _ready_made(self, button) -> None:
        button.disabled, button.textContent = True, "Getting it ready…"
        r = {}
        try:
            r = await Campaigns().play_ready_made()
        finally:
            self.starting = False
            if not r.get("ok"):
                button.disabled, button.textContent = False, "Play Lantern Harbor"
        if told(r, "start Lantern Harbor"):
            return
        spawn(self.app.refresh(), "shell")
        if self.root is not None:                     # still here: don't pull the player back from another page
            self.app.go(f"campaign/{r['id']}")

    async def _build(self) -> None:
        from ui.creator import start_ai
        try:
            await start_ai(self.app, "world", ask_title=False)
        finally:
            self.starting = False
