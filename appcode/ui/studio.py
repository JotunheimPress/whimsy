"""The Studio — create or edit a character (Ember's "Character Studio").

A full page: the form on the left in sections, a phone-shaped live preview on the right
(the profile header, the greeting bubble and the starter chips, updated as you type).
Everything the classic card editor did is here:

* fields, greetings (a repeater, not one-per-line), starters, lorebook entries;
* relationship context (power / social sliders);
* portrait and appearance;
* import a V2/V3 PNG/JSON card, duplicate, delete.

The DOM is the form's state: inputs carry ``data-f="<card field>"`` and ``collect()``
reads them at save time. Leaving with unsaved changes stores a draft in this browser
(``localStorage``) and the next visit offers to restore it — Ember's "drafts auto-restore".
"""
from __future__ import annotations

import asyncio
import json

import js
from pyodide.ffi import create_proxy

from wapyt import message

from bff.library import Library
from bff.portraits import Portraits
from bff.studio import Studio
from ui.common import (Listeners, character_deleted, ago, attr, avatar_html, beat_row, by_id, closest, csrf_token,
                       download_html, esc, failed, full_size, lore_row, person_row, portrait_url, read_beats, read_lore,
                       read_people, spawn, toast, waiting)
from ui.rating_text import HINT, RATINGS
from ui.style_pick import still_there, style_name, style_options


# The card's writing defaults (services/card_fields.REPLY_LENGTHS holds what each means;
# tests/test_batch1.py keeps the two lists in step). Stored in extensions.whimsy.writing.
REPLY_LENGTHS = [("", "Default: a short beat, or a passage in Story style"),
                 ("short", "Short: a few sentences (~60 words)"),
                 ("paragraph", "Medium: ~120 words"), ("two", "Long: ~220 words"),
                 ("passage", "Very long: ~400 words")]
START_STYLES = [("chat", "Chat style"), ("story", "Story style")]


def _wc(fields: str, limit: int, title: str) -> str:
    """A live word count for the space-separated `data-f` fields (see Studio._counts)."""
    return (f'<span class="pt-wc" data-wc="{fields}" data-limit="{limit}" title="{esc(title)}">'
            f'</span>')
PRONOUNS = [("", "she / her (default)"), ("he/him", "he / him"), ("they/them", "they / them"), ("it/its", "it / its")]
# npc_maker's Looks (PORTRAIT_PARITY_PLAN.md S-2), its labels and placeholders (npc_maker appcode/ui/studio.py)
LOOKS = [("age", "Age", "about forty"), ("hair", "Hair", "salt-grey braid"), ("eyes", "Eyes", "pale green eyes"),
         ("build", "Build", "wiry, weathered hands"), ("face", "Face", "sun-lined, a scar on the chin"),
         ("clothing", "Clothing", "an oilskin coat over a wool jumper"),
         ("setting", "Setting", "a lighthouse lamp room at dusk")]
SECTIONS = [("basics", "Basics"), ("persona", "Personality"), ("people", "People"), ("greet", "Greetings"),
            ("context", "Relationship"), ("lore", "Lorebook"), ("look", "Appearance"),
            ("advanced", "Advanced")]


def _power_label(v: float) -> str:
    v = int(v)
    if v == 0:
        return "equal footing"
    return f"{abs(v)} → {'they' if v > 0 else 'you'} hold power"


def _draw_key(card_id: str) -> str:
    return f"whimsy.drawing.{card_id}"


def _session(op: str, key: str, value: str = ""):
    """sessionStorage, per tab: a drawing being followed, so leaving the Studio doesn't lose it (npc_maker
    keeps it in its Tasks panel)."""
    try:
        store = js.window.sessionStorage
        if op == "get":
            return str(store.getItem(key) or "")
        if op == "set":
            store.setItem(key, value)
        else:
            store.removeItem(key)
    except Exception:  # noqa: BLE001 - private windows can refuse storage
        return ""
    return ""


def _draft_key(card_id: str) -> str:
    return f"whimsy.draft.{card_id or 'new'}"


def _local(op: str, key: str, value: str = ""):
    try:
        store = js.window.localStorage
        if op == "get":
            return str(store.getItem(key) or "")
        if op == "set":
            store.setItem(key, value)
        else:
            store.removeItem(key)
    except Exception:  # noqa: BLE001 - private windows can refuse storage
        return ""
    return ""


class StudioView:
    def __init__(self, app, arg: str = "") -> None:
        self.app = app
        self.card_id = arg
        self.root = None
        self.data: dict = {}
        self.lore: list = []                  # original entry dicts (unknown fields survive)
        self.portrait = ""                    # a newly picked image (data URL), not yet saved
        self.remove_portrait = False
        self.portrait_after = ""              # a chosen portrait narrative_engine hadn't shown yet (S-5)
        self.styles: dict = {}                # the project's portrait styles, once read
        self.style_id = ""                    # the one to draw in; "" is the project's default
        self.candidates: list = []            # pictures npc_maker drew, waiting to be approved (PORTRAIT_PARITY S-3)
        self.job_id = ""                      # the drawing being followed
        self.draw_request = ""                # its request_id, so a double click is one job
        self.prompt_edited = False            # the player changed the shown prompt
        self.gen_text = ""                    # the drawing's status line, kept across a re-render
        self.import_source = None             # a converted file, kept with the card on save
        self.converting = None                # the running conversion (#26)
        self.dirty = False
        self.saving = False
        self.listeners = Listeners()
        self._keep: list = []

    # --- lifecycle ---------------------------------------------------------------
    def mount(self, root) -> None:
        self.root = root
        root.innerHTML = '<div class="pt-chat-loading"><span class="pt-spin"></span></div>'
        spawn(self.load(), "studio")

    def unmount(self) -> None:
        if (self.dirty or self.saving) and self.data:      # a save still going may yet be refused
            self._save_draft()
        self.listeners.clear()
        self.root = None

    async def load(self) -> None:
        r = await Studio().load(self.card_id)
        if self.root is None:
            return
        if failed(r, "open the studio"):
            self.root.innerHTML = ('<div class="pt-page"><div class="pt-empty">That cast member could not be '
                                   'opened. <a href="#/discover">Back to Cast</a></div></div>')
            return
        self.data = r
        book = r["card"].get("character_book") or {}
        self.lore = [dict(e) for e in (book.get("entries") or [])]
        self.render()
        self._offer_draft()
        if r["card"].get("can_draw"):
            spawn(self.load_candidates(), "portrait candidates")
            spawn(self.load_styles(), "portrait styles")
            kept = _session("get", _draw_key(self.card_id))
            if kept and not self.job_id:            # a drawing still going when the Studio was left: follow it
                try:
                    self.job_id, self.draw_request = (str(x) for x in json.loads(kept))
                except (ValueError, TypeError):
                    _session("del", _draw_key(self.card_id))
                else:
                    spawn(self._follow_job(), "follow the drawing")

    # --- render ------------------------------------------------------------------
    def render(self) -> None:
        c = self.data["card"]
        new = self.data["is_new"]
        title = "New <em>cast member</em>" if new else f"Edit <em>{esc(c['name'])}</em>"
        head_btns = []
        if new:
            head_btns.append('<button class="pt-btn" data-act="ai" title="The AI asks about the character, one '
                             'question at a time, and can read your notes"><i class="mdi mdi-creation"></i>'
                             'Make one with AI</button>')
            head_btns.append('<label class="pt-btn" title="A character card (PNG or JSON), or any character '
                             'file: JSON in another shape, plain text or Markdown is converted by the model">'
                             '<i class="mdi mdi-file-import-outline"></i>Import card'
                             '<input type="file" id="st-import" accept=".png,.json,.txt,.md,application/json,'
                             'image/png,text/plain,text/markdown" hidden></label>')
        else:
            head_btns += ['<button class="pt-btn" data-act="duplicate"><i class="mdi mdi-content-duplicate"></i>Duplicate</button>',
                          '<button class="pt-btn danger" data-act="delete"><i class="mdi mdi-delete-outline"></i>Delete</button>']
        looks = bool(self.data["card"].get("npc_maker"))
        nav = "".join(f'<a class="pt-pill" href="#sec-{k}" data-jump="{k}">{"Looks" if k == "look" and looks else label}</a>'
                      for k, label in SECTIONS)
        self.root.innerHTML = (
            '<div class="pt-page pt-studio">'
            '<div class="pt-studio-head"><div><div class="pt-kicker">Cast studio</div>'
            f'<h1 class="pt-h1">{title}</h1></div>'
            f'<div class="pt-studio-headbtns">{"".join(head_btns)}</div></div>'
            '<div id="st-draft"></div>'
            f'<nav class="pt-pills pt-studio-nav">{nav}</nav>'
            '<div class="pt-studio-grid">'
            f'<div class="pt-studio-form" id="st-form">{self._form_html()}</div>'
            '<aside class="pt-studio-side"><div class="pt-phone" id="st-preview"></div></aside>'
            '</div>'
            '<div class="pt-studio-bar"><span class="pt-dim" id="st-status"></span><span class="pt-flex"></span>'
            '<button class="pt-btn ghost" data-act="cancel">Cancel</button>'
            + ('<button class="pt-btn" data-act="save">Create</button>'
               '<button class="pt-btn primary" data-act="save-chat"><i class="mdi mdi-message-plus-outline"></i>Create &amp; chat</button>'
               if new else
               '<button class="pt-btn primary" data-act="save"><i class="mdi mdi-content-save-outline"></i>Save</button>')
            + '</div></div>')
        form = by_id("st-form")
        self.listeners.on(self.root, "click", self._on_click)
        self.listeners.on(form, "input", self._on_input)
        self.listeners.on(form, "change", self._on_change)
        if by_id("st-import"):
            self.listeners.on(by_id("st-import"), "change", lambda _e: spawn(self._import(), "import"))
        self._render_preview()
        self._counts()
        self._show_styles()

    # Small field builders. Every value is escaped; data-f names the card field.
    @staticmethod
    def _inp(label: str, f: str, value, hint: str = "", ph: str = "") -> str:
        return (f'<label class="pt-field"><span>{label}</span>'
                f'<input type="text" data-f="{f}" value="{esc(value or "")}" placeholder="{esc(ph)}">'
                + (f'<small>{hint}</small>' if hint else "") + '</label>')

    @staticmethod
    def _area(label: str, f: str, value, rows: int = 3, hint: str = "", ph: str = "") -> str:
        return (f'<label class="pt-field"><span>{label}</span>'
                f'<textarea data-f="{f}" rows="{rows}" placeholder="{esc(ph)}">{esc(value or "")}</textarea>'
                + (f'<small>{hint}</small>' if hint else "") + '</label>')

    @staticmethod
    def _sel(label: str, f: str, options: list, value, hint: str = "") -> str:
        opts = "".join(f'<option value="{esc(v)}"{" selected" if str(v) == str(value or "") else ""}>{esc(t)}</option>'
                       for v, t in options)
        return (f'<label class="pt-field"><span>{label}</span><select data-f="{f}">{opts}</select>'
                + (f'<small>{hint}</small>' if hint else "") + '</label>')

    def _form_html(self) -> str:
        c = self.data["card"]
        new = self.data["is_new"]
        portrait = ""
        if c.get("has_portrait") and not new:
            portrait = portrait_url(c["id"], c.get("updated_at", ""))
        sec = []
        # --- basics
        sec.append(
            '<section class="pt-sec" id="sec-basics"><h2>Basics</h2>'
            '<div class="pt-portrait-row">'
            f'<div class="pt-portrait-pick" id="st-portrait">{avatar_html(c.get("name") or "?", portrait, 96)}</div>'
            '<div class="pt-portrait-btns">'
            '<label class="pt-btn small"><i class="mdi mdi-image-plus"></i>Choose portrait'
            '<input type="file" id="st-portrait-file" accept="image/*" hidden></label>'
            f'<button class="pt-btn small ghost" data-act="remove-portrait"{"" if portrait else " hidden"}>Remove</button>'
            + download_html(c.get("name") or "", portrait)
            + '<small class="pt-dim">Shown on cards and in chat. Stored as PNG.'
            + (' Generate one under Looks.' if c.get("npc_maker") else "") + '</small>'
            '</div></div>'
            + '<div class="pt-row2">'
            + self._inp("Name", "name", c.get("name"), ph="Who are they?")
            + self._inp("Nickname", "nickname", c.get("nickname"))
            + '</div>'
            + self._inp("Tagline", "creator_notes", c.get("creator_notes"),
                        "One line under their name on cards and the profile (the card's creator notes).",
                        "Noir detective who reads you instantly")
            + self._inp("Tags", "tags", ", ".join(c.get("tags") or []), "Comma separated — they become filters on the Cast screen.")
            + '<div class="pt-row2">'
            + self._sel("Pronouns", "pronouns",
                        PRONOUNS + ([(c["pronouns"], c["pronouns"])] if c.get("pronouns") and c["pronouns"] not in dict(PRONOUNS) else []),
                        c.get("pronouns") or "",
                        "How the app writes <i>about</i> them (relationship and boundary text).")
            + '</div></section>')
        # --- personality
        sec.append(
            '<section class="pt-sec" id="sec-persona"><h2>Personality <small>use {{char}} and {{user}}</small></h2>'
            + self._area("Description", "description", c.get("description"), 6,
                         "The persistent definition: who they are, history, manner. "
                         + _wc("description personality", 500,
                               "Description and personality together: under 500 words is best; "
                               "put extra detail in the Lorebook."))
            + self._area("Personality", "personality", c.get("personality"), 2, ph="warm, observant, dry humour")
            + self._area("Situation", "scenario", c.get("scenario"), 2, "The current situation or setting.")
            + self._area("Example dialogue", "mes_example", c.get("mes_example"), 4,
                         "Often the best way to shape how {{char}} speaks: a few short exchanges in "
                         "their voice. &lt;START&gt; blocks, as in SillyTavern.",
                         "<START>\n{{user}}: Where are we headed?\n{{char}}: *She doesn't look up "
                         "from the map.* \"Somewhere the law isn't.\"")
            + self._area("Writing reminder", "post_history_instructions",
                         c.get("post_history_instructions"), 2,
                         "A short note read just before every reply: the strongest control over "
                         "how replies are written. Keep it brief. "
                         + _wc("post_history_instructions", 100, "Under 100 words works best."),
                         "Be vivid and sensory. Keep {{char}}'s dry humour. Never speak for {{user}}.")
            + '<div class="pt-row2">'
            + self._sel("Reply length", "w_reply_length", REPLY_LENGTHS,
                        c.get("w_reply_length") or "",
                        "How long {{char}}'s replies are in every chat.")
            + self._sel("New chats start in", "w_start_style", START_STYLES,
                        c.get("w_start_style") or "chat",
                        "Story style can still be switched per chat.")
            + '</div></section>')
        # --- people (#28)
        sec.append(
            '<section class="pt-sec" id="sec-people"><h2>People <small>the others in their life, up to twenty</small></h2>'
            '<p class="pt-dim pt-lore-tip">Family, friends, rivals, crew. Their names are always in the prompt, so the '
            'narrator brings them in instead of strangers; the line about them comes in when they\'re mentioned.</p>'
            f'<div class="pt-rep" id="st-people">{"".join(person_row(p) for p in c.get("people") or [])}</div>'
            '<button class="pt-btn small" data-act="add-person"><i class="mdi mdi-plus"></i>Add a person</button>'
            '</section>')
        # --- greetings + starters
        greets = [c.get("first_mes") or ""] + list(c.get("alternate_greetings") or [])
        sec.append(
            '<section class="pt-sec" id="sec-greet"><h2>Greetings <small>how a chat opens</small></h2>'
            f'<div class="pt-rep" id="st-greets">{"".join(self._greet_row(g, i) for i, g in enumerate(greets))}</div>'
            '<button class="pt-btn small" data-act="add-greet"><i class="mdi mdi-plus"></i>Add an alternate greeting</button>'
            '<h3 class="pt-sub">Conversation starters <small>the "Try saying" chips, up to six</small></h3>'
            f'<div class="pt-rep" id="st-starters">{"".join(self._starter_row(s) for s in c.get("starters") or [])}</div>'
            '<button class="pt-btn small" data-act="add-starter"><i class="mdi mdi-plus"></i>Add a starter</button>'
            '<h3 class="pt-sub">Scene buttons <small>one-click moments in this character\'s '
            'chats, beside the built-in ones, up to six</small></h3>'
            '<p class="pt-dim pt-lore-tip">Each button goes to the narrator, the character (as the note for '
            'their next turn) or you (Write for me). "Put in the box" lets you finish it first: '
            'write <code>&lt;who&gt;</code> where a detail goes, and it is selected for you to type over.</p>'
            f'<div class="pt-rep" id="st-beats">{"".join(self._beat_row(b) for b in c.get("scene_beats") or [])}</div>'
            '<button class="pt-btn small" data-act="add-beat"><i class="mdi mdi-plus"></i>Add a scene button</button>'
            '</section>')
        # --- relationship context
        power = float(c.get("power_dynamic") or 0)
        social = float(c.get("social_acceptance") if c.get("social_acceptance") is not None else 50)
        sec.append(
            '<section class="pt-sec" id="sec-context"><h2>Relationship context</h2>'
            '<div id="st-context-on">'
            '<label class="pt-field"><span>Power dynamic · <b id="st-power-val">' + esc(_power_label(power)) + '</b></span>'
            f'<input type="range" data-f="power_dynamic" min="-100" max="100" step="5" value="{power:g}">'
            '<small>◀ you hold power · centre = equal footing · they hold power ▶. Either way slows intimacy and adds caution — never compliance.</small></label>'
            '<label class="pt-field"><span>Social acceptance · <b id="st-social-val">' + f"{social:g}" + '</b></span>'
            f'<input type="range" data-f="social_acceptance" min="0" max="100" step="5" value="{social:g}">'
            '<small>0 = taboo or stigmatised · 100 = fully accepted.</small></label>'
            + self._sel("Content rating", "w_content_rating", RATINGS, c.get("w_content_rating") or "", HINT) +
            '</div></section>')
        # --- lorebook
        sec.append(
            '<section class="pt-sec" id="sec-lore"><h2>Lorebook <small>injected when a key appears in the chat</small></h2>'
            '<p class="pt-dim pt-lore-tip">Each entry is read on its own, so make it one short, self-contained fact that '
            'names its subject: “Mira\'s brother Tomas runs the harbour tavern”, not “He has a brother”. '
            'An entry with no trigger keys is found by meaning: it comes in when the chat is about its '
            'subject, in any words.</p>'
            f'<div class="pt-rep" id="st-lore">{"".join(self._lore_row(e, i) for i, e in enumerate(self.lore))}</div>'
            '<button class="pt-btn small" data-act="add-lore"><i class="mdi mdi-plus"></i>Add an entry</button>'
            '</section>')
        # --- appearance
        if c.get("npc_maker"):                   # as npc_maker's Looks (PORTRAIT_PARITY_PLAN.md S-2)
            look = c.get("look") or {}
            sec.append('<section class="pt-sec" id="sec-look"><h2>Looks <small>what a portrait is drawn from</small></h2>'
                       + self._area("Appearance", "appearance", c.get("appearance"), 2,
                                    "How they look, in a line or two.", "silver-haired archivist, round glasses, cardigan")
                       + '<div class="pt-row2">'
                       + "".join(f'<label class="pt-field"><span>{label}</span><input type="text" data-look="{k}" '
                                 f'value="{esc(look.get(k) or "")}" placeholder="{esc(ph)}" maxlength="200"></label>'
                                 for k, label, ph in LOOKS)
                       + '</div><p class="pt-dim">Clothing and setting left empty come from the portrait '
                       'style. The description, lore and secrets never go into a portrait.</p>'
                       + self._draw_html(new)
                       + '</section>')
        else:
            sec.append('<section class="pt-sec" id="sec-look"><h2>Appearance</h2>'
                       + self._area("Appearance", "appearance", c.get("appearance"), 2,
                                    "How they look, in a line or two.", "silver-haired archivist, round glasses, cardigan")
                       + '</section>')
        # --- advanced
        sec.append(
            '<section class="pt-sec" id="sec-advanced"><h2>Advanced</h2>'
            + self._area("System prompt", "system_prompt", c.get("system_prompt"), 3,
                         "Replaces the built-in roleplay prompt entirely.")
            + '<div class="pt-row2">'
            + self._inp("Creator", "creator", c.get("creator"))
            + self._inp("Version", "character_version", c.get("character_version"))
            + '</div></section>')
        return "".join(sec)

    @staticmethod
    def _greet_row(text: str, i: int) -> str:
        label = "First message" if i == 0 else f"Alternate {i}"
        rm = '' if i == 0 else '<button class="pt-mbtn" data-rm="1" title="Remove"><i class="mdi mdi-close"></i></button>'
        return (f'<div class="pt-rep-row" data-rep="greet"><div class="pt-rep-head"><span>{label}</span>{rm}</div>'
                f'<textarea rows="3" data-greet="1">{esc(text)}</textarea></div>')

    @staticmethod
    def _starter_row(text: str) -> str:
        return ('<div class="pt-rep-row inline" data-rep="starter">'
                f'<input type="text" data-starter="1" value="{esc(text)}" placeholder="Read me like a case file">'
                '<button class="pt-mbtn" data-rm="1" title="Remove"><i class="mdi mdi-close"></i></button></div>')

    _beat_row = staticmethod(beat_row)
    _lore_row = staticmethod(lore_row)

    async def _post_form(self, url: str, form) -> dict:
        """A multipart POST to one of the plain upload routes, with the CSRF header."""
        opts = js.Object.new()
        opts.method = "POST"
        opts.credentials = "same-origin"
        opts.body = form
        headers = js.Object.new()
        setattr(headers, "X-CSRF-Token", csrf_token())
        opts.headers = headers
        try:
            resp = await js.fetch(url, opts)
            body = json.loads(str(await resp.text()) or "{}")
        except Exception as exc:  # noqa: BLE001
            return {"_error": str(exc)}
        if not resp.ok:
            return {"_error": body.get("detail") or f"HTTP {resp.status}"}
        return body

    # --- import ----------------------------------------------------------------------
    async def _import(self) -> None:
        inp = by_id("st-import")
        if not inp or not inp.files.length:
            return
        file = inp.files.item(0)
        fd = js.FormData.new()
        fd.append("file", file)
        r = await self._post_form("/pmedia/import", fd)
        if r.get("convert"):
            # Not a standard card: the model rewrites it, and it opens here unsaved.
            text = str(await file.text())
            inp.value = ""
            await self._convert(text, str(file.name))
            return
        inp.value = ""
        if r.get("_error"):
            toast(f"Import failed: {r['_error']}", "error", 8000)
            return
        toast(f"Imported {r.get('name')}.", "success")
        await self.app.refresh()
        self.app.go(f"create/{r['id']}")

    async def _convert(self, text: str, name: str) -> None:
        """Convert a non-standard character file with the model (#26) and open the result
        as an unsaved card: the person checks it, then saves."""
        if self.converting:
            return
        box = by_id("st-draft")
        box.innerHTML = ('<div class="pt-banner" id="st-convert"><span class="pt-spin"></span>'
                         f'<span>{esc(name)} isn\'t a standard card, so the model is rewriting it '
                         'for Whimsy. This takes about a minute. <b id="st-convert-s"></b></span>'
                         '<button class="pt-btn small ghost" data-act="stop-convert">Stop</button></div>')
        card, source, error = None, None, ""
        stream = Studio().convert(text, name)
        self.converting, self.stop_convert = stream, False
        try:
            async for ev in stream:
                if self.stop_convert:
                    error = "stopped"
                    break
                if not isinstance(ev, dict):
                    continue
                if "progress" in ev and by_id("st-convert-s"):
                    by_id("st-convert-s").textContent = f'{ev["progress"]} s'
                elif "error" in ev:
                    error = str(ev["error"])
                elif ev.get("done"):
                    card, source = ev["card"], ev.get("source")
        except asyncio.CancelledError:
            error = "stopped"
        finally:
            self.converting = None
            try:
                await stream.aclose()
            except Exception:  # noqa: BLE001
                pass
        if self.root is None:
            return
        if card is None:
            box.innerHTML = ""
            if error == "stopped":
                toast("Conversion stopped.", "info")
            else:
                toast(f"Could not convert {name}: {error or 'no answer'}", "error", 9000)
            return
        self.data["card"] = card
        book = card.get("character_book") or {}
        self.lore = [dict(e) for e in (book.get("entries") or [])]
        self.import_source = source
        self.listeners.clear()
        self.render()
        self._mark_dirty()
        by_id("st-draft").innerHTML = (
            '<div class="pt-banner"><i class="mdi mdi-auto-fix"></i>'
            f'<span>Converted from {esc(name)} by the model. Check each section (the lorebook and '
            'example dialogue were copied as they were), then Save. Nothing is saved until you do.</span>'
            '</div>')

    # --- collect + preview ------------------------------------------------------------
    def _field(self, f: str) -> str:
        el = self.root.querySelector(f'[data-f="{f}"]') if self.root else None
        return str(el.value) if el else ""

    def collect(self) -> dict:
        fields = {}
        for el in self.root.querySelectorAll("[data-f]"):
            fields[attr(el, "data-f")] = str(el.value)
        fields["tags"] = [t.strip() for t in fields.get("tags", "").split(",") if t.strip()]
        for k in ("power_dynamic", "social_acceptance"):
            if k in fields:
                fields[k] = float(fields[k] or 0)
        greets = [str(t.value) for t in self.root.querySelectorAll("[data-greet]")]
        fields["first_mes"] = greets[0] if greets else ""
        fields["alternate_greetings"] = [g for g in greets[1:] if g.strip()]
        starters = [str(s.value).strip() for s in self.root.querySelectorAll("[data-starter]") if str(s.value).strip()]
        lore = read_lore(self.root, self.lore)
        beats = read_beats(self.root)
        out = {"fields": fields, "starters": starters, "lore": lore, "beats": beats,
               "people": read_people(self.root)}
        if self.data["card"].get("npc_maker"):
            out["look"] = {attr(el, "data-look"): str(el.value) for el in self.root.querySelectorAll("[data-look]")}
        return out

    def _render_preview(self) -> None:
        box = by_id("st-preview")
        if not box:
            return
        c = self.data["card"]
        name = self._field("name").strip() or "Unnamed"
        tagline = self._field("creator_notes").strip() or self._field("personality").strip()
        persona = ((self.app.shell or {}).get("persona") or {}).get("name") or "you"
        greet_el = self.root.querySelector("[data-greet]")
        greeting = str(greet_el.value) if greet_el else ""
        greeting = greeting.replace("{{char}}", name).replace("{{user}}", persona)
        url = self._preview_url()
        from ui.chat import md

        starters = [str(s.value).strip() for s in self.root.querySelectorAll("[data-starter]") if str(s.value).strip()]
        chips = "".join(f'<span class="pt-sug">{esc(s)}</span>' for s in starters[:4])
        box.innerHTML = (
            '<div class="pt-phone-notch"></div>'
            '<div class="pt-phone-head">' + avatar_html(name, url, 40)
            + f'<div><b>{esc(name)}</b><span>{esc(tagline[:80])}</span></div></div>'
            '<div class="pt-phone-body">'
            + (f'<div class="pt-msg char">{avatar_html(name, url, 26, "pt-msg-ava")}<div class="pt-msg-col">'
               f'<div class="pt-msg-head">{esc(name)}</div><div class="pt-bubble">{md(greeting)}</div></div></div>'
               if greeting.strip() else '<p class="pt-dim pt-phone-empty">Write a first message to see how a chat opens.</p>')
            + '</div>'
            + (f'<div class="pt-phone-chips">{chips}</div>' if chips else "")
            + f'<div class="pt-phone-input">Message {esc(name)}…<i class="mdi mdi-send"></i></div>')
        pick = by_id("st-portrait")
        if pick:
            pick.innerHTML = avatar_html(name, url, 96)

    # --- portraits drawn by npc_maker: its Studio panel (PORTRAIT_PARITY_PLAN.md S-3; NPC_MAKER_PLAN.md D-11) --
    @staticmethod
    def _draw_html(new: bool) -> str:
        """The prompt, Generate portraits and the candidates, as npc_maker's: drawn from the saved character;
        nothing changes until one is approved."""
        if new:
            return '<p class="pt-dim">Save the character first to generate portraits.</p>'
        opts = "".join(f'<option value="{n}"{" selected" if n == 2 else ""}>{n}</option>' for n in range(1, 5))
        return ('<button class="pt-btn small" data-act="prompt-preview"><i class="mdi mdi-text-search"></i>'
                'Show the portrait prompt</button>'
                '<textarea class="pt-prompt" id="st-prompt" rows="8" hidden '
                'title="Edit it to draw from your words; the edit is kept with the pictures, not the character">'
                '</textarea>'
                '<p class="pt-dim" id="st-negative" hidden></p>'
                '<div class="pt-gen"><label class="pt-gen-count">Pictures <select id="st-gen-count">'
                f'{opts}</select></label>'
                '<label class="pt-gen-count pt-gen-style">Style <select id="st-gen-style">'
                f'{style_options({})}</select></label>'
                '<button class="pt-btn small primary" data-act="draw"><i class="mdi mdi-image-auto-adjust"></i>'
                'Generate portraits</button>'
                '<span class="pt-dim" id="st-gen-status"></span>'
                '<button class="pt-btn small ghost" data-act="draw-cancel" hidden>Cancel</button></div>'
                '<div class="pt-cands" id="st-cands"></div>')

    # --- the style to draw in --------------------------------------------------------------
    async def load_styles(self) -> None:
        r = await Portraits().templates()
        if self.root is None or not r.get("ok"):              # the picker keeps the default, which still draws
            return
        self.styles = r
        self.style_id = still_there(r, self.style_id)
        self._show_styles()
        self._render_candidates()                              # they say which style they were drawn in

    def _show_styles(self) -> None:
        box = by_id("st-gen-style")
        if box is not None:
            box.innerHTML = style_options(self.styles, self.style_id)
            box.value = self.style_id

    def _pick_style(self, value: str) -> None:
        self.style_id = value
        box = by_id("st-prompt")
        if box is None or box.hidden:
            return
        if self.prompt_edited:
            toast("Your own prompt is kept. Press Show the portrait prompt for this style's.", "info", 6000)
        else:
            spawn(self._prompt_preview(), "portrait prompt")

    async def load_candidates(self) -> None:
        if self.data.get("is_new") or self.root is None:
            return
        r = await Studio().candidates(self.card_id)
        if self.root is None or not r.get("ok"):
            return
        self.candidates = r["candidates"]
        self._render_candidates()

    def _drawn_in(self, c: dict) -> str:
        name = style_name(self.styles, c.get("template_id") or "")
        return f'<span class="pt-cand-style" title="{esc(name)}">{esc(name)}</span>' if name else ""

    def _render_candidates(self) -> None:
        box = by_id("st-cands")
        if box is None:
            return
        name = esc(self.data["card"].get("name") or "")
        box.innerHTML = "".join(
            f'<figure class="pt-cand{" on" if c.get("approved_at") else ""}" data-cand="{esc(c["id"])}">'
            f'<a href="{esc(c["url"])}" target="_blank" rel="noopener" title="{esc(c["family"])} · seed {c["seed"]}. '
            'Open it full size">'
            f'<img src="{esc(c["url"])}?size=small" alt="A portrait of {name}" loading="lazy"></a>'
            + self._drawn_in(c) + '<figcaption>'
            + ('<span class="pt-dim"><i class="mdi mdi-check"></i>Approved</span>' if c.get("approved_at") else
               '<button class="pt-btn small primary" data-act="cand-approve">Approve</button>')
            + '<button class="pt-btn small ghost" data-act="cand-discard" title="Throw it away">'
              '<i class="mdi mdi-delete-outline"></i></button></figcaption></figure>'
            for c in self.candidates)

    def _after_render(self) -> None:
        """What render() rebuilds empty: the kept candidates and a drawing's status."""
        if self.candidates:
            self._render_candidates()
        if self.job_id:
            self._gen_status(self.gen_text or "Waiting…", True)

    def _gen_status(self, text: str, running: bool) -> None:
        self.gen_text = text
        st, stop, go = by_id("st-gen-status"), self.root.querySelector('[data-act="draw-cancel"]'), \
            self.root.querySelector('[data-act="draw"]')
        if st:
            st.textContent = text
        if stop:
            stop.hidden = not running
        if go:
            go.disabled = running

    async def _draw(self) -> None:
        if self.job_id:
            return
        if self.dirty or not self.card_id:
            # Drawn from the saved character, so unsaved edits are saved first, as npc_maker does.
            if not await self._save(quiet=True) or not self.card_id:
                return
        box = by_id("st-prompt")
        prompt = str(box.value) if box is not None and not box.hidden and self.prompt_edited else ""
        count = int(by_id("st-gen-count").value or 2)
        self.draw_request = self.draw_request or f"{self.card_id}.{js.Date.now()}"
        self._gen_status("Starting…", True)
        r = await Studio().draw_portraits(self.card_id, count, prompt, self.draw_request, self.style_id)
        if self.root is None:
            return
        if failed(r, "start drawing"):
            self.draw_request = ""
            self._gen_status("", False)
            return
        self.job_id = r["job_id"]
        _session("set", _draw_key(self.card_id), json.dumps([self.job_id, self.draw_request]))
        await self._follow_job()

    async def _follow_job(self) -> None:
        while self.root is not None and self.job_id:
            r = await Studio().portrait_job(self.card_id, self.job_id)
            if self.root is None:
                return
            if not r.get("ok"):
                self.job_id, self.draw_request = "", ""
                _session("del", _draw_key(self.card_id))
                self._gen_status("", False)
                if not r.get("not_found"):          # a kept job npc_maker no longer has: nothing to say
                    failed(r, "follow the drawing")
                return
            if r["state"] in ("queued", "running"):
                self._gen_status(waiting(r) + "…", True)
                await asyncio.sleep(1)
                continue
            self.job_id, self.draw_request = "", ""
            _session("del", _draw_key(self.card_id))
            if r["state"] == "done":
                self._gen_status(f'{len(r["candidates"])} new. Approve one to use it.'
                                 + (f' ({r["note"]}.)' if r.get("note") else ""), False)
            elif r["state"] == "cancelled":
                self._gen_status("Stopped.", False)
            else:
                self._gen_status("", False)
                toast(f'Could not draw: {r.get("error") or r["state"]}', "error", 9000)
            await self.load_candidates()

    async def _cancel_draw(self) -> None:
        r = await Studio().cancel_portraits(self.job_id)
        if self.root is not None:
            failed(r, "stop the drawing")
        # _follow_job sees the job's end and says "Stopped."

    async def _approve(self, candidate_id: str) -> None:
        for b in self.root.querySelectorAll('[data-act="cand-approve"]'):
            b.disabled = True
        r = await Studio().use_portrait(self.card_id, candidate_id)
        if self.root is None:
            return
        if failed(r, "use that portrait"):
            for b in self.root.querySelectorAll('[data-act="cand-approve"]'):
                b.disabled = False
            return
        c = self.data["card"]
        self.portrait_after = "" if r.get("seen") else str(r.get("updated_at") or "")
        c["has_portrait"], c["updated_at"] = True, r.get("updated_at") or c.get("updated_at", "")
        self.portrait, self.remove_portrait = "", False
        rm = self.root.querySelector('[data-act="remove-portrait"]')
        if rm:
            rm.hidden = False
        full = self.root.querySelector("[data-fullsize]")
        if full:
            full.href, full.hidden = full_size(portrait_url(c["id"], c["updated_at"])), False
        self._render_preview()
        toast("That's the portrait now." if r.get("seen") else
              "That's the portrait now. It may take a moment to show everywhere.", "success")
        await self.load_candidates()

    async def _discard(self, candidate_id: str) -> None:
        r = await Studio().discard_portrait(candidate_id)
        if self.root is not None and not failed(r, "throw it away"):
            await self.load_candidates()

    async def _prompt_preview(self) -> None:
        data = self.collect()
        style = self.style_id
        r = await Studio().portrait_prompt(self.card_id, data["fields"], data.get("look") or {}, style)
        if self.root is None or style != self.style_id or failed(r, "show the portrait prompt"):   # another was picked since
            return
        box = by_id("st-prompt")
        box.value = r["positive"]
        box.hidden = False
        self.prompt_edited = False
        neg = by_id("st-negative")
        neg.textContent = ("Negative: " + r["negative"]) if r.get("negative") else ""
        neg.hidden = not r.get("negative")

    def _preview_url(self) -> str:
        """The picture the card will show once saved, given the unsaved choices."""
        c = self.data["card"]
        if self.portrait:
            return self.portrait
        if not self.data["is_new"] and not self.remove_portrait and c.get("has_portrait"):
            return portrait_url(c["id"], c.get("updated_at", ""))
        return ""

    # --- drafts ------------------------------------------------------------------------
    def _mark_dirty(self) -> None:
        self.dirty = True
        st = by_id("st-status")
        if st:
            st.textContent = "Unsaved changes"

    def _save_draft(self) -> None:
        try:
            data = self.collect()
        except Exception:  # noqa: BLE001 - a half-torn-down DOM
            return
        data["at"] = str(js.Date.new().toISOString())
        _local("set", _draft_key(self.card_id), json.dumps(data))

    def _offer_draft(self) -> None:
        raw = _local("get", _draft_key(self.card_id))
        if not raw:
            return
        try:
            draft = json.loads(raw)
        except ValueError:
            _local("del", _draft_key(self.card_id))
            return
        self._draft = draft
        by_id("st-draft").innerHTML = (
            '<div class="pt-banner"><i class="mdi mdi-history"></i>'
            f'<span>You left unsaved changes here {esc(ago(draft.get("at", "")))} ago.</span>'
            '<button class="pt-btn small primary" data-act="restore">Restore</button>'
            '<button class="pt-btn small ghost" data-act="discard">Discard</button></div>')

    def _restore_draft(self) -> None:
        d = getattr(self, "_draft", None) or {}
        f = d.get("fields") or {}
        card = self.data["card"]
        for key, value in f.items():
            if key not in ("first_mes", "alternate_greetings", "tags"):
                card[key] = value
        tags = f.get("tags") or []
        card["tags"] = tags if isinstance(tags, list) else [t.strip() for t in str(tags).split(",") if t.strip()]
        card["first_mes"] = f.get("first_mes", card.get("first_mes"))
        card["alternate_greetings"] = f.get("alternate_greetings", card.get("alternate_greetings"))
        card["starters"] = d.get("starters", card.get("starters"))
        card["scene_beats"] = d.get("beats", card.get("scene_beats"))
        card["people"] = d.get("people", card.get("people"))
        card["look"] = d.get("look", card.get("look"))
        self.lore = d.get("lore", self.lore)
        self.listeners.clear()
        self.render()
        self._after_render()
        self._mark_dirty()
        _local("del", _draft_key(self.card_id))
        toast("Draft restored — Save to keep it.", "success")

    # --- events --------------------------------------------------------------------------
    def _on_input(self, ev) -> None:
        t = ev.target
        if t.id == "st-prompt":
            self.prompt_edited = True               # the player's words, kept with the pictures, not the card
            return
        if t.id in ("st-gen-count", "st-gen-style"):          # how to draw: not part of the character
            return
        f = attr(t, "data-f")
        if f == "power_dynamic":
            by_id("st-power-val").textContent = _power_label(float(t.value))
        elif f == "social_acceptance":
            by_id("st-social-val").textContent = str(t.value)
        self._mark_dirty()
        if f in ("description", "personality", "post_history_instructions"):
            self._counts()
        if f in ("name", "creator_notes", "personality") or t.hasAttribute("data-greet") or t.hasAttribute("data-starter"):
            self._render_preview()

    def _counts(self) -> None:
        """Word counts under the fields that have a sensible length (Perchance's advice:
        description under ~500 words, the reminder under ~100)."""
        if self.root is None:
            return
        for el in self.root.querySelectorAll("[data-wc]"):
            n = 0
            for f in attr(el, "data-wc").split():
                box = self.root.querySelector(f'[data-f="{f}"]')
                if box:
                    n += len(str(box.value).split())
            limit = int(attr(el, "data-limit") or 0)
            el.textContent = f"{n} / ~{limit} words" if n else ""
            el.classList.toggle("over", bool(limit) and n > limit)

    def _on_change(self, ev) -> None:
        t = ev.target
        if t.id == "st-portrait-file":
            self._pick_portrait(t)
        elif t.id == "st-gen-style":
            self._pick_style(str(t.value))

    def _pick_portrait(self, inp) -> None:
        if not inp.files.length:
            return
        reader = js.FileReader.new()

        def loaded(*_):
            self.portrait = str(reader.result)
            self.remove_portrait = False
            rm = self.root.querySelector('[data-act="remove-portrait"]')
            if rm:
                rm.hidden = False
            self._mark_dirty()
            self._render_preview()
        proxy = create_proxy(loaded)
        self._keep.append(proxy)
        reader.addEventListener("load", proxy)
        reader.readAsDataURL(inp.files.item(0))

    def _on_click(self, ev) -> None:
        jump = closest(ev, "[data-jump]")
        if jump:
            ev.preventDefault()
            target = by_id(f"sec-{attr(jump, 'data-jump')}")
            if target:
                target.scrollIntoView(js.JSON.parse('{"behavior":"smooth","block":"start"}'))
            return
        rm = closest(ev, "[data-rm]")
        if rm:
            ev.preventDefault()
            rm.closest(".pt-rep-row").remove()
            self._renumber_greets()
            self._mark_dirty()
            self._render_preview()
            return
        act = closest(ev, "[data-act]")
        if not act:
            return
        ev.preventDefault()
        which = attr(act, "data-act")
        if which == "ai":
            from ui.creator import start_ai
            spawn(start_ai(self.app, "character"), "make a cast member with AI")
            return
        if which == "add-greet":
            box = by_id("st-greets")
            box.insertAdjacentHTML("beforeend", self._greet_row("", box.children.length))
            box.lastElementChild.querySelector("textarea").focus()
        elif which == "add-starter":
            box = by_id("st-starters")
            if box.children.length >= 6:
                toast("Six starters at most — the chip row has room for that many.", "info")
                return
            box.insertAdjacentHTML("beforeend", self._starter_row(""))
            box.lastElementChild.querySelector("input").focus()
        elif which == "add-person":
            box = by_id("st-people")
            if box.children.length >= 20:
                toast("Twenty people at most.", "info")
                return
            box.insertAdjacentHTML("beforeend", person_row({}))
            box.lastElementChild.querySelector("input").focus()
            self._mark_dirty()
        elif which == "add-beat":
            box = by_id("st-beats")
            if box.children.length >= 6:
                toast("Six scene buttons at most.", "info")
                return
            box.insertAdjacentHTML("beforeend", self._beat_row({}))
            box.lastElementChild.querySelector("input").focus()
        elif which == "add-lore":
            box = by_id("st-lore")
            box.insertAdjacentHTML("beforeend", self._lore_row({}, -1))
            box.lastElementChild.querySelector("input").focus()
            self._mark_dirty()
        elif which == "remove-portrait":
            self.portrait = ""
            self.remove_portrait = True
            act.hidden = True
            self._mark_dirty()
            self._render_preview()
        elif which == "prompt-preview":
            spawn(self._prompt_preview(), "portrait prompt")
        elif which == "draw":
            spawn(self._draw(), "draw portraits")
        elif which == "draw-cancel" and self.job_id:
            spawn(self._cancel_draw(), "stop drawing")
        elif which in ("cand-approve", "cand-discard"):
            cid = attr(act.closest("[data-cand]"), "data-cand")
            spawn(self._approve(cid) if which == "cand-approve" else self._discard(cid), "portrait candidate")
        elif which in ("save", "save-chat"):
            spawn(self._save(chat=which == "save-chat"), "save")
        elif which == "cancel":
            spawn(self._cancel(), "cancel")
        elif which == "duplicate":
            spawn(self._duplicate(), "duplicate")
        elif which == "delete":
            spawn(self._delete(), "delete")
        elif which == "stop-convert":
            self.stop_convert = True
            act.disabled = True
        elif which == "restore":
            self._restore_draft()
        elif which == "discard":
            _local("del", _draft_key(self.card_id))
            by_id("st-draft").innerHTML = ""

    def _renumber_greets(self) -> None:
        for i, row in enumerate(self.root.querySelectorAll('[data-rep="greet"] .pt-rep-head span')):
            row.textContent = "First message" if i == 0 else f"Alternate {i}"

    # --- save / cancel / duplicate / delete ------------------------------------------------
    async def _save(self, chat: bool = False, quiet: bool = False) -> bool:
        """Save the form; True once saved. A saved character's own page opens, as Cancel does; a new one stays here,
        where its portrait can now be made. `quiet` (before a drawing): no toast and no new page."""
        if self.saving:
            return False
        data = self.collect()
        if not data["fields"].get("name", "").strip():
            toast("A cast member needs a name.", "warning")
            self.root.querySelector('[data-f="name"]').focus()
            return False
        self.saving = True
        by_id("st-status").textContent = "Saving…"
        c = self.data["card"]
        self.dirty = False                          # set again by anything typed while it is being saved
        saved, sent = False, (self.portrait, self.remove_portrait)
        try:
            r = await Studio().save(self.card_id, data["fields"], self.portrait,
                                    self.remove_portrait, data["starters"], data["lore"],
                                    data["beats"], self.import_source, data["people"], self.portrait_after,
                                    data.get("look"))
            saved = not failed(r, "save")
        finally:
            self.saving = False
            self.dirty = self.dirty or not saved
        if not saved:
            if self.root is None:
                return False
            by_id("st-status").textContent = "Not saved"
            if isinstance(r, dict) and r.get("field"):
                el = self.root.querySelector(f'[data-f="{r["field"]}"]')
                if el:
                    el.focus()
            return False
        self.import_source = None
        self.portrait_after = ""
        if self.root is not None or not self.dirty:  # else the draft kept on leaving is newer than what was saved
            _local("del", _draft_key(self.card_id))
            _local("del", _draft_key(r["id"]))
        name = data["fields"]["name"]
        await self.app.refresh()
        if chat:
            s = await Library().start_chat(r["id"])
            if not failed(s, "start a chat"):
                await self.app.refresh()
                self.app.go(f"chat/{s['session_id']}")
            return True
        if not quiet:
            toast(f"{name} saved.", "success")
        if self.root is None:                       # the player went elsewhere: leave them there
            return True
        if not self.card_id:
            self.app.go(f"create/{r['id']}")
            return True
        if any(sent):
            c["has_portrait"] = bool(sent[0])
        if (self.portrait, self.remove_portrait) == sent:      # else another was picked meanwhile
            self.portrait, self.remove_portrait = "", False
        c["updated_at"] = r.get("updated_at") or str(js.Date.now())
        by_id("st-status").textContent = "Unsaved changes" if self.dirty else "Saved"
        if not quiet and not self.dirty:
            self.app.go(f"character/{self.card_id}")
        return True

    async def _cancel(self) -> None:
        if self.dirty and not await message.confirm("Discard your unsaved changes?", title="Discard changes",
                                                    ok_text="Discard", danger=True):
            return
        self.dirty = False
        _local("del", _draft_key(self.card_id))
        self.app.go(f"character/{self.card_id}" if self.card_id else "discover")

    async def _duplicate(self) -> None:
        if self.dirty and not await message.confirm(
                "The copy is made from the saved character — your unsaved changes stay here. Continue?",
                title="Duplicate", ok_text="Duplicate"):
            return
        r = await Studio().duplicate(self.card_id)
        if failed(r, "duplicate"):
            return
        toast("Copy made — you are editing the copy now.", "success")
        await self.app.refresh()
        self.app.go(f"create/{r['id']}")

    async def _delete(self) -> None:
        name = self.data["card"].get("name") or "this cast member"
        if not await message.confirm(f"Delete {name}? This also deletes every chat with them, and their "
                                     "relationships and memories. It can't be undone.", title="Delete cast member",
                                     ok_text="Delete", danger=True):
            return
        r = await Library().delete_card(self.card_id)
        if failed(r, f"delete {name}"):
            return
        self.dirty = False
        _local("del", _draft_key(self.card_id))
        toast(character_deleted(name, r.get("chats") or 0), "success")
        await self.app.refresh()
        self.app.go("discover")
