"""One RPG campaign (RPG_PLAN.md phase 6): the story, and a side panel for the cast, the
scene, saves and a debug view.

The story is the campaign's events as the player may see them (narrative_engine's player view):
your actions, and the narrator's turns split by speaker tag into named bubbles. With a core
AI in the scene (phase 9a), Send goes to them; Narrate moves the world on, and "<name>
responds" lets them take a turn without you. A turn
streams through ``Campaigns().turn``; Stop cancels it, and a stopped turn is not stored.
After every turn the page reloads the campaign: the server's copy is the truth (cast,
presence, changes the turn made, suggestions).

Side panel tabs:
* **Cast**: the character circles (Core / Side / Associates / Ephemeral), each with
  presence, how they stand with you, and a menu. A search box (name, aliases, profile,
  notes, how they stand with you) and filters by circle and by presence narrow the list
  (``ui.cast_filter``); they survive the reload after each turn. The menu: bring in, send away, promote, demote,
  make core AI for this scene (phase 9a), pin, archive, link or make a card, rename,
  campaign notes, merge. Promotion suggestions sit on
  top with Promote / Dismiss.
* **Scene**: change place, time and who is here; what you know (facts you've found
  out); the story so far.
* **Scenario**: the scenario the campaign started from (narrative_engine's kept copy, or the scenario as it
  is now for a campaign from before), whether it changed since, its AI-only setup on request, and Start
  another campaign from it with the same character (``ui.scenario_tab``, CAMPAIGN_SCENARIO_PLAN.md).
* **Story**: what the storyteller has told so far, and the switch for it (``ui.story_tab``,
  STORY_CIRCLE_PLAN.md). What it plans is never sent here, nor to Debug.
* **Saves**: pin this point, go back to an earlier one, or branch a new campaign from it.
* **Debug**: the next turn's prompt by layer, the lore it retrieves with who knows it, and
  the last turn's raw reply with the changes accepted and rejected. Narrator-only text is
  in it; it is the owner's tool.
"""
from __future__ import annotations

import asyncio

import js

from wapyt import ContextMenu, ContextMenuConfig, MenuItem, message

from bff.campaigns import Campaigns

SUGGEST_KEY = "whimsy.campaign.suggest."     # + campaign id: Suggestions after each turn, kept in the browser (D-26)


TO_KEY = "whimsy.campaign.to."               # + campaign id: who your turns are to (TURN_TO_PLAN.md D-2)
TO_ALL = "all"
# narrative_engine's reasons a picked character can't answer: the pick goes back to Auto (D-6)
TO_REFUSED = ("isn't in the scene", "held for the GM", "no template to write from", "has that id")


def _to_stored(cid: str) -> str:
    try:
        return str(js.window.localStorage.getItem(TO_KEY + cid) or "")
    except Exception:  # noqa: BLE001 - private windows can refuse storage
        return ""


def _set_to(cid: str, to: str) -> None:
    try:
        if to:
            js.window.localStorage.setItem(TO_KEY + cid, to)
        else:
            js.window.localStorage.removeItem(TO_KEY + cid)
    except Exception:  # noqa: BLE001
        pass


def _suggest_on(cid: str) -> bool:
    try:
        return js.window.localStorage.getItem(SUGGEST_KEY + cid) == "1"
    except Exception:  # noqa: BLE001 - private windows can refuse storage
        return False


def _set_suggest(cid: str, on: bool) -> None:
    try:
        if on:
            js.window.localStorage.setItem(SUGGEST_KEY + cid, "1")
        else:
            js.window.localStorage.removeItem(SUGGEST_KEY + cid)
    except Exception:  # noqa: BLE001
        pass
from ui.cast_filter import PRESENCE_FILTERS, TIER_FILTERS, is_filtered, select
from ui.chat import md
from ui.shared_secrets import answering, known_html, let_in_html
from ui.timeline import day_name
from ui.common import (Listeners, Modal, attr, avatar_html, by_id, closest, download_json, esc, failed,
                       persona_url, portrait_url, spawn, toast)

TABS = [("cast", "Cast", "mdi-account-group-outline"), ("scene", "Scene", "mdi-map-marker-outline"),
        ("scenario", "Campaign", "mdi-book-open-page-variant-outline"),
        ("story", "Story", "mdi-map-marker-path"), ("timeline", "Timeline", "mdi-calendar-clock-outline"),
        ("saves", "Saves", "mdi-content-save-outline"), ("debug", "Debug", "mdi-bug-outline")]
TIERS = [("core", "Core"), ("side", "Side characters"), ("associate", "Associates"), ("ephemeral", "Met in passing")]
PRESENCE = {"present": "here", "nearby": "nearby", "absent": "away"}
TIER_NAMES = {"side": "side character", "associate": "associate", "ephemeral": "met in passing", "core": "core"}


class CampaignView:
    def __init__(self, app, arg: str = "") -> None:
        self.app = app
        self.cid = arg
        self.root = None
        self.data: dict = {}
        self.tab = "cast"
        self.cast_q = ""                      # the Cast tab's search and filters
        self.cast_tier = ""
        self.cast_presence = ""
        self.to = None                        # who your turns are to; None until read from the browser
        self.streaming = False
        self.turn_seq = 0                  # bumped per finished turn: a late update can tell
        self.task = None
        self.debug: dict = {}
        self.scen: dict = {}                  # the Scenario tab's answer (CAMPAIGN_SCENARIO_PLAN.md S-2)
        self.scen_secrets = False
        self.scen_req = 0                     # the latest request: an older answer is dropped
        self.scen_loading = False
        self.told: dict = {}                  # the Story tab's answer (STORY_CIRCLE_PLAN.md S-2)
        self.told_req = 0
        self.times: dict = {}                 # the Timeline tab's answer (WORLD_ERAS_PLAN.md S-4)
        self.times_req = 0
        self.listeners = Listeners()
        self.menu = ContextMenu(ContextMenuConfig(items=[MenuItem(id="x", label="…")]))
        self.menu.on_select(self._on_menu)
        self._menu_member = ""

    # --- lifecycle -----------------------------------------------------------------
    def mount(self, root) -> None:
        self.root = root
        root.innerHTML = '<div class="pt-chat-loading"><span class="pt-spin"></span></div>'
        self.listeners.on(root, "click", self._on_click)
        self.listeners.on(root, "change", self._on_change)
        self.listeners.on(root, "input", self._on_input)
        spawn(self.load(), "open story")

    def unmount(self) -> None:
        self.listeners.clear()
        self.menu.destroy()
        self.root = None

    async def load(self, keep_input: bool = True) -> None:
        r = await Campaigns().open(self.cid)
        if self.root is None:
            return
        if not isinstance(r, dict) or not r.get("ok"):
            if isinstance(r, dict) and r.get("signed_out"):
                failed(r, "open the story")
                return
            self.root.innerHTML = (
                '<div class="pt-page"><div class="pt-empty"><div class="pt-empty-ico">'
                '<i class="mdi mdi-sword-cross"></i></div>'
                f'{esc((r or {}).get("error") or "Could not open that story.")}'
                '<div><a class="pt-btn" href="#/campaigns">Back to campaigns</a></div></div></div>')
            return
        typed = str(by_id("cg-input").value) if (keep_input and by_id("cg-input")) else ""
        first = not self.data
        r["options"] = {**(r.get("options") or {}), "suggest_actions": _suggest_on(self.cid)}
        self.data = r
        if first or not by_id("cg-msgs"):
            self.render()
        else:
            self._render_header()
            self._render_story()
            self._render_side()
            self._render_drift()
        if typed and by_id("cg-input"):
            by_id("cg-input").value = typed

    # --- layout ----------------------------------------------------------------------
    def render(self) -> None:
        tabs = "".join(f'<button class="pt-ctab" data-tab="{t}"><i class="mdi {i}"></i>{esc(label)}</button>'
                       for t, label, i in TABS if t != "story" or "story" in (self.data.get("options") or {}))
        self.root.innerHTML = (
            '<div class="pt-chat has-side">'
            '<div class="pt-chatwrap">'
            '<header class="pt-chead">'
            '<button class="pt-ibtn pt-chead-burger" data-burger="1" title="Menu"><i class="mdi mdi-menu"></i></button>'
            '<a class="pt-ibtn" href="#/campaigns" title="All campaigns"><i class="mdi mdi-arrow-left"></i></a>'
            '<span class="pt-chead-who"><span class="pt-chead-txt"><b id="cg-name"></b>'
            '<span class="pt-chead-sub" id="cg-sub"></span></span></span>'
            '<button class="pt-ibtn pt-cside-toggle" data-side="1" title="Cast and scene"><i class="mdi mdi-account-group-outline"></i></button>'
            '</header>'
            '<div class="pt-msgs" id="cg-msgs"></div>'
            '<div class="pt-inputbar">'
            '<div class="pt-drift" id="cg-drift" role="status" hidden></div>'
            '<div class="pt-rpbar" id="cg-rpbar">'
            '<label class="pt-rpchk pt-rpto" title="Who your next turns are to. Auto: whoever you name. '
            'It stays until you change it.">To<select id="cg-to"></select></label>'
            '<button class="pt-rpbtn" data-rp="core" id="cg-rp-core" hidden title="The core AI takes the next turn '
            'without you saying anything. Type in the box first to say how it should go.">'
            '<i class="mdi mdi-play"></i><span id="cg-rp-core-label"></span></button>'
            '<button class="pt-rpbtn" data-rp="draft" title="Write your next move into the box, in your character\'s '
            'writing style, for you to edit before sending. Type a few words first to steer it.">'
            '<i class="mdi mdi-pencil-outline"></i>Write for me</button>'
            '<label class="pt-rpchk" title="How long each turn is. Default: the narrator\'s two to four paragraphs.">'
            '<select id="cg-rp-length"><option value="">Default length</option><option value="short">Short</option>'
            '<option value="paragraph">~120 words</option><option value="two">~220 words</option>'
            '<option value="passage">~400 words</option></select></label>'
            '<label class="pt-rpchk pt-rpchk-more" title="After each turn, suggest a few things you could do next. '
            'Click one to put it in the box. One extra model call per turn.">'
            '<input type="checkbox" id="cg-rp-suggest">Suggestions</label>'
            '<label class="pt-rpchk pt-rpchk-more" title="Check each turn and remove any sentence that speaks, acts '
            'or decides for your character. One extra model call when your character is mentioned.">'
            '<input type="checkbox" id="cg-rp-guard">Guard my character</label>'
            '</div>'
            '<div class="pt-beats"><span class="pt-beats-label">Narrator:</span>'
            '<button class="pt-rpbtn" data-rp="narrate" title="The narrator moves the world on: what happens, '
            'what the others do. Type in the box first to say what; your note guides it and is not your action.">'
            '<i class="mdi mdi-feather"></i>Narrate</button>'
            '<span class="pt-beats-list" id="cg-beats"></span></div>'
            '<div class="pt-sugs" id="cg-sugs" hidden></div>'
            '<div class="pt-inrow">'
            '<textarea id="cg-input" rows="1" placeholder="What do you do or say?" aria-label="Your action"></textarea>'
            '<button class="pt-send" id="cg-send" title="Send"><i class="mdi mdi-send"></i></button></div>'
            '<div class="pt-hint">Enter sends · Shift+Enter for a new line · end with <code>(( a note ))</code> '
            'to steer this turn out of character</div></div></div>'
            f'<aside class="pt-cside" id="cg-side"><nav class="pt-ctabs">{tabs}</nav>'
            '<div class="pt-cside-body" id="cg-side-body"></div></aside></div>')
        inp = by_id("cg-input")
        self.listeners.on(inp, "keydown", self._on_key)
        self.listeners.on(inp, "input", lambda _e: (self._grow(), self._sync_retake()))
        self._render_header()
        self._render_story()
        self._render_side()
        self._render_drift()
        inp.focus()

    # --- the story and the scene disagree (SCENE_SYNC_PLAN.md S-4) --------------------
    def _render_drift(self) -> None:
        bar = by_id("cg-drift")
        if bar is None:
            return
        d = (self.data or {}).get("drift")
        if not d:
            bar.hidden = True
            bar.innerHTML = ""
            return
        st = self.data["state"]
        now = ", ".join(x for x in (st.get("location"), st.get("date")) if x) or "where it was"
        target = ", ".join(x for x in (d.get("place"), d.get("time")) if x)
        if d.get("kind") == "missed":
            text = (f"This turn should have moved the scene{' to ' + target if target else ' on'}, "
                    f"but it's still {now}.")
            buttons = ('<button class="pt-btn small primary" data-drift="fix">'
                       '<i class="mdi mdi-map-marker-right-outline"></i>Fix the scene</button>')
        else:
            text = f"The narration moved on to {target}, but you didn't, so the scene is still {now}."
            buttons = ('<button class="pt-btn small primary" data-drift="accept"><i class="mdi mdi-check"></i>Accept</button>'
                       '<button class="pt-btn small" data-drift="retake"><i class="mdi mdi-refresh"></i>Another take</button>')
        bar.innerHTML = (f'<i class="mdi mdi-map-marker-alert-outline"></i><span class="pt-drift-txt">{esc(text)}</span>'
                         + buttons + '<button class="pt-btn small" data-drift="dismiss">Dismiss</button>')
        bar.hidden = False

    def _fix_scene(self) -> None:
        """Open Start a new scene with the warning's place and time filled in."""
        d = (self.data or {}).get("drift") or {}
        self.tab = "scene"
        self._render_side()
        by_id("cg-side").classList.add("open")
        if d.get("place") and by_id("cg-place"):
            by_id("cg-place").value = d["place"]
        if d.get("time") and by_id("cg-date"):
            by_id("cg-date").value = d["time"]
        if by_id("cg-place"):
            by_id("cg-place").focus()

    async def _settle(self, action: str) -> None:
        r = await Campaigns().drift(self.cid, action)
        if failed(r, "update the scene"):
            return
        if action == "accept":
            toast("The scene is now " + ", ".join(x for x in (r.get("location"), r.get("date")) if x) + ".", "success")
        await self.load()

    def _core(self) -> dict:
        """The scene's core AI (phase 9a), or {}."""
        return next((m for m in (self.data["state"].get("cast") or {}).values()
                     if m.get("role") == "primary_ai" and m.get("tier") == "core" and m.get("presence") == "present"), {})

    @staticmethod
    def _short(name: str) -> str:
        words = (name or "").split()
        return " ".join(words) if len(words) <= 2 else words[0]      # "Old Tom", but "Vivienne"

    def _pickable(self) -> list:
        """Who a turn can be to: in the scene, active, not you, not held for the GM (TURN_TO_PLAN.md D-1)."""
        cast = (self.data.get("state") or {}).get("cast") or {}
        return [m for m in cast.values() if m.get("presence") == "present" and m.get("status", "active") == "active"
                and m.get("role") != "player" and not m.get("held") and m.get("card_id")]

    def _to(self) -> str:
        """Who your turns are to: "" (Auto), "all", or a character still in the scene. A stored pick
        who has left reads as Auto, and is forgotten."""
        if self.to is None:                                  # kept on the view: storage may be refused
            self.to = _to_stored(self.cid)
        if self.to and self.to != TO_ALL and self.to not in {m["id"] for m in self._pickable()}:
            self._pick("")
        return self.to

    def _pick(self, to: str) -> None:
        self.to = to
        _set_to(self.cid, to)

    def _sent_last(self) -> bool:
        """Whether the last turn was your own action (Send), not Narrate, a scene button or the core
        AI's turn: only that one is yours to point at someone else."""
        events = [e for e in self.data.get("events") or [] if e["type"] in ("player_action", "narration", "note")]
        return len(events) >= 2 and events[-1].get("type") == "narration" and events[-2].get("type") == "player_action"

    def _sync_to(self) -> None:
        sel, inp, to = by_id("cg-to"), by_id("cg-input"), self._to()
        people = self._pickable()
        if sel:
            sel.innerHTML = ('<option value="">Auto</option><option value="all">Everyone</option>'
                             + "".join(f'<option value="{esc(m["id"])}">{esc(m["display_name"])}</option>' for m in people))
            sel.value = to
        if inp and to:
            who = next((self._short(m["display_name"]) for m in people if m["id"] == to), "")
            inp.placeholder = f"What do you say or do? {who} answers." if who else "What do you say or do? Everyone may answer."

    def _sync_rpbar(self) -> None:
        core = self._core()
        btn, label, inp = by_id("cg-rp-core"), by_id("cg-rp-core-label"), by_id("cg-input")
        first = self._short(core.get("display_name") or "")
        if btn:
            btn.hidden = not core
            label.textContent = f"{first} responds" if core else ""
        if inp:
            inp.placeholder = (f"What do you do or say? {first} answers; Narrate moves the world." if core
                               else "What do you do or say?")
        self._sync_to()
        opts = self.data.get("options") or {}
        for box_id, key in (("cg-rp-suggest", "suggest_actions"), ("cg-rp-guard", "guard")):
            box = by_id(box_id)
            if box:
                box.checked = bool(opts.get(key, key == "guard"))
        sel = by_id("cg-rp-length")
        if sel:
            sel.value = opts.get("reply_length") or ""
        beats = by_id("cg-beats")
        if beats:
            beats.innerHTML = self._beats_html()

    def _beats_html(self) -> str:
        """Scene buttons: the built-in ones (to the narrator), then the scenario's own, which
        may go to the core AI or to you. One for the core AI hides while there is none."""
        core = self._core()
        out = []
        for b in self.data.get("beats") or []:
            target = b.get("target") or "narrator"
            if target == "her" and not core:
                continue
            verb = {"her": f"{core.get('display_name', '')} acts on it", "me": "Write for me"}.get(target, "Narrate")
            title = (f"Put in the box, then {verb}: " if b.get("fill") else f"{verb}: ") + b["direction"]
            out.append(f'<button class="pt-beat" data-beat="{esc(b["id"])}" title="{esc(title)}">'
                       f'<i class="mdi {esc(b.get("icon") or "mdi-feather")}"></i>{esc(b["label"])}</button>')
        return "".join(out)

    def _render_header(self) -> None:
        self._sync_rpbar()
        c, st = self.data["campaign"], self.data["state"]
        by_id("cg-name").textContent = c["name"]
        where = [x for x in (st.get("location"), day_name(st.get("on")), st.get("date")) if x]
        by_id("cg-sub").textContent = " · ".join(where + [f'{self.data["world"]["name"]}, scene {st.get("scene", 1)}'])

    # --- the story -------------------------------------------------------------------
    def _resolve(self, mid: str) -> str:
        """A member merged into another is that other one (old events keep the old id)."""
        return (self.data["state"].get("merged") or {}).get(mid) or mid

    def _member(self, mid: str) -> dict:
        return (self.data["state"].get("cast") or {}).get(self._resolve(mid)) or {}

    def _face(self, mid: str, name: str, size: int = 34) -> str:
        card = self.data.get("portraits", {}).get(self._resolve(mid))
        return avatar_html(name, portrait_url(card) if card else "", size, "pt-msg-ava")

    def _story_html(self) -> str:
        out = []
        persona = self.data["persona"]
        you = avatar_html(persona["name"], persona_url(persona["id"]) if persona.get("has_image") else "", 34,
                          "pt-msg-ava")
        for ev in self.data.get("events") or []:
            if ev["type"] == "player_action":
                out.append(f'<div class="pt-msg user">{you}<div class="pt-msg-col">'
                           f'<div class="pt-msg-head">{esc(persona["name"])}</div>'
                           f'<div class="pt-bubble">{md(ev["text"])}</div></div></div>')
            elif ev["type"] == "note":
                out.append('<div class="pt-msg note"><div class="pt-msg-col"><div class="pt-msg-head">'
                           '<i class="mdi mdi-eye-off-outline"></i> Note · only you see this</div>'
                           f'<div class="pt-bubble">{md(ev["text"])}</div></div></div>')
            elif ev["type"] == "narration":
                segs = ev.get("segments") or [{"speaker": "", "member_id": "", "text": ev["text"]}]
                out.append(f'<span class="pt-turn-mark" data-turn="{esc(ev["id"])}"></span>')
                for s in segs:
                    out.append(self._segment_html(s))
        story = [e for e in self.data.get("events") or [] if e["type"] in ("player_action", "narration", "note")]
        if out and story and story[-1]["id"] == self.data.get("retake_id"):
            out.append('<div class="pt-retake"><button class="pt-btn small ghost" data-retake="1" id="cg-retake" '
                       'title="Play the last turn again and replace it. With text in the box, it is your note '
                       'for the rewrite."><i class="mdi mdi-refresh"></i><span>Another take</span></button></div>')
        return "".join(out) or ('<div class="pt-empty"><div class="pt-empty-ico"><i class="mdi mdi-feather"></i></div>'
                                'The story starts with what you do.</div>')

    def _segment_html(self, s: dict) -> str:
        if not s.get("speaker"):
            return ('<div class="pt-msg narrator"><div class="pt-msg-col">'
                    f'<div class="pt-bubble">{md(s["text"])}</div></div></div>')
        m = self._member(s.get("member_id") or "")
        name = m.get("display_name") or s["speaker"]
        tier = f' <span class="pt-tag">{esc(m["tier"])}</span>' if m.get("tier") in ("ephemeral", "associate") else ""
        return (f'<div class="pt-msg char npc">{self._face(s.get("member_id") or "", name)}<div class="pt-msg-col">'
                f'<div class="pt-msg-head">{esc(name)}{tier}</div>'
                f'<div class="pt-bubble">{md(s["text"])}</div></div></div>')

    def _render_story(self) -> None:
        box = by_id("cg-msgs")
        if box:
            box.innerHTML = self._story_html()
            box.scrollTop = box.scrollHeight

    # --- a turn ----------------------------------------------------------------------
    def _on_key(self, ev) -> None:
        if ev.key == "Enter" and not ev.shiftKey and not ev.isComposing:
            ev.preventDefault()
            self._send()

    def _grow(self) -> None:
        inp = by_id("cg-input")
        if inp:
            inp.style.height = "auto"
            inp.style.height = f"{min(140, inp.scrollHeight)}px"

    def _set_streaming(self, on: bool) -> None:
        self.streaming = on
        btn = by_id("cg-send")
        if btn:
            btn.classList.toggle("stop", on)
            btn.title = "Stop" if on else "Send"
            btn.innerHTML = '<i class="mdi mdi-stop"></i>' if on else '<i class="mdi mdi-send"></i>'

    def _send(self, mode: str = "") -> None:
        """Send: your action, answered by the core AI if one is in the scene, else the
        narrator. Narrate / "<core AI> responds": what's in the box is a note for that turn,
        not your action (as in a chat)."""
        if self.streaming:
            return
        inp = by_id("cg-input")
        text = str(inp.value or "").strip()
        if not text and not mode:
            return
        inp.value = ""
        self._grow()
        action, note = (("", text) if mode else (text, ""))
        self.task = spawn(self._stream(action, mode, note, to="" if mode else self._to()), "story turn")

    # --- the helper bar (phase 9b) ---------------------------------------------------
    def _typed(self) -> str:
        inp = by_id("cg-input")
        return str(inp.value or "").strip() if inp else ""

    def _take_typed(self) -> str:
        """The box's text, used as a note: the box is cleared, and a stopped or failed turn
        puts it back."""
        text = self._typed()
        if text:
            by_id("cg-input").value = ""
            self._grow()
            self._sync_retake()
        return text

    def _sync_retake(self) -> None:
        btn = by_id("cg-retake")
        if btn:
            btn.querySelector("span").textContent = "Rewrite with your note" if self._typed() else "Another take"

    def _retake(self) -> None:
        """Another take on the last turn: played again from before it, replacing it. Text in the
        box is the note for the rewrite. A stopped or failed retake leaves the old take. A take of your
        own action follows the To picker unless that says Auto: Everyone, then Another take, gives the
        turn back to the table. A Narrate or scene-button turn keeps its writer."""
        if self.streaming:
            return
        note = self._take_typed()
        self.task = spawn(self._stream("", "", note, retake=True, to=self._to() if self._sent_last() else ""),
                          "another take")

    def _beat(self, b: dict) -> None:
        """A scene button: to the narrator, the core AI or you, at once, or put in the box first
        (its first <placeholder> selected) to finish and send with the matching button. Text in
        the box adds to it."""
        target = b.get("target") or "narrator"
        if b.get("fill"):
            inp = by_id("cg-input")
            typed = self._typed()
            text = (typed + " " if typed else "") + b["direction"]
            inp.value = text
            self._grow()
            inp.focus()
            start = text.find("<", len(typed))
            end = text.find(">", start) + 1 if start >= 0 else 0
            if start >= 0 and end > start:
                inp.setSelectionRange(start, end)
            core = self._core().get("display_name", "")
            then = {"her": f"{core} responds", "me": "Write for me"}.get(target, "Narrate")
            toast(f"Finish it, then press {then}.", "info", 3000)
            return
        typed = self._take_typed()
        note = b["direction"] + (f" Also: {typed}" if typed else "")
        if target == "me":
            spawn(self._draft(note), "write for me")
        else:
            self.task = spawn(self._stream("", "core" if target == "her" and self._core() else "narrate", note),
                              "scene button")

    async def _draft(self, direction: str = "") -> None:
        """Write for me: your next move streamed into the box, in your writing style."""
        if self.streaming:
            return
        inp = by_id("cg-input")
        self._set_streaming(True)
        acc, done, error = "", None, ""
        stream = Campaigns().draft(self.cid, direction)
        try:
            async for ev in stream:
                if not isinstance(ev, dict):
                    continue
                if "token" in ev:
                    acc += ev["token"]
                    if inp:
                        inp.value = acc
                        self._grow()
                elif ev.get("retry"):
                    acc = ""                       # what streamed is dropped; the text starts again
                    if inp:
                        inp.value = ""
                elif "error" in ev:
                    error = str(ev["error"])
                elif ev.get("done"):
                    done = ev
        except asyncio.CancelledError:
            pass
        finally:
            try:
                await stream.aclose()
            except Exception:  # noqa: BLE001
                pass
            self._set_streaming(False)
        if inp:
            inp.value = (done or {}).get("text") or acc or direction
            self._grow()
            self._sync_retake()
            inp.focus()
        if error:
            toast(f"Couldn't write it: {error}", "error", 5000)

    async def _suggest(self) -> None:
        """Ideas for your next move, after a turn, when Suggestions is on."""
        box = by_id("cg-sugs")
        if not box or not (self.data.get("options") or {}).get("suggest_actions"):
            return
        seq = self.sug_seq = getattr(self, "sug_seq", 0) + 1
        r = await Campaigns().suggest(self.cid)
        if seq != self.sug_seq or self.streaming or not isinstance(r, dict) or not r.get("ok"):
            return
        acts = r.get("actions") or []
        box = by_id("cg-sugs")
        if box:
            box.innerHTML = "".join(f'<button class="pt-sug" data-sug="{esc(a)}">{esc(a)}</button>' for a in acts)
            box.hidden = not acts

    def _clear_sugs(self) -> None:
        self.sug_seq = getattr(self, "sug_seq", 0) + 1         # a late answer is dropped
        box = by_id("cg-sugs")
        if box:
            box.innerHTML, box.hidden = "", True

    def _on_input(self, ev) -> None:
        if str(ev.target.id or "") == "cg-cast-q":
            self.cast_q = str(ev.target.value or "")
            self._render_cast_list()

    def _on_change(self, ev) -> None:
        el = ev.target
        eid = str(el.id or "")
        if eid == "cg-cast-presence":
            self.cast_presence = str(el.value or "")
            self._render_cast_list()
        elif eid == "cg-to":
            self._pick(str(el.value or ""))
            self._sync_rpbar()
        elif eid == "cg-rp-length":
            spawn(self._set_option(reply_length=str(el.value or "")), "reply length")
        elif eid == "cg-rp-suggest":
            spawn(self._set_option(suggest_actions=bool(el.checked)), "suggestions")
            if not el.checked:
                self._clear_sugs()
        elif eid == "cg-story-on":
            spawn(self._set_option(story=bool(el.checked)), "storyteller")
        elif eid == "cg-story-want":
            spawn(self._set_option(story_want=str(el.value or "")), "what you want")
        elif eid == "cg-rp-guard":
            spawn(self._set_option(guard=bool(el.checked)), "guard")

    async def _set_option(self, **kw) -> None:
        if "suggest_actions" in kw:                            # the browser's own (D-26)
            _set_suggest(self.cid, bool(kw["suggest_actions"]))
            self.data["options"] = {**(self.data.get("options") or {}), "suggest_actions": bool(kw["suggest_actions"])}
        else:
            r = await Campaigns().set_options(self.cid, kw.get("reply_length"), None, kw.get("guard"),
                                              kw.get("story"), kw.get("story_want"))
            if failed(r, "save that option"):
                self._sync_rpbar()                             # back to what is stored
                if self.tab == "story":
                    self._render_side()
                return
            self.data["options"] = {**r["options"], "suggest_actions": _suggest_on(self.cid)}
        if kw.get("suggest_actions"):
            toast("Ideas for what to do next will appear after each turn.", "info", 3000)
            spawn(self._suggest(), "suggestions")

    async def _stream(self, text: str, mode: str = "", direction: str = "", retake: bool = False,
                      to: str = "") -> None:
        box = by_id("cg-msgs")
        persona = self.data["persona"]
        if box:
            shown = text.rsplit("((", 1)[0].strip() if text.rstrip().endswith("))") else text
            if shown:
                box.insertAdjacentHTML("beforeend", '<div class="pt-msg user">'
                                       + avatar_html(persona["name"], "", 34, "pt-msg-ava")
                                       + f'<div class="pt-msg-col"><div class="pt-msg-head">{esc(persona["name"])}</div>'
                                       f'<div class="pt-bubble">{md(shown)}</div></div></div>')
            box.insertAdjacentHTML("beforeend", '<div class="pt-msg narrator live" id="cg-live"><div class="pt-msg-col">'
                                   '<div class="pt-bubble"><span class="pt-typing"><i></i><i></i><i></i></span></div>'
                                   '<div class="pt-writing" role="status"></div></div></div>')
            box.scrollTop = box.scrollHeight
        self._set_streaming(True)
        acc, done, error, stopped = "", None, "", False
        self._clear_sugs()
        if retake and by_id("cg-retake"):
            by_id("cg-retake").remove()
        stream = Campaigns().turn(self.cid, text, direction, mode, retake, to)
        try:
            async for ev in stream:
                if not isinstance(ev, dict):
                    continue
                if "token" in ev:
                    acc += ev["token"]
                    live = by_id("cg-live")
                    if live:
                        live.querySelector(".pt-bubble").innerHTML = md(acc) + '<span class="pt-cursor"></span>'
                        box.scrollTop = box.scrollHeight
                elif ev.get("retry"):
                    acc = ""                       # the reply starts again (narrative_engine's retry)
                    live = by_id("cg-live")
                    if live:
                        live.querySelector(".pt-bubble").innerHTML = '<span class="pt-typing"><i></i><i></i><i></i></span>'
                elif "writing" in ev:              # a shared secret is kept: each character is written alone, in turn
                    live = by_id("cg-live")
                    if live:
                        live.querySelector(".pt-writing").textContent = answering(ev["writing"])
                        box.scrollTop = box.scrollHeight
                elif "error" in ev:
                    error = str(ev["error"])
                elif ev.get("done"):
                    done = ev
                    break                  # the turn is stored; its changes follow (_follow)
        except asyncio.CancelledError:
            stopped = True
        finally:
            if done is None:
                try:
                    await stream.aclose()
                except Exception:  # noqa: BLE001
                    pass
            self._set_streaming(False)
        if done is not None:
            self.turn_seq += 1
            spawn(self._follow(stream, self.turn_seq), "turn changes")
        if error and not retake and to and to != TO_ALL and any(why in error for why in TO_REFUSED):
            self._pick("")                                 # they can't answer: back to Auto (D-6). Not on a
                                                           # retake: it is judged on the scene before the turn
        await self.load(keep_input=False)
        if done:
            spawn(self.app.refresh(), "shell")             # the rail shows this campaign first now
        if stopped or error:
            if by_id("cg-input"):
                by_id("cg-input").value = text or direction
            if retake:
                msg = "Stopped — the last turn is as it was." if stopped else f"No new take: {error}"
            else:
                msg = "Stopped — that turn was not saved." if stopped else f"The narrator could not answer: {error}"
            toast(msg, "info" if stopped else "error", 6000)
            return
        if done:
            for change in done.get("changes") or []:
                toast(change, "info", 5000)
            if done.get("tidied"):
                toast("Removed lines that spoke or acted for your character.", "info", 4000)
            if done.get("note"):
                toast(f"Your note guided this turn: {done['note']}", "info", 4000)
            if not done.get("pending"):
                spawn(self._suggest(), "suggestions")

    async def _follow(self, stream, seq: int) -> None:
        """After `done`: the same stream brings what the turn changed (place, time, who came
        and went, feelings), extracted after the turn was stored. The box is free meanwhile;
        a turn sent before this arrives waits for it on the server. Reloaded only if no
        newer turn has started, so the live bubble is never redrawn under it."""
        upd = None
        try:
            async for ev in stream:
                if isinstance(ev, dict) and ev.get("update"):
                    upd = ev
        except Exception:  # noqa: BLE001 — the turn is stored; the next load shows the rest
            pass
        finally:
            try:
                await stream.aclose()
            except Exception:  # noqa: BLE001
                pass
        if seq != self.turn_seq or self.streaming:
            return
        await self.load()
        for change in (upd or {}).get("changes") or []:
            toast(change, "info", 5000)
        spawn(self._suggest(), "suggestions")

    # --- side panel ------------------------------------------------------------------
    def _render_side(self) -> None:
        body = by_id("cg-side-body")
        if body is None:
            return
        for b in self.root.querySelectorAll("[data-tab]"):
            b.classList.toggle("on", attr(b, "data-tab") == self.tab)
            if attr(b, "data-tab") == "timeline":              # only in a world with dates
                b.hidden = not self.data["state"].get("on")
        if self.tab == "timeline" and not self.data["state"].get("on"):
            self.tab = "scene"
            return self._render_side()
        if self.tab == "cast":
            body.innerHTML = self._cast_html()
        elif self.tab == "scene":
            body.innerHTML = self._scene_html()
        elif self.tab == "scenario":
            from ui.scenario_tab import tab_html
            body.innerHTML = tab_html(self.scen, self.data.get("campaign") or {})
            if not self.scen and not self.scen_loading:
                self.scen_loading, self.scen_req = True, self.scen_req + 1
                spawn(self._load_scenario(self.scen_req, self.scen_secrets), "scenario")
        elif self.tab == "story":
            from ui.story_tab import tab_html
            if not self._typing_want():                       # a reload doesn't take the words being typed
                body.innerHTML = tab_html(self.told, self.data.get("options") or {})
            self.told_req += 1                                # read again at every render: a turn may have told more
            if not self._told_fresh:
                spawn(self._load_told(self.told_req), "story")
            self._told_fresh = False
        elif self.tab == "timeline":
            from ui.timeline import tab_html
            body.innerHTML = tab_html(self.times)
            self.times_req += 1                               # read again at every render: a turn may have moved the day
            if not self._times_fresh:
                spawn(self._load_times(self.times_req), "timeline")
            self._times_fresh = False
        elif self.tab == "saves":
            body.innerHTML = self._saves_html()
        else:
            body.innerHTML = self._debug_html()
            if not self.debug:
                spawn(self._load_debug(), "debug")

    _told_fresh = False                       # the render that shows an answer doesn't ask for it again

    def _typing_want(self) -> bool:
        el = by_id("cg-story-want")
        return bool(el) and js.document.activeElement == el

    async def _load_told(self, req: int) -> None:
        r = await Campaigns().story(self.cid)
        if req != self.told_req or self.root is None:
            return
        self.told = r if isinstance(r, dict) else {"ok": False}
        if self.tab == "story":
            self._told_fresh = True
            self._render_side()

    _times_fresh = False

    async def _load_times(self, req: int) -> None:
        r = await Campaigns().timeline(self.cid)
        if req != self.times_req or self.root is None:
            return
        self.times = r if isinstance(r, dict) else {"ok": False}
        if self.tab == "timeline":
            self._times_fresh = True
            self._render_side()

    async def _mark(self, event_id: str, status: str) -> None:
        """What became of an event, by the player: how it went, that it didn't happen, or as it was written."""
        e = next((x for x in self.times.get("events") or [] if x["id"] == event_id), {})
        note = ""
        if status == "changed":
            note = await message.prompt(f"How did {e.get('name') or 'it'} go in this story?", title="It went differently",
                                        value=e.get("note") or "")
            if note is None or not note.strip():
                return
        r = await Campaigns().mark_event(self.cid, event_id, status, note)
        if failed(r, "change that event"):
            return
        await self.load()

    async def _load_scenario(self, req: int, secrets: bool) -> None:
        r = None
        try:
            r = await Campaigns().scenario(self.cid, secrets)
        finally:
            if req == self.scen_req:
                self.scen_loading = False
        if req != self.scen_req or self.root is None:
            return
        if isinstance(r, dict) and r.get("signed_out"):
            failed(r, "read the campaign")
            r = {"ok": False, "error": "You're signed out."}
        self.scen = r if isinstance(r, dict) else {"ok": False}
        if self.tab == "scenario":
            self._render_side()

    def _cast_html(self) -> str:
        tiers = "".join(
            f'<button class="pt-pill small{" on" if self.cast_tier == v else ""}" data-ctier="{v}">{esc(label)}</button>'
            for v, label in TIER_FILTERS)
        where = "".join(f'<option value="{v}"{" selected" if self.cast_presence == v else ""}>{esc(label)}</option>'
                        for v, label in PRESENCE_FILTERS)
        return ('<div class="pt-cfind">'
                '<label class="pt-search small"><i class="mdi mdi-magnify"></i>'
                f'<input type="search" id="cg-cast-q" value="{esc(self.cast_q)}" placeholder="Search the cast" '
                'aria-label="Search the cast" autocomplete="off"></label>'
                f'<select id="cg-cast-presence" aria-label="Where they are">{where}</select></div>'
                f'<div class="pt-pills tight" role="group" aria-label="Circle">{tiers}</div>'
                f'<div id="cg-cast-list">{self._cast_list_html()}</div>')

    def _render_cast_list(self) -> None:
        box = by_id("cg-cast-list")
        if box is not None:
            box.innerHTML = self._cast_list_html()

    def _cast_list_html(self) -> str:
        st = self.data["state"]
        cast = st.get("cast") or {}
        player = next((m["id"] for m in cast.values() if m["role"] == "player"), "")
        edges = {(e["source"], e["target"]): e for e in st.get("edges") or []}
        filtered = is_filtered(self.cast_q, self.cast_tier, self.cast_presence)
        shown = {m["id"] for m in select(cast, edges, player, self.cast_q, self.cast_tier, self.cast_presence)}
        parts = []
        if filtered:
            n = len(shown)
            parts.append(f'<p class="pt-dim pt-cfind-count">{n} of {len(cast)} '
                         f'<button class="pt-linkbtn" data-cclear="1">Clear</button></p>')
            if not n:
                parts.append('<p class="pt-dim">No one in the cast matches.</p>')
        sugs = st.get("suggestions") or []
        for s in sugs:
            m = cast.get(s["member_id"])
            if not m or m["id"] not in shown:
                continue
            parts.append(f'<div class="pt-sugg"><i class="mdi mdi-star-four-points-outline"></i>'
                         f'<span>Promote <b>{esc(m["display_name"])}</b> to {esc(s["to_tier"])}? '
                         f'<small>{esc(s.get("why") or "")}</small></span>'
                         f'<button class="pt-btn small primary" data-promote="{esc(m["id"])}" data-to="{esc(s["to_tier"])}">Promote</button>'
                         f'<button class="pt-btn small ghost" data-dismiss="{esc(m["id"])}">Not now</button></div>')
        for tier, label in TIERS:
            members = [m for m in cast.values()
                       if m["tier"] == tier and m["status"] == "active" and m["id"] in shown]
            if not members:
                continue
            order = {"present": 0, "nearby": 1, "absent": 2}
            members.sort(key=lambda m: (m["role"] != "player", order.get(m["presence"], 3), m["display_name"].lower()))
            parts.append(f'<h3 class="pt-sub">{esc(label)} <small>{len(members)}</small></h3>')
            parts += [self._member_row(m, edges.get((m["id"], player))) for m in members]
        gone = [m for m in cast.values() if m["status"] != "active" and m["id"] in shown]
        if gone:
            # Opened when a search or filter is narrowing the list, so a match isn't hidden.
            parts.append(f'<details class="pt-gone"{" open" if filtered else ""}>'
                         f'<summary>Archived and passed by <small>{len(gone)}</small></summary>'
                         + "".join(self._member_row(m, edges.get((m["id"], player))) for m in gone) + '</details>')
        return "".join(parts)

    def _member_row(self, m: dict, edge) -> str:
        pres = PRESENCE.get(m["presence"], m["presence"])
        status = "" if m["status"] == "active" else f' · {esc(m["status"])}'
        about = (edge or {}).get("relation") or (edge or {}).get("note") or m.get("profile") or ""
        met = "" if m["role"] == "player" or (edge or {}).get("has_met") else " · not met"
        pin = ' <i class="mdi mdi-pin" title="Pinned"></i>' if m.get("pinned") else ""
        if (edge or {}).get("relation_suggested"):
            pin += (' <span class="pt-tag" title="Whimsy reads how they stand with you differently now: see '
                    'How they stand with you… in their menu">update?</span>')
        if m.get("role") == "primary_ai":
            pin += ' <span class="pt-tag" title="The AI plays them for this scene; the narrator runs the rest">core AI</span>'
        card = "" if m["role"] == "player" or m.get("card_id") else ' <i class="mdi mdi-card-off-outline" title="No library card"></i>'
        menu = ("" if m["role"] == "player" else
                f'<button class="pt-mbtn" data-mmenu="{esc(m["id"])}" title="Actions"><i class="mdi mdi-dots-horizontal"></i></button>')
        return (f'<div class="pt-mrow {esc(m["presence"])}" data-member="{esc(m["id"])}">'
                + self._face(m["id"], m["display_name"], 32)
                + f'<span class="pt-mrow-txt"><b>{esc(m["display_name"])}</b>{pin}{card}'
                f'<small><span class="pt-pres {esc(m["presence"])}">{esc(pres)}</span>{status}{met}</small>'
                + (f'<small class="pt-mrow-about">{esc(about)}</small>' if about else "")
                + f'</span>{menu}</div>')

    def _scene_html(self) -> str:
        st = self.data["state"]
        cast = st.get("cast") or {}
        boxes = "".join(
            f'<label class="pt-check"><input type="checkbox" data-present="{esc(m["id"])}"'
            f'{" checked" if m["presence"] == "present" else ""}>{esc(m["display_name"])}</label>'
            for m in sorted(cast.values(), key=lambda m: m["display_name"].lower())
            if m["role"] != "player" and m["status"] != "archived")
        known = "".join(known_html(k, cast) for k in self.data.get("known") or [])
        summary = self.data.get("summary") or ""
        return ('<div class="pt-form">'
                f'<label>Place<input type="text" id="cg-place" value="{esc(st.get("location") or "")}" maxlength="120"></label>'
                f'<label>Time<input type="text" id="cg-date" value="{esc(st.get("date") or "")}" maxlength="80"></label>'
                + (f'<label>Day<input type="text" id="cg-on" value="{esc(st.get("on") or "")}" maxlength="10" '
                   'placeholder="1912-04-14"></label>' if "on" in st else "") +
                f'<div class="pt-checks">{boxes or "<span class=pt-dim>Nobody else in the cast yet.</span>"}</div>'
                '<p class="pt-dim">A new scene sends people you met in passing on their way, unless you pin them.</p>'
                '<button class="pt-btn primary" data-newscene="1"><i class="mdi mdi-map-marker-right-outline"></i>Start a new scene</button>'
                '</div>'
                '<h3 class="pt-sub">What you know</h3>'
                + (f'<ul class="pt-known">{known}</ul>' if known else '<p class="pt-dim">No secrets found out yet.</p>')
                + '<h3 class="pt-sub">Story so far</h3>'
                + (f'<div class="pt-summary">{md(summary)}</div>' if summary
                   else '<p class="pt-dim">Kept in full for now; older turns are summarised as the story grows.</p>'))

    def _saves_html(self) -> str:
        rows = []
        cur_rev = self.data["campaign"]["state_revision"]
        for c in self.data.get("checkpoints") or []:
            label = c["label"] or ("The start" if c["revision"] == 1 else "Kept automatically")
            now = c["revision"] == cur_rev
            rows.append(f'<div class="pt-save{" undone" if c["undone"] else ""}">'
                        f'<span><b>{esc(label)}</b> <small>revision {c["revision"]}'
                        f'{" · now" if now else ""}{" · undone" if c["undone"] else ""}</small></span>'
                        + ("" if now or c["undone"] else
                           f'<button class="pt-btn small" data-rollback="{c["revision"]}">Go back</button>')
                        + ("" if c["undone"] else
                           f'<button class="pt-btn small ghost" data-branch="{c["revision"]}">Branch</button>')
                        + '</div>')
        return ('<div class="pt-form"><label>Name this point<input type="text" id="cg-pin" maxlength="80" '
                'placeholder="Before the vault"></label>'
                '<button class="pt-btn primary" data-pin="1"><i class="mdi mdi-pin-outline"></i>Keep this point</button></div>'
                '<p class="pt-dim">Every turn is kept for a while; named points are kept for good. Going back keeps '
                'what came after in the record, out of the story. A branch is a new playthrough from that point.</p>'
                + "".join(rows)
                + '<h3 class="pt-sub">Share</h3>'
                '<p class="pt-dim">To share this story\'s start with others, make its campaign an adventure pack: '
                'Worlds → Campaigns → the campaign → Create adventure pack.</p>'
                '<h3 class="pt-sub">Export</h3>'
                '<p class="pt-dim">The cast, how they stand, what you know and the story, as a file other apps can read.</p>'
                '<label class="pt-check"><input type="checkbox" id="cg-secrets">Include hidden notes and the narrator\'s records</label>'
                '<button class="pt-btn" data-export="1"><i class="mdi mdi-download"></i>Export the story</button>'
                + ('<h3 class="pt-sub">Another era</h3>'
                   '<p class="pt-dim">Play this story on in another era or campaign. You see what would be missing '
                   'there first.</p><button class="pt-btn" data-move-world="1"><i class="mdi mdi-earth-arrow-right"></i>'
                   'Move to another era…</button>' if "on" in self.data["state"] else ""))

    def _debug_html(self) -> str:
        d = self.debug
        if not d:
            return '<p class="pt-dim">Loading…</p>'
        rows = "".join(f'<tr><td>{esc(l["name"])}</td><td>{l["tokens"]}</td><td>{l["cap"] if l["cap"] is not None else "—"}</td>'
                       f'<td>{esc(", ".join(l["dropped"]) or ("cut" if l["cut"] else ""))}</td></tr>'
                       for l in d.get("layers") or [])
        lore = "".join(f'<li><b>{esc(x["name"])}</b> <small>{esc(x["id"])}</small><br><span class="pt-dim">{esc(x["note"])}</span></li>'
                       for x in d.get("lore") or [])
        last = d.get("last") or {}
        acc = "".join(f"<li>{esc(a)}</li>" for a in last.get("accepted") or [])
        rej = "".join(f'<li>{esc(str(r.get("item")))} — <span class="pt-warn">{esc(r.get("reason"))}</span></li>'
                      for r in last.get("rejected") or [])
        return ('<p class="pt-dim">The narrator\'s view: includes hidden notes. Not for players.</p>'
                '<button class="pt-btn small" data-redebug="1"><i class="mdi mdi-refresh"></i>Refresh</button>'
                f'<h3 class="pt-sub">Next prompt <small>budget {d.get("budget")} tokens</small></h3>'
                f'<table class="pt-dtable"><tr><th>Layer</th><th>Tokens</th><th>Share</th><th>Dropped</th></tr>{rows}</table>'
                f'<h3 class="pt-sub">Lore it retrieves</h3>{f"<ul class=pt-known>{lore}</ul>" if lore else "<p class=pt-dim>None.</p>"}'
                '<h3 class="pt-sub">Last turn</h3>'
                + (f'<details><summary>Raw reply</summary><pre class="pt-pre">{esc(last.get("raw"))}</pre></details>'
                   if last.get("raw") else '<p class="pt-dim">The raw reply was stored as shown.</p>')
                + f'<h4>Changes accepted</h4>{f"<ul>{acc}</ul>" if acc else "<p class=pt-dim>None.</p>"}'
                + f'<h4>Proposals rejected</h4>{f"<ul>{rej}</ul>" if rej else "<p class=pt-dim>None.</p>"}'
                + (f'<details><summary>Unreadable proposal</summary><pre class="pt-pre">{esc(last.get("proposal_raw"))}</pre></details>'
                   if last.get("proposal_raw") else "")
                + self._summary_html(d.get("summary") or {})
                + f'<details><summary>System prompt</summary><pre class="pt-pre">{esc(d.get("system"))}</pre></details>')

    def _summary_html(self, s: dict) -> str:
        """The story summary now and the earlier ones kept (#96 A3), each with Restore."""
        how = {"fold": "replaced by a fold", "rebuild": "replaced by a rebuild",
               "restore": "replaced by a restore"}
        rows = "".join(
            f'<li><b>To turn {v["through"]}</b> <small class="pt-dim">{esc(v["at"][:16].replace("T", " "))}, '
            f'{esc(how.get(v["source"], v["source"]))}</small>'
            f'<button class="pt-btn small" data-restoresummary="{i}"><i class="mdi mdi-restore"></i>Restore</button>'
            f'<details><summary>Read it</summary><pre class="pt-pre">{esc(v["text"])}</pre></details></li>'
            for i, v in reversed(list(enumerate(s.get("history") or []))))
        return (f'<h3 class="pt-sub">Story summary <small>to turn {s.get("through", 0)}</small></h3>'
                + (f'<details><summary>Read it</summary><pre class="pt-pre">{esc(s.get("text"))}</pre></details>'
                   if s.get("text") else '<p class="pt-dim">None yet.</p>')
                + '<h4>Earlier summaries</h4>'
                + (f'<ul class="pt-known">{rows}</ul>' if rows else '<p class="pt-dim">None kept yet.</p>'))

    async def _load_debug(self) -> None:
        r = await Campaigns().debug(self.cid, "")
        if self.root is None or failed(r, "load the debug view"):
            return
        self.debug = r
        if self.tab == "debug":
            self._render_side()

    # --- clicks and menus --------------------------------------------------------------
    def _on_click(self, ev) -> None:
        ctier = closest(ev, "[data-ctier]")
        if ctier:
            self.cast_tier = attr(ctier, "data-ctier")
            for b in self.root.querySelectorAll("[data-ctier]"):
                b.classList.toggle("on", attr(b, "data-ctier") == self.cast_tier)
            self._render_cast_list()
            return
        if closest(ev, "[data-cclear]"):
            self.cast_q, self.cast_tier, self.cast_presence = "", "", ""
            self._render_side()
            return
        if closest(ev, "#cg-send"):
            if self.streaming and self.task is not None:
                self.task.cancel()
            else:
                self._send()
            return
        rp = closest(ev, "[data-rp]")
        if rp:
            kind = attr(rp, "data-rp")
            if kind == "draft":
                spawn(self._draft(self._take_typed()), "write for me")
            else:
                self._send({"narrate": "narrate", "core": "core"}[kind])
            return
        if closest(ev, "[data-retake]"):
            self._retake()
            return
        let = closest(ev, "[data-let-in]")
        if let:
            LetIn(self, attr(let, "data-let-in"))
            return
        dr = closest(ev, "[data-drift]")
        if dr:
            kind = attr(dr, "data-drift")
            if kind == "fix":
                self._fix_scene()
            elif kind == "retake":
                self._retake()
            elif not self.streaming:
                spawn(self._settle(kind), "settle the scene")
            return
        sug = closest(ev, "[data-sug]")
        if sug:
            inp = by_id("cg-input")
            inp.value = attr(sug, "data-sug")
            self._grow()
            self._sync_retake()
            inp.focus()
            return
        beat = closest(ev, "[data-beat]")
        if beat:
            b = next((x for x in self.data.get("beats") or [] if x["id"] == attr(beat, "data-beat")), None)
            if b and not self.streaming:
                self._beat(b)
            return
        if closest(ev, "[data-burger]"):
            js.document.getElementById("pt-app").classList.add("drawer")
            return
        if closest(ev, "[data-side]"):
            by_id("cg-side").classList.toggle("open")
            return
        link = closest(ev, "[data-turn-link]")
        if link:
            target = self.root.querySelector(f'[data-turn="{attr(link, "data-turn-link")}"]')
            if target:
                target.scrollIntoView(js.JSON.parse('{"behavior":"smooth","block":"start"}'))
                by_id("cg-side").classList.remove("open")      # on a phone the panel covers the story
            else:
                toast("That turn is further back than this page shows.", "info", 4000)
            return
        t = closest(ev, "[data-tab]")
        if t:
            self.tab = attr(t, "data-tab")
            if self.tab == "debug":
                self.debug = {}
            if self.tab == "scenario":
                self.scen, self.scen_secrets = {}, False     # read again each time: the scenario may have changed
                self.scen_loading = False                     # a request still out is dropped (scen_req)
            self._render_side()
            return
        if closest(ev, "[data-move-world]"):
            spawn(self._pick_world(), "list your eras")
            return
        mark = closest(ev, "[data-ev-mark]")
        if mark:
            spawn(self._mark(attr(mark, "data-ev-id"), attr(mark, "data-ev-mark")), "change an event")
            return
        if closest(ev, "[data-scen-secrets]"):
            self.scen, self.scen_secrets, self.scen_loading = {}, True, False
            self._render_side()
            return
        b = closest(ev, "[data-mmenu]")
        if b:
            self._open_menu(attr(b, "data-mmenu"), b)
            return
        p = closest(ev, "[data-promote]")
        if p:
            spawn(self._promote(attr(p, "data-promote"), attr(p, "data-to")), "promote")
            return
        d = closest(ev, "[data-dismiss]")
        if d:
            spawn(self._change(attr(d, "data-dismiss"), "dismiss"), "dismiss")
            return
        if closest(ev, "[data-newscene]"):
            spawn(self._new_scene(), "new scene")
        elif closest(ev, "[data-pin]"):
            spawn(self._pin(), "pin")
        elif closest(ev, "[data-export]"):
            spawn(self._export(), "export story")
        elif closest(ev, "[data-redebug]"):
            self.debug = {}
            self._render_side()
        elif closest(ev, "[data-restoresummary]"):
            el = closest(ev, "[data-restoresummary]")
            spawn(self._restore_summary(int(attr(el, "data-restoresummary"))), "restore the summary")
        else:
            r = closest(ev, "[data-rollback]")
            if r:
                spawn(self._rollback(int(attr(r, "data-rollback"))), "go back")
                return
            br = closest(ev, "[data-branch]")
            if br:
                spawn(self._branch(int(attr(br, "data-branch"))), "branch")

    def _open_menu(self, mid: str, button) -> None:
        m = self._member(mid)
        if not m:
            return
        self._menu_member = mid
        items = []
        if m["status"] == "archived":
            items.append(MenuItem(id="restore", label="Restore", icon="mdi-restore"))
        else:
            for value, label, icon in (("present", "Bring into the scene", "mdi-login"),
                                       ("nearby", "Nearby", "mdi-map-marker-radius-outline"),
                                       ("absent", "Send away", "mdi-logout")):
                if m["presence"] != value:
                    items.append(MenuItem(id=f"presence:{value}", label=label, icon=icon))
            items.append(MenuItem(separator=True))
            if m["tier"] == "ephemeral":
                items.append(MenuItem(id="promote:associate", label="Promote to associate", icon="mdi-arrow-up"))
                items.append(MenuItem(id="unpin" if m.get("pinned") else "pin",
                                      label="Unpin" if m.get("pinned") else "Pin: keep after this scene",
                                      icon="mdi-pin-off-outline" if m.get("pinned") else "mdi-pin-outline"))
            if m["tier"] in ("ephemeral", "associate"):
                items.append(MenuItem(id="promote:side", label="Promote to side character…", icon="mdi-arrow-collapse-up"))
            if m["tier"] == "side":
                if m.get("card_id") and m["presence"] == "present" and m["status"] == "active":
                    items.append(MenuItem(id="promote:core", label="Make core AI for this scene",
                                          icon="mdi-star-circle-outline"))
                items.append(MenuItem(id="demote:associate", label="Demote to associate", icon="mdi-arrow-down"))
            if m.get("role") == "primary_ai":
                items.append(MenuItem(id="demote:side", label="Back to side character", icon="mdi-arrow-down"))
            items += [MenuItem(id="link", label="Link a library card…", icon="mdi-card-account-details-outline"),
                      MenuItem(id="rename", label="Rename…", icon="mdi-rename-outline"),
                      MenuItem(id="merge", label="Merge into…", icon="mdi-call-merge"),
                      MenuItem(id="notes", label="Notes for this story…", icon="mdi-note-edit-outline"),
                      MenuItem(id="relation", label="How they stand with you…", icon="mdi-heart-outline"),
                      MenuItem(separator=True),
                      MenuItem(id="archive", label="Archive", icon="mdi-archive-outline", danger=True)]
        self.menu.set_items(items)
        rect = button.getBoundingClientRect()
        self.menu.show_at(rect.left, rect.bottom + 4)

    def _on_menu(self, p) -> None:
        item = (p or {}).get("id") or ""
        mid = self._menu_member
        if not item or not mid:
            return
        kind, _, arg = item.partition(":")
        if kind == "presence":
            spawn(self._change(mid, "presence", presence=arg), "presence")
        elif kind == "promote":
            spawn(self._promote(mid, arg), "promote")
        elif kind == "demote":
            spawn(self._change(mid, "demote", tier=arg), "demote")
        elif kind in ("pin", "unpin", "archive", "restore"):
            spawn(self._change(mid, kind), kind)
        elif kind == "link":
            CardPicker(self, mid, promote_to="")
        elif kind == "merge":
            MergePicker(self, mid)
        elif kind in ("rename", "notes", "relation"):
            spawn(self._ask(mid, kind), kind)

    # --- actions ---------------------------------------------------------------------
    async def _change(self, mid: str, action: str, **kw) -> bool:
        r = await Campaigns().cast_change(self.cid, mid, action, kw.get("tier", ""), kw.get("presence", ""),
                                          kw.get("card_id", ""), bool(kw.get("create_card")), kw.get("text", ""), None,
                                          kw.get("into", ""))
        if failed(r, "change the cast"):
            return False
        await self.load()
        return True

    async def _promote(self, mid: str, tier: str) -> None:
        m = self._member(mid)
        if tier == "side" and not m.get("card_id"):
            CardPicker(self, mid, promote_to="side")
            return
        await self._change(mid, "promote", tier=tier)

    async def _ask(self, mid: str, kind: str) -> None:
        m = self._member(mid)
        if kind == "rename":
            v = await message.prompt(f"A new name for {m['display_name']}:", title="Rename", value=m["display_name"])
        elif kind == "relation":
            st = self.data["state"]
            player = next((x["id"] for x in (st.get("cast") or {}).values() if x["role"] == "player"), "")
            edge = next((e for e in st.get("edges") or [] if e["source"] == mid and e["target"] == player), {})
            you = (self.data.get("persona") or {}).get("name") or "you"
            now, by, sug = edge.get("relation") or "", edge.get("relation_by") or "", edge.get("relation_suggested") or ""
            if sug:
                why = (f"You wrote this, so Whimsy only suggests. From {m['display_name']}'s memories it now reads: "
                       f"\u201c{sug}\u201d. That's filled in below: OK takes it, Cancel keeps yours.")
            elif by == "whimsy":
                why = (f"Whimsy wrote this from {m['display_name']}'s memories and keeps it current. Change it and "
                       f"it's yours: Whimsy then only suggests. Clear it to hand it back.")
            elif by == "player":
                why = "You wrote this. Clear it to let Whimsy keep it from their memories."
            else:
                why = (f"Empty: Whimsy fills it from {m['display_name']}'s memories once there are a few. "
                       "For example: courting; first kiss at the theatre; goodnight kisses each night.")
            v = await message.prompt(f"How {m['display_name']} stands with {you}. A turn's passing feeling never "
                                     f"replaces it. {why}", title="How they stand with you", value=sug or now)
            if v is not None and sug and v.strip() == now.strip():
                v = now                                   # kept theirs; the suggestion stays offered
        else:
            v = await message.prompt(f"Notes about {m['display_name']} for this story only (the narrator sees them):",
                                     title="Notes for this story", value=m.get("notes") or "")
        if v is None:
            return
        await self._change(mid, kind, text=v)

    async def _new_scene(self) -> None:
        body = by_id("cg-side-body")
        present = [attr(b, "data-present") for b in body.querySelectorAll("[data-present]") if b.checked]
        on = str(by_id("cg-on").value).strip() if by_id("cg-on") else ""
        if on == (self.data["state"].get("on") or ""):     # unchanged: the time's own words may name the day
            on = ""
        r = await Campaigns().scene(self.cid, str(by_id("cg-place").value), str(by_id("cg-date").value), present, on)
        if failed(r, "start a new scene"):
            return
        self._pick("")                                     # a new scene: who it is to is worked out again
        gone = len(r.get("disposable") or [])
        toast(f"Scene {r['scene']} begins." + (f" {gone} passing {'person' if gone == 1 else 'people'} moved on." if gone else ""),
              "success")
        await self.load()

    async def _pin(self) -> None:
        r = await Campaigns().checkpoint(self.cid, str(by_id("cg-pin").value).strip())
        if failed(r, "keep this point"):
            return
        toast("Kept.", "success")
        await self.load()

    async def _pick_world(self) -> None:
        from ui.move import places
        r = await Campaigns().overview()
        if failed(r, "list your eras") or self.root is None:
            return
        there = places(r, self.data["campaign"])
        if not there:
            toast("There is nowhere else to move to: make another era or campaign first.", "info")
            return
        MovePicker(self, there)

    async def _export(self) -> None:
        box = by_id("cg-secrets")
        r = await Campaigns().export_campaign(self.cid, bool(box and box.checked))
        if failed(r, "export the story"):
            return
        download_json(r["name"], r["file"], "campaign")

    async def _restore_summary(self, index: int) -> None:
        if not await message.confirm("Put this earlier story summary back? The current one is kept, so you can "
                                     "switch back. Turns it doesn't cover are summarised again later.",
                                     title="Restore the summary", ok_text="Restore"):
            return
        r = await Campaigns().restore_summary(self.cid, index)
        if failed(r, "restore the summary"):
            return
        toast("Earlier summary restored.", "success")
        self.debug = {}
        self._render_side()

    async def _rollback(self, rev: int) -> None:
        if not await message.confirm("Go back to this point? What came after stays in the record but leaves the "
                                     "story. You can branch from it later.", title="Go back", ok_text="Go back"):
            return
        r = await Campaigns().rollback(self.cid, rev)
        if failed(r, "go back"):
            return
        toast("Back to that point.", "success")
        await self.load(keep_input=False)

    async def _branch(self, rev: int) -> None:
        name = await message.prompt("A name for the new playthrough:", title="Branch",
                                    value=f'{self.data["campaign"]["name"]} (branch)')
        if name is None:
            return
        r = await Campaigns().branch(self.cid, rev, name)
        if failed(r, "branch the story"):
            return
        toast("New playthrough started from that point.", "success")
        spawn(self.app.refresh(), "shell")
        self.app.go(f"campaign/{r['id']}")


class CardPicker:
    """Link a library card to a cast member, or make one from their profile; optionally
    promoting them to side character in the same step."""

    def __init__(self, view: CampaignView, mid: str, promote_to: str = "") -> None:
        self.view, self.mid, self.promote_to = view, mid, promote_to
        m = view._member(mid)
        opts = "".join(f'<option value="{esc(c["id"])}"{" selected" if c["id"] == m.get("card_id") else ""}>'
                       f'{esc(c["name"])}</option>' for c in view.data.get("library") or [])
        what = "promote to side character" if promote_to else "link"
        self.modal = Modal(
            f'<div class="pt-form pt-pad"><h2>{esc(m.get("display_name"))}: {what}</h2>'
            '<p class="pt-dim">A side character has a library card. Link one you have, or make a new card from '
            'what the story knows about them; you can fill it in later in Create.</p>'
            f'<label>Library card<select id="cpk-card"><option value="">Choose a card…</option>{opts}</select></label>'
            '<div class="pt-form-actions"><button class="pt-btn ghost" data-close="1">Cancel</button>'
            + ('' if m.get("card_id") else '<button class="pt-btn" data-make="1"><i class="mdi mdi-card-plus-outline"></i>Make a new card</button>')
            + '<button class="pt-btn primary" data-use="1">Use this card</button></div></div>')
        self.modal.listeners.on(self.modal.panel, "click", self._on_click)

    def _on_click(self, ev) -> None:
        if closest(ev, "[data-use]"):
            card = str(self.modal.panel.querySelector("#cpk-card").value)
            if not card:
                toast("Choose a card first.", "info")
                return
            spawn(self._apply(card, False), "link card")
        elif closest(ev, "[data-make]"):
            spawn(self._apply("", True), "make card")

    async def _apply(self, card_id: str, create: bool) -> None:
        v = self.view
        if self.promote_to:
            ok = await v._change(self.mid, "promote", tier=self.promote_to, card_id=card_id, create_card=create)
        elif create:
            ok = await v._change(self.mid, "link", create_card=True)
        else:
            ok = await v._change(self.mid, "link", card_id=card_id)
        if ok:
            self.modal.close()


class MovePicker:
    """Move this playthrough to another world or campaign. Each choice is tried first (a dry run), and what would be
    missing is shown before anything can be moved (WORLD_ERAS_PLAN.md S-5)."""

    def __init__(self, view: CampaignView, places: list) -> None:
        self.view, self.places = view, places
        self.asked, self.answer = 0, {}
        opts = "".join(f'<option value="{esc(w["id"])}">{esc(w["name"])}</option>' for w, _ in places)
        self.modal = Modal(
            '<div class="pt-form pt-pad"><h2>Move to another era</h2>'
            '<p class="pt-dim">Your story goes on there, with the same people, memories and relationships. Moving can\'t '
            'be undone from Saves, but a branch from an earlier point plays on in the old era.</p>'
            f'<label>Era<select id="mv-world">{opts}</select></label>'
            '<label>Campaign<select id="mv-scen"></select></label>'
            '<label>Day (optional)<input type="text" id="mv-on" maxlength="10" placeholder="1912-04-14"></label>'
            '<div id="mv-report"></div>'
            '<div class="pt-form-actions"><button class="pt-btn ghost" data-close="1">Cancel</button>'
            '<button class="pt-btn primary" data-move="1" disabled><i class="mdi mdi-earth-arrow-right"></i>Move it</button>'
            '</div></div>')
        p = self.modal.panel
        self.modal.listeners.on(p, "click", self._on_click)
        self.modal.listeners.on(p, "change", self._on_change)
        self._stories()

    def _get(self, name: str) -> str:
        return str(self.modal.panel.querySelector(f"#mv-{name}").value).strip()

    def _stories(self) -> None:
        stories = next((s for w, s in self.places if w["id"] == self._get("world")), [])
        self.modal.panel.querySelector("#mv-scen").innerHTML = "".join(
            f'<option value="{esc(s["id"]) if s else ""}">{esc(s["name"]) if s else "No campaign: just the era"}</option>'
            for s in stories)
        self._try()

    def _on_change(self, ev) -> None:
        if attr(ev.target, "id") == "mv-world":
            self._stories()
        elif attr(ev.target, "id") in ("mv-scen", "mv-on"):
            self._try()

    def _try(self) -> None:
        self.asked += 1
        self.answer = {}
        self.modal.panel.querySelector("[data-move]").disabled = True
        self.modal.panel.querySelector("#mv-report").innerHTML = '<span class="pt-spin"></span>'
        spawn(self._look(self.asked, self._get("world"), self._get("scen"), self._get("on")), "look at that era")

    async def _look(self, asked: int, world: str, scen: str, on: str) -> None:
        r = await Campaigns().move(self.view.cid, world, scen, on)
        if asked != self.asked or not self.modal.open:         # another choice was made meanwhile
            return
        from ui.move import report_html
        r = r if isinstance(r, dict) else {"ok": False}
        self.modal.panel.querySelector("#mv-report").innerHTML = report_html(r, self.view.data["state"].get("on") or "")
        if r.get("ok"):
            self.answer = {**r, "to": (world, scen, on)}
            self.modal.panel.querySelector("[data-move]").disabled = False

    def _on_click(self, ev) -> None:
        if closest(ev, "[data-move]") and self.answer and self.answer["to"] == tuple(
                self._get(k) for k in ("world", "scen", "on")):
            spawn(self._move(), "move the story")

    async def _move(self) -> None:
        a = self.answer
        self.modal.panel.querySelector("[data-move]").disabled = True
        # The revision of the dry run: a turn that came since is looked at again rather than moved unseen.
        r = await Campaigns().move(self.view.cid, *a["to"], False, bool(a["lore_missing"]), a["revision"])
        if failed(r, "move the story"):
            self._try()
            return
        self.modal.close()
        toast("Moved. Your story goes on there.", "success")
        self.view.scen, self.view.times = {}, {}
        await self.view.load()
        spawn(self.view.app.refresh(), "shell")


class LetIn:
    """Someone in the story learns a shared secret, by the player's own choice (SHARED_SECRETS_PLAN.md D-4)."""

    def __init__(self, view: CampaignView, fact_id: str) -> None:
        self.view, self.fact, self.busy = view, fact_id, False
        k = next((x for x in view.data.get("known") or [] if x["id"] == fact_id), None)
        if k is None:
            return
        self.modal = Modal(let_in_html(k, view.data["state"].get("cast") or {}))
        self.modal.listeners.on(self.modal.panel, "click", self._on_click)

    def _on_click(self, ev) -> None:
        if not closest(ev, "[data-tell]") or self.busy:
            return
        who = str(self.modal.panel.querySelector("#sec-who").value)
        if not who:
            toast("Choose who learns it first.", "info")
        elif self.view.streaming:
            toast("Wait until the reply is finished.", "info")
        else:
            self.busy = True
            spawn(self._tell(who), "let them in on it")

    async def _tell(self, who: str) -> None:
        name = self.view._member(who).get("display_name", "")
        try:
            r = await Campaigns().let_in(self.view.cid, who, self.fact)
        finally:
            self.busy = False
        if failed(r, "let them in on it"):
            return
        self.modal.close()
        toast(f"{name} knows it now.", "success")
        await self.view.load()


class MergePicker:
    """Two cast entries that are one person: this one goes into the one picked, which keeps
    its name and card and gains this name as another name for them."""

    def __init__(self, view: CampaignView, mid: str) -> None:
        self.view, self.mid = view, mid
        m = view._member(mid)
        cast = view.data["state"].get("cast") or {}
        rank = {"side": 0, "associate": 1, "ephemeral": 2}
        others = sorted((o for o in cast.values() if o["id"] != mid and o["role"] != "player"),
                        key=lambda o: (rank.get(o["tier"], 3), o["display_name"].lower()))
        words = set(m.get("display_name", "").lower().split())
        opts = "".join(
            f'<option value="{esc(o["id"])}"{" selected" if words & set(o["display_name"].lower().split()) and i == 0 else ""}>'
            f'{esc(o["display_name"])} ({esc(TIER_NAMES.get(o["tier"], o["tier"]))})</option>'
            for i, o in enumerate(sorted(others, key=lambda o: not (words & set(o["display_name"].lower().split())))))
        self.modal = Modal(
            f'<div class="pt-form pt-pad"><h2>Merge {esc(m.get("display_name"))} into…</h2>'
            '<p class="pt-dim">For one person who ended up in the cast twice. The one you pick keeps their '
            f'name and card, and {esc(m.get("display_name"))} becomes another name for them, so the narrator\'s '
            'tags find them. Relationships, what they know and what they remember move over. This can be '
            'undone from Saves.</p>'
            f'<label>The same person as<select id="mgp-into"><option value="">Choose…</option>{opts}</select></label>'
            '<div class="pt-form-actions"><button class="pt-btn ghost" data-close="1">Cancel</button>'
            '<button class="pt-btn primary" data-merge="1"><i class="mdi mdi-call-merge"></i>Merge</button></div></div>')
        self.modal.listeners.on(self.modal.panel, "click", self._on_click)

    def _on_click(self, ev) -> None:
        if closest(ev, "[data-merge]"):
            into = str(self.modal.panel.querySelector("#mgp-into").value)
            if not into:
                toast("Choose who they are first.", "info")
                return
            spawn(self._apply(into), "merge")

    async def _apply(self, into: str) -> None:
        name = self.view._member(self.mid).get("display_name", "")
        if await self.view._change(self.mid, "merge", into=into):
            self.modal.close()
            toast(f"{name} merged into {self.view._member(into).get('display_name', '')}.", "success")
