"""Create with AI (#62): ``#/create-ai`` lists what can be made and the interviews so far;
``#/create-ai/<id>`` is one interview.

The interview is laid out like a campaign: the conversation on the left, the **draft** on the
right (a tab on a phone). Each AI question comes with suggested answers as chips, plus You
decide; Skip, Add documents and Generate now sit above the box. Clicking a draft row edits
it by hand (the value becomes yours). After Generate, the box gives way to the review: who
decided what, the dry run's warnings, Import (then Open it) and Download.

Every step that waits on the model is a ``@bff_stream`` (``bff/creator.py``): its progress
lines show in the typing bubble, and the server's interview replaces the page's copy when it
is done. The step runs on the server on its own, so if the stream is cut (pytincture's
stream time limit) or the page is left and reopened, the page shows what it's doing
(``working``) and checks back until it's done. Nothing is kept on the page between visits.
"""
from __future__ import annotations

import asyncio

import js
from pyodide.ffi import create_once_callable
from wapyt import message

from bff.creator import Creator
from ui.basis import TEXTS, UNCHECKED, form, offered, row, saved
from ui.chat import md
from ui.common import Listeners, ago, attr, by_id, closest, download_json, esc, failed, spawn, toast

STATUS = {"yours": ("yours", "Your answer"), "ai": ("AI", "The AI decided this"),
          "source": ("sources", "Taken from your documents"), "skipped": ("skipped", "Left out"),
          "open": ("", "Not settled yet")}
ACCEPT = ".txt,.md,.markdown,.json,.html,.htm,.docx,.pdf"


async def start_ai(app, kind: str, world_id: str = "", ask_title: bool = True) -> None:
    """Start a Create with AI interview and open it: from the list, the Studio, Personas or a
    world's cast (#63)."""
    title = ""
    if ask_title:
        title = await message.prompt("A working title (optional):", title="Create with AI", value="")
        if title is None:
            return
    r = await Creator().start(kind, title, world_id)
    if failed(r, "start that"):
        return
    app.go(f"create-ai/{r['data']['id']}")


class CreatorView:
    def __init__(self, app, arg: str = "") -> None:
        self.app = app
        self.iid = arg
        self.root = None
        self.data: dict = {}
        self.busy = False
        self.basis: dict | None = None         # what it is based on, as chosen here and not saved yet
        self.basing = False                    # the choice opened again, after the questions began
        self.task = None
        self.listeners = Listeners()

    # --- mount -----------------------------------------------------------------
    def mount(self, root) -> None:
        self.root = root
        self.listeners.on(root, "click", self._on_click)
        self.listeners.on(root, "change", self._on_change)
        root.innerHTML = '<div class="pt-page"><div class="pt-skel-hero"></div></div>'
        spawn(self.load(), "create with AI")

    def unmount(self) -> None:
        self.listeners.clear()
        if self.task is not None and not self.task.done():
            self.task.cancel()
        self.root = None

    async def load(self) -> None:
        if not self.iid:
            r = await Creator().overview()
            if self.root is None or failed(r, "open Create with AI"):
                return
            self.data = r
            self._render_list()
            return
        r = await Creator().get(self.iid)
        if self.root is None:
            return
        if not r.get("ok"):
            self.root.innerHTML = ('<div class="pt-page"><div class="pt-empty">'
                                   f'{esc(r.get("error") or "Could not open that.")}'
                                   '<div><a class="pt-btn" href="#/create-ai">Back</a></div></div></div>')
            return
        self.data = r["data"]
        self._render()
        if self.data.get("working"):
            self.task = spawn(self._watch(self.data["working"]), "check back")

    # --- the list --------------------------------------------------------------
    def _render_list(self) -> None:
        kinds = self.data.get("kinds") or []
        cards = "".join(
            f'<button class="pt-crow" data-start="{esc(k["name"])}"><span class="pt-ava pt-ava-ico" '
            'style="width:44px;height:44px"><i class="mdi mdi-creation"></i></span>'
            f'<span class="pt-crow-txt"><span class="pt-crow-name">Make {esc(k["label"])}</span>'
            f'<span class="pt-crow-sub">About {k["required"]} questions, then more if you like</span></span></button>'
            for k in kinds) or '<p class="pt-dim">Nothing to make yet.</p>'
        rows = "".join(
            f'<a class="pt-crow" href="#/create-ai/{esc(i["id"])}"><span class="pt-crow-txt">'
            f'<span class="pt-crow-name">{esc(i["title"] or i["kind"])}</span>'
            f'<span class="pt-crow-sub">{esc(i["kind"])} · {i["answered"]} of {i["aspects"]} settled · '
            f'{esc(i["status"])}</span></span><span class="pt-crow-meta">{esc(ago(i["updated_at"]))}</span></a>'
            for i in self.data.get("interviews") or [])
        self.root.innerHTML = (
            '<div class="pt-page"><div class="pt-kicker">talk it through</div>'
            '<h1 class="pt-h1">Create <em>with AI</em></h1>'
            '<p class="pt-lead">The AI asks about what matters, one question at a time, with suggestions. '
            'Give it your own documents to read too. You review everything before it is imported.</p>'
            f'<div class="pt-chatlist">{cards}</div>'
            + (f'<h3 class="pt-sub">Your interviews</h3><div class="pt-chatlist">{rows}</div>' if rows else "")
            + '</div>')

    async def _start(self, kind: str) -> None:
        k = next((x for x in self.data.get("kinds") or [] if x["name"] == kind), {})
        if k.get("needs_world"):
            toast("A campaign starts in a world: pick it on the Campaigns page.", "info")
            self.app.go("campaigns")
            return
        await start_ai(self.app, kind)

    # --- one interview ---------------------------------------------------------
    def _render(self) -> None:
        iv = self.data
        title = iv.get("title") or f"Make {iv.get('kind_label', '')}"
        self.root.innerHTML = (
            '<div class="pt-chat has-side"><div class="pt-chatwrap">'
            '<header class="pt-chead">'
            '<a class="pt-ibtn" href="#/create-ai" title="All interviews"><i class="mdi mdi-arrow-left"></i></a>'
            f'<span class="pt-chead-who"><span class="pt-chead-txt"><b>{esc(title)}</b>'
            f'<span class="pt-chead-sub">Create with AI · {esc(iv.get("kind_label", ""))}</span></span></span>'
            '<button class="pt-ibtn pt-cside-toggle" data-side="1" title="The draft"><i class="mdi mdi-file-document-edit-outline"></i></button>'
            '</header>'
            '<div class="pt-msgs" id="cr-msgs"></div>'
            '<div class="pt-inputbar" id="cr-bar"></div></div>'
            '<aside class="pt-cside" id="cr-side"><div class="pt-cside-body" id="cr-draft"></div></aside></div>')
        self._render_msgs()
        self._render_bar()
        self._render_draft()

    def _render_msgs(self) -> None:
        iv = self.data
        out = []
        for t in iv.get("turns") or []:
            who = "user" if t["role"] == "you" else "narrator"
            out.append(f'<div class="pt-msg {who}"><div class="pt-msg-col">'
                       f'<div class="pt-bubble">{md(t["text"])}</div></div></div>')
        if iv.get("sources"):
            names = ", ".join(s["name"] for s in iv["sources"])
            out.append(f'<div class="pt-hint">Documents: {esc(names)}</div>')
        box = by_id("cr-msgs")
        if box:
            box.innerHTML = "".join(out)
            box.scrollTop = box.scrollHeight

    def _render_bar(self) -> None:
        iv = self.data
        bar = by_id("cr-bar")
        if not bar:
            return
        status = iv.get("status")
        if status == "imported":
            made = iv.get("imported") or {}
            bar.innerHTML = (f'<div class="pt-review"><p><b>Imported{": " + esc(made.get("label")) if made.get("label") else ""}.</b></p>'
                             + (f'<a class="pt-btn primary" href="{esc(made["open"])}"><i class="mdi mdi-open-in-app"></i>Open it</a>'
                                if made.get("open") else "") + '</div>')
            return
        if status == "generated":
            rv = iv.get("review") or {}
            rep = rv.get("report") or {}
            counts = {}
            for a in rv.get("aspects") or []:
                k = a["status"] if a["status"] != "open" or a["required"] else "not asked"
                k = "unchecked" if a.get("unchecked") else k
                counts[k] = counts.get(k, 0) + 1
            words = {"yours": "yours", "ai": "by the AI", "source": "from your documents", "skipped": "skipped",
                     "unchecked": "by the AI, not checked", "open": "still open", "not asked": "optional, not asked"}
            said = " · ".join(f"{n} {words[k]}" for k, n in counts.items() if n)
            warn = "".join(f"<li>{esc(w)}</li>" for w in rep.get("warnings") or [])
            bar.innerHTML = (
                '<div class="pt-review"><p><b>Ready to import.</b> ' + esc(rep.get("summary") or "") + '</p>'
                f'<p class="pt-dim">{esc(said)}. The draft on the right shows who decided each part.</p>'
                + (f'<p>Before you import:</p><ul class="pt-warn">{warn}</ul>' if warn else "")
                + '<div class="pt-form-actions"><button class="pt-btn ghost" data-download="1">'
                  '<i class="mdi mdi-download"></i>Download</button>'
                  '<button class="pt-btn primary" data-import="1"><i class="mdi mdi-import"></i>Import</button></div></div>')
            return
        last = (iv.get("turns") or [{}])[-1]
        began = bool(iv.get("current")) or status == "offered"
        chips = "".join(f'<button class="pt-sug" data-opt="{esc(o)}">{esc(o)}</button>'
                        for o in (last.get("options") or []) if last.get("role") == "ai")
        tools = (
            '<div class="pt-rpbar">'
            + ('' if began else '<button class="pt-rpbtn" data-begin="1"><i class="mdi mdi-play"></i>Start the questions</button>')
            + '<label class="pt-rpbtn" title="Text, Markdown, JSON, HTML, Word or PDF: the AI reads it and uses '
              'what it says, and asks about the rest."><i class="mdi mdi-paperclip"></i>Add documents'
              f'<input type="file" id="cr-file" accept="{ACCEPT}" multiple hidden></label>'
            + ('<button class="pt-rpbtn" data-skip="1"><i class="mdi mdi-debug-step-over"></i>Skip</button>' if iv.get("current") else '')
            + '<button class="pt-rpbtn" data-generate="1" title="Stop asking: the AI fills whatever is still open '
              '(marked), then you review it."><i class="mdi mdi-creation"></i>Generate now</button></div>')
        bar.innerHTML = (
            (form(self.basis or saved(iv), began) if offered(iv) and (not began or self.basing) else "")
            + tools + (f'<div class="pt-sugs">{chips}</div>' if chips else "")
            + '<div class="pt-inrow"><textarea id="cr-input" rows="1" placeholder="'
            + ("Your answer…" if began else "Add documents first, or start the questions") + '" aria-label="Your answer"></textarea>'
            '<button class="pt-send" id="cr-send" title="Send"><i class="mdi mdi-send"></i></button></div>')
        inp = by_id("cr-input")
        self.listeners.on(inp, "keydown", self._on_key)

    # --- what they are based on (ui/basis.py) ----------------------------------
    def _read_basis(self) -> dict:
        """The form's values, or what was there when a field isn't shown."""
        b = dict(self.basis or saved(self.data))
        for key in TEXTS:
            el = by_id(f"cr-b-{key}")
            if el:
                b[key] = str(el.value or "").strip()
        return b

    async def _save_basis(self, quiet: bool = False) -> bool:
        """Save the choice if it changed. False when it can't be: no work named, or refused."""
        if by_id("cr-basis"):
            self.basis = self._read_basis()
        b = self.basis
        if b is None or b == saved(self.data):
            self.basis = None
            return True
        if b["basis"] != "original" and not b["work"]:
            if not quiet:
                toast("Say which book, film or game they come from.", "info")
                if by_id("cr-b-work"):
                    by_id("cr-b-work").focus()
            return False
        r = await Creator().basis(self.iid, b["basis"], b["work"], b["moment"], b["changes"])
        if self.root is None or failed(r, "save what they are based on"):
            return False
        if self.basis == b:
            self.basis = None
        self.data = {**self.data, **{k: r["data"][k] for k in ("basis", *TEXTS, "aspects")}}
        self._render_draft()
        return True

    async def _basis_then(self, step) -> None:
        """A step that uses the basis: saved first, so the AI is told."""
        if self.busy or not await self._save_basis():
            return
        self.basing = False
        step()

    async def _basis_done(self) -> None:
        if await self._save_basis():
            self.basing = False
            self._render_bar()

    def _begin(self) -> None:
        self.task = spawn(self._run(Creator().begin(self.iid), "Thinking of a question"), "begin")

    def _render_draft(self) -> None:
        iv = self.data
        rows = [row(iv)] if offered(iv) else []
        for a in iv.get("aspect_list") or []:
            st = (iv.get("aspects") or {}).get(a["key"]) or {"status": "open"}
            tag, why = UNCHECKED if st.get("unchecked") else STATUS.get(st["status"], ("", ""))
            v = st.get("value")
            shown = "; ".join(v) if isinstance(v, list) else (v or "")
            rows.append(
                f'<button class="pt-asp {esc(st["status"])}" data-asp="{esc(a["key"])}" title="Click to edit. {esc(why)}">'
                f'<span class="pt-asp-head"><b>{esc(a["label"])}</b>'
                + ('' if a["required"] else ' <small>optional</small>')
                + (f' <span class="pt-tag" title="{esc(why)}">{esc(tag)}</span>' if tag else '')
                + '</span>'
                + (f'<span class="pt-asp-val">{esc(shown)}</span>' if shown else
                   f'<span class="pt-asp-val pt-dim">{esc(a.get("hint") or "")}</span>')
                + '</button>')
        side = by_id("cr-draft")
        if side:
            side.innerHTML = '<h3 class="pt-sub">The draft</h3>' + "".join(rows)

    # --- steps -----------------------------------------------------------------
    async def _run(self, stream, typing: str = "") -> None:
        """A streamed step: progress in the typing bubble, then the server's interview."""
        if self.busy:
            return
        self.busy = True
        self._live(typing)
        done, error, last = None, "", typing
        try:
            async for ev in stream:
                if not isinstance(ev, dict):
                    continue
                if "progress" in ev:
                    last = str(ev["progress"])
                    if by_id("cr-progress"):
                        by_id("cr-progress").textContent = last
                elif "error" in ev:
                    error = str(ev["error"])
                elif ev.get("done"):
                    done = ev.get("interview")
        except asyncio.CancelledError:
            error = "stopped"
        except Exception:  # noqa: BLE001 — the stream broke off; the step may still be running
            pass
        finally:
            try:
                await stream.aclose()
            except Exception:  # noqa: BLE001
                pass
            self.busy = False
        if self.root is None:
            return
        if done:
            self._show(done)
        elif not error:
            # The stream was cut, not the step: it carries on on the server. Check back.
            if by_id("cr-live"):
                by_id("cr-live").remove()
            await self._watch(last or "Still working")
        else:
            if by_id("cr-live"):
                by_id("cr-live").remove()
            toast(f"That didn't work: {error}" if error != "stopped" else "Stopped: nothing was saved.",
                  "error" if error != "stopped" else "info", 6000)

    def _live(self, text: str) -> None:
        """The typing bubble with a progress line."""
        box = by_id("cr-msgs")
        if box:
            box.insertAdjacentHTML("beforeend", '<div class="pt-msg narrator live" id="cr-live"><div class="pt-msg-col">'
                                   f'<div class="pt-bubble"><span class="pt-typing"><i></i><i></i><i></i></span> '
                                   f'<span id="cr-progress">{esc(text)}</span></div></div></div>')
            box.scrollTop = box.scrollHeight

    def _show(self, iv: dict) -> None:
        self.data = iv
        self._render_msgs()
        self._render_bar()
        self._render_draft()

    async def _watch(self, text: str) -> None:
        """A step still running on the server: show it, and check every few seconds until it's
        done (the server clears `working` when it saves, or when nothing is running)."""
        if self.busy:
            return
        self.busy = True
        iid = self.iid
        self._live(text)
        try:
            while True:
                await asyncio.sleep(3)
                if self.root is None or self.iid != iid:
                    return
                r = await Creator().get(iid)
                if self.root is None:
                    return
                if not r.get("ok"):
                    failed(r, "check on that")
                    return
                iv = r["data"]
                if not iv.get("working"):
                    self.busy = False
                    self._show(iv)
                    return
                if by_id("cr-progress"):
                    by_id("cr-progress").textContent = iv["working"]
        except asyncio.CancelledError:
            return
        finally:
            self.busy = False

    def _say(self, text: str, action: str = "answer") -> None:
        if self.busy:
            return
        if action == "answer" and text.strip():
            box = by_id("cr-msgs")
            if box:
                box.insertAdjacentHTML("beforeend", '<div class="pt-msg user"><div class="pt-msg-col">'
                                       f'<div class="pt-bubble">{md(text)}</div></div></div>')
        self.task = spawn(self._run(Creator().answer(self.iid, text, action), "Noting that down"), "answer")

    def _send(self) -> None:
        inp = by_id("cr-input")
        text = str(inp.value or "").strip() if inp else ""
        if not text:
            return
        inp.value = ""
        if not self.data.get("current") and self.data.get("status") == "asking":
            toast("Start the questions first, or add documents.", "info")
            inp.value = text
            return
        self._say(text)

    def _read_files(self, files) -> None:
        """Each file read as base64 and sent: read, digested, used to fill what it settles."""
        queue = [files.item(i) for i in range(files.length)]

        def next_file():
            if not queue:
                return
            f = queue.pop(0)
            reader = js.FileReader.new()

            def loaded(*_):
                url = str(reader.result)
                b64 = url.split(",", 1)[1] if "," in url else ""
                spawn(self._source(str(f.name), b64, next_file), "add a document")
            reader.addEventListener("load", create_once_callable(loaded))
            reader.readAsDataURL(f)
        next_file()

    async def _source(self, name: str, b64: str, then) -> None:
        await self._run(Creator().add_source(self.iid, name, b64), f"Reading {name}")
        then()

    async def _edit(self, key: str) -> None:
        a = next((x for x in self.data.get("aspect_list") or [] if x["key"] == key), None)
        if a is None or self.busy:
            return
        st = (self.data.get("aspects") or {}).get(key) or {}
        v = st.get("value")
        now = "\n".join(v) if isinstance(v, list) else (v or "")
        how = (" One of: " + ", ".join(a["choices"]) + "." if a["shape"] == "choice" else
               " One per line." if a["shape"] == "list" else "")
        new = await message.prompt(f"{a['label']}.{how} Leave it empty to ask about it again.", title="Edit the draft",
                                   value=now)
        if new is None:
            return
        value = [x.strip() for x in str(new).splitlines() if x.strip()] if a["shape"] == "list" else str(new).strip()
        r = await Creator().edit(self.iid, key, value)
        if failed(r, "change that"):
            return
        self.data = r["data"]
        self._render_draft()

    async def _import(self) -> None:
        r = await Creator().do_import(self.iid)
        if failed(r, "import it"):
            return
        self.data = r["data"]
        spawn(self.app.refresh(), "shell")
        made = self.data.get("imported") or {}
        if made.get("open"):
            # Straight to what was made: a character's edit screen (user, 2026-12-04: "when confirming the import,
            # go to the edit character screen", no toast; the toast had covered the Open it button).
            js.window.location.hash = made["open"]
            return
        self._render_bar()                         # "Imported: <name>." when there's nothing to open

    async def _download(self) -> None:
        r = await Creator().files(self.iid)
        if failed(r, "download it"):
            return
        d = r["data"]
        download_json(f"{d.get('title') or d['kind']}-whimsy-import.json", d, "import")

    # --- events ----------------------------------------------------------------
    def _on_key(self, ev) -> None:
        if ev.key == "Enter" and not ev.shiftKey and not ev.isComposing:
            ev.preventDefault()
            self._send()

    def _on_change(self, ev) -> None:
        el = ev.target
        if attr(el, "id") == "cr-file" and el.files.length:
            self._read_files(el.files)
            el.value = ""
        elif attr(el, "name") == "cr-basis":
            self.basis = {**self._read_basis(), "basis": str(el.value)}
            self._render_bar()
            spawn(self._save_basis(quiet=True), "save what they are based on")
        elif attr(el, "data-bf"):
            spawn(self._save_basis(quiet=True), "save what they are based on")

    def _on_click(self, ev) -> None:
        s = closest(ev, "[data-start]")
        if s:
            spawn(self._start(attr(s, "data-start")), "start")
            return
        if closest(ev, "#cr-send"):
            self._send()
        elif closest(ev, "[data-begin]"):
            spawn(self._basis_then(self._begin), "begin")
        elif closest(ev, "[data-basis-edit]"):
            if not self.busy:
                self.basing = True
                self._render_bar()
                by_id("cr-side").classList.remove("open")
        elif closest(ev, "[data-basis-done]"):
            spawn(self._basis_done(), "save what they are based on")
        elif closest(ev, "[data-skip]"):
            self._say("", "skip")
        elif closest(ev, "[data-generate]"):
            spawn(self._basis_then(lambda: self._say("", "generate")), "generate")
        elif closest(ev, "[data-import]"):
            spawn(self._import(), "import")
        elif closest(ev, "[data-download]"):
            spawn(self._download(), "download")
        elif closest(ev, "[data-side]"):
            by_id("cr-side").classList.toggle("open")
        else:
            o = closest(ev, "[data-opt]")
            if o:
                opt = attr(o, "data-opt")
                self._say(opt, "decide" if opt == "You decide" else "answer")
                return
            a = closest(ev, "[data-asp]")
            if a:
                spawn(self._edit(attr(a, "data-asp")), "edit")
