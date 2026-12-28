"""Browser-side helpers shared by every screen. Runs in Pyodide only.

Import *names* from here (``from ui.common import spawn``), never the module: pytincture's
packager follows only that form, and the other boots a blank page.
"""
from __future__ import annotations

import asyncio
import html
import traceback

import js
from pyodide.ffi import create_proxy

from wapyt import message

APPLICATION = "whimsy"


def spawn(coro, label: str):
    """Run a coroutine detached, but never silently — ensure_future swallows errors."""

    async def _guarded():
        try:
            await coro
        except Exception:  # noqa: BLE001 - last line of defence
            js.console.error(f"[whimsy] {label} failed:\n{traceback.format_exc()}")

    return asyncio.ensure_future(_guarded())


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def toast(text: str, kind: str = "info", timeout_ms: int = 4000) -> None:
    # wapyt shows four at most, and to make room it dismisses the oldest until it is gone. One that is fading out was
    # dismissed already and stays for 200 ms: it would try for ever, and the page freezes. So make the room here.
    host = js.document.querySelector(".wapyt-toasts")
    while host and host.children.length >= 4:
        oldest = host.firstElementChild
        message.dismiss(oldest.id)
        oldest.remove()
    message.toast(text, kind=kind, timeout_ms=timeout_ms)


def character_deleted(name: str, chats: int) -> str:
    """The toast after deleting a character: its chats go with it (#80)."""
    return f"{name} deleted, with {chats} chat{'s' if chats != 1 else ''}." if chats else f"{name} deleted."


def failed(result, what: str) -> bool:
    """True (and a toast) when a BFF result is an error: ``if failed(r, "x"): return``.
    A signed-out answer goes back to the login page instead."""
    if isinstance(result, dict) and result.get("ok"):
        return False
    if isinstance(result, dict) and result.get("signed_out"):
        js.window.location.assign(f"/{APPLICATION}/login")
        return True
    if isinstance(result, dict) and result.get("no_persona"):
        # A new chat needs a persona marked Use: say so and open Personas.
        toast("Choose who you are first: press Use on a persona, or create one.", "info", 7000)
        js.window.location.hash = "#/personas"
        return True
    error = result.get("error") if isinstance(result, dict) else None
    toast(f"Could not {what}: {error}" if error else f"Could not {what}.", "error", 7000)
    return True


def by_id(element_id: str):
    """``getElementById``; a miss is ``JsNull`` (falsy, but not ``None``)."""
    return js.document.getElementById(element_id)


def attr(element, name: str) -> str:
    """``getAttribute`` as a str ('' when missing). ``dataset`` raises in Pyodide."""
    if not element:
        return ""
    value = element.getAttribute(name)
    return str(value) if value else ""


def closest(event, selector: str):
    target = event.target
    return target.closest(selector) if target and hasattr(target, "closest") else None


# The last version seen of each picture, by address. One address per picture on every screen, so the browser
# loads it once; a new version is a new address, so a changed picture shows without reloading the page.
_versions: dict = {}


def _picture(address: str, version: str = "") -> str:
    if version:
        _versions[address] = str(version)
    seen = _versions.get(address)
    return address + (f"?v={js.encodeURIComponent(seen)}" if seen else "")


def portrait_url(card_id: str, version: str = "") -> str:
    """`version` (the card's updated_at) where the screen has it; other screens use the last one seen."""
    return _picture(f"/pmedia/card/{js.encodeURIComponent(card_id)}.webp", version)


def persona_url(persona_id: str, version: str = "") -> str:
    """`version` only when its picture has just been changed: personas list no updated_at."""
    return _picture(f"/pmedia/persona/{js.encodeURIComponent(persona_id)}.webp", version)


def full_size(url: str) -> str:
    """The full picture behind a screen's small one, for downloading."""
    return url.replace(".webp", ".png", 1)


def picture_name(name: str) -> str:
    """A download's file name: the character's, without what a file system refuses."""
    kept = "".join(" " if ch in '\\/:*?"<>|' or ord(ch) < 32 else ch for ch in name or "")
    return (" ".join(kept.split()).strip(". ") or "portrait") + ".png"


def download_html(name: str, url: str) -> str:
    """The button beside a saved portrait that downloads it full size; hidden while there is none."""
    href = f' href="{esc(full_size(url))}"' if url else " hidden"
    return (f'<a class="pt-btn small" data-fullsize="1"{href} download="{esc(picture_name(name))}" '
            'title="Save the original picture"><i class="mdi mdi-download"></i>Download full size</a>')


def avatar_html(name: str, url: str = "", size: int = 38, cls: str = "") -> str:
    """A round avatar: the image when there is one, else the name's initial on the
    accent — Ember's fallback, so a card without art still has a face in the rail."""
    initial = esc((name or "?").strip()[:1].upper() or "?")
    style = f"width:{size}px;height:{size}px;font-size:{max(12, size // 2.4):.0f}px"
    if url:
        return (f'<span class="pt-ava {cls}" style="{style}">'
                f'<img src="{esc(url)}" alt="" loading="lazy"></span>')
    return f'<span class="pt-ava pt-ava-letter {cls}" style="{style}">{initial}</span>'


def csrf_token() -> str:
    for part in str(js.document.cookie).split(";"):
        name, _, value = part.strip().partition("=")
        if "csrf" in name.lower() and APPLICATION in name.lower():
            return str(js.decodeURIComponent(value))
    for part in str(js.document.cookie).split(";"):
        name, _, value = part.strip().partition("=")
        if "csrf" in name.lower():
            return str(js.decodeURIComponent(value))
    return ""


async def post(url: str, body=None) -> dict:
    """A POST to one of the plain /pmedia routes, with pytincture's CSRF header."""
    import json

    opts = js.Object.new()
    opts.method = "POST"
    opts.credentials = "same-origin"
    if body is not None:
        opts.body = body
    headers = js.Object.new()
    setattr(headers, "X-CSRF-Token", csrf_token())
    opts.headers = headers
    try:
        resp = await js.fetch(url, opts)
        data = json.loads(str(await resp.text()) or "{}")
    except Exception as exc:  # noqa: BLE001
        return {"_error": str(exc)}
    if not resp.ok:
        detail = data.get("detail")
        return {"_error": detail if isinstance(detail, str) else f"HTTP {resp.status}"}
    return data


async def upload_parts(base: str, file, status) -> str:
    """Send a picked file in parts (the server takes at most 8 MiB a request) to
    ``{base}/start`` and ``{base}/<upload>/part``. Returns the upload, or '' after a toast."""
    r = await post(f"{base}/start")
    if r.get("_error"):
        toast(f"Import failed: {r['_error']}", "error", 8000)
        return ""
    upload, part, offset, size = r["upload"], int(r["part_max"]), 0, int(file.size)
    while offset < size:
        status.textContent = f"Uploading… {offset * 100 // size}%"
        r = await post(f"{base}/{upload}/part?offset={offset}", file.slice(offset, min(offset + part, size)))
        if r.get("_error"):
            toast(f"Import failed: {r['_error']}", "error", 8000)
            return ""
        offset = int(r["size"])
    return upload


async def sign_out() -> None:
    """pytincture's logout is a POST that needs the CSRF header, hence a fetch."""
    options = js.Object.new()
    options.method = "POST"
    options.credentials = "same-origin"
    headers = js.Object.new()
    setattr(headers, "X-CSRF-Token", csrf_token())
    options.headers = headers
    try:
        await js.fetch(f"/{APPLICATION}/auth/logout", options)
    except Exception:  # noqa: BLE001
        pass
    js.window.location.assign(f"/{APPLICATION}/login")


def ago(iso: str) -> str:
    """'just now' / '5 min' / '3 h' / 'Oct 12' from an ISO timestamp."""
    if not iso:
        return ""
    try:
        then = js.Date.new(iso).getTime()
    except Exception:  # noqa: BLE001
        return ""
    s = max(0, int((js.Date.now() - then) / 1000))
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{s // 60} min"
    if s < 86400:
        return f"{s // 3600} h"
    return str(js.Date.new(iso).toLocaleDateString(js.undefined, js.JSON.parse('{"month":"short","day":"numeric"}')))


class Listeners:
    """Owns DOM listeners and their proxies, so a screen can drop them all at once."""

    def __init__(self) -> None:
        self._items: list = []

    def on(self, target, name: str, handler) -> None:
        if not target:
            return
        proxy = create_proxy(handler)
        target.addEventListener(name, proxy)
        self._items.append((target, name, proxy))

    def clear(self) -> None:
        for target, name, proxy in self._items:
            try:
                target.removeEventListener(name, proxy)
                proxy.destroy()
            except Exception:  # noqa: BLE001
                pass
        self._items = []


class Modal:
    """Ember's modal: centred panel (max 640 px, 22 px radius) over a blurred backdrop.

    Hand-built rather than wapyt's ModalWindow because Ember's profile has no title bar —
    the cover image runs to the top edge. Esc, a backdrop click and anything carrying
    ``data-close`` close it; ``on_close`` runs once either way.
    """

    def __init__(self, inner_html: str, cls: str = "", on_close=None) -> None:
        self._on_close = on_close
        self.listeners = Listeners()
        self.overlay = js.document.createElement("div")
        self.overlay.className = "pt-modal-veil"
        self.overlay.innerHTML = f'<div class="pt-modal {cls}" role="dialog" aria-modal="true">{inner_html}</div>'
        js.document.body.appendChild(self.overlay)
        self.panel = self.overlay.firstElementChild
        self.listeners.on(self.overlay, "click", self._click)
        self.listeners.on(js.document, "keydown", self._key)
        self.open = True

    def _click(self, ev) -> None:
        if ev.target == self.overlay or closest(ev, "[data-close]"):
            self.close()

    def _key(self, ev) -> None:
        # A wapyt dialog (confirm) on top owns Escape; only close when we are topmost.
        if ev.key != "Escape" or js.document.querySelector(".wapyt-msg-overlay"):
            return
        veils = js.document.querySelectorAll(".pt-modal-veil")       # one may be open over another
        if veils.item(veils.length - 1) == self.overlay:
            self.close()

    def set_html(self, inner_html: str) -> None:
        self.panel.innerHTML = inner_html

    def close(self) -> None:
        if not self.open:
            return
        self.open = False
        self.overlay.remove()
        # close() usually runs inside one of these listeners; destroying the proxy that is
        # executing fails, so release them on the next tick.
        asyncio.get_event_loop().call_soon(self.listeners.clear)
        if self._on_close:
            self._on_close()


# --- shared editor rows: scene buttons and lorebook entries (Studio and scenarios) ----
LORE_STAGES = ["", "Acquaintance", "Friend", "Close", "Romantic", "Intimate"]
BEAT_TARGETS = [("narrator", "Narrator"), ("her", "Character"), ("me", "Me")]


def beat_row(b: dict) -> str:
    """One scene button: label, what happens, who acts on it, and whether it is sent at
    once or put in the box to finish first (``<placeholder>`` text is selected there)."""
    target = b.get("target") or "narrator"
    who = "".join(f'<option value="{v}"{" selected" if v == target else ""}>{t}</option>'
                  for v, t in BEAT_TARGETS)
    fill = bool(b.get("fill"))
    return ('<div class="pt-rep-row pt-beat-row" data-rep="beat"><div class="pt-beat-top">'
            f'<input type="text" data-beat="label" maxlength="32" value="{esc(b.get("label") or "")}" '
            'placeholder="The storm hits">'
            f'<select data-beat="target" title="Who acts on it: the narrator (Narrate), the character '
            f'(Continue with it as the note) or you (Write for me)">{who}</select>'
            '<select data-beat="fill" title="Send it at once, or put it in the box to finish first">'
            f'<option value=""{"" if fill else " selected"}>Send now</option>'
            f'<option value="1"{" selected" if fill else ""}>Put in the box</option></select>'
            '<button class="pt-mbtn" data-rm="1" title="Remove"><i class="mdi mdi-close"></i></button></div>'
            f'<input type="text" data-beat="direction" maxlength="300" value="{esc(b.get("direction") or "")}" '
            'placeholder="What happens: the storm breaks and the lights go out. In the box, <who> is selected to type over.">'
            '</div>')


def read_beats(root) -> list:
    out = []
    for row in root.querySelectorAll('[data-rep="beat"]'):
        label = str(row.querySelector('[data-beat="label"]').value).strip()
        direction = str(row.querySelector('[data-beat="direction"]').value).strip()
        if label or direction:
            out.append({"label": label, "direction": direction,
                        "target": str(row.querySelector('[data-beat="target"]').value),
                        "fill": bool(str(row.querySelector('[data-beat="fill"]').value))})
    return out


def lore_row(e: dict, i: int) -> str:
    stage = e.get("min_stage") or ""
    stages = "".join(f'<option value="{s}"{" selected" if s == stage else ""}>{s + "+" if s else "Any stage"}</option>'
                     for s in LORE_STAGES)
    pos = e.get("position") or "before_char"
    return (
        f'<div class="pt-rep-row" data-rep="lore" data-idx="{i}">'
        '<div class="pt-lore-top">'
        f'<input type="text" data-lore="keys" value="{esc(", ".join(e.get("keys") or []))}" placeholder="Trigger keys, comma separated. None: found by meaning">'
        f'<label class="pt-check"><input type="checkbox" data-lore="constant"{" checked" if e.get("constant") else ""}>Always</label>'
        f'<select data-lore="position"><option value="before_char"{" selected" if pos == "before_char" else ""}>Before</option>'
        f'<option value="after_char"{" selected" if pos == "after_char" else ""}>After</option></select>'
        f'<select data-lore="min_stage" title="Unlock at or above this relationship stage">{stages}</select>'
        '<button class="pt-mbtn" data-rm="1" title="Remove entry"><i class="mdi mdi-close"></i></button></div>'
        f'<textarea rows="2" data-lore="content" placeholder="Text injected when a key matches…">{esc(e.get("content") or "")}</textarea>'
        '</div>')


def read_lore(root, originals: list) -> list:
    """The entries as edited; fields the editor doesn't show survive from ``originals``."""
    out = []
    for row in root.querySelectorAll('[data-rep="lore"]'):
        idx = attr(row, "data-idx")
        entry = dict(originals[int(idx)]) if idx.isdigit() and int(idx) < len(originals) else {}

        def get(key, row=row):
            return row.querySelector(f'[data-lore="{key}"]')
        entry["keys"] = [k.strip() for k in str(get("keys").value).split(",") if k.strip()]
        entry["content"] = str(get("content").value)
        entry["constant"] = bool(get("constant").checked)
        entry["position"] = str(get("position").value)
        entry["min_stage"] = str(get("min_stage").value)
        entry.setdefault("enabled", True)
        out.append(entry)
    return out


def person_row(p: dict) -> str:
    """One person in the character's life: name, who they are to them, a line about them."""
    return ('<div class="pt-rep-row" data-rep="person"><div class="pt-beat-top pt-person-top">'
            f'<input type="text" data-person="name" maxlength="60" value="{esc(p.get("name") or "")}" '
            'placeholder="Ron Weasley">'
            f'<input type="text" data-person="relation" maxlength="100" value="{esc(p.get("relation") or "")}" '
            'placeholder="Who they are to {{char}}: close friend, ex">'
            '<button class="pt-mbtn" data-rm="1" title="Remove"><i class="mdi mdi-close"></i></button></div>'
            f'<input type="text" data-person="about" maxlength="300" value="{esc(p.get("about") or "")}" '
            'placeholder="One line about them: funny, loyal, hopeless with paperwork">'
            '</div>')


def read_people(root) -> list:
    out = []
    for row in root.querySelectorAll('[data-rep="person"]'):
        vals = {k: " ".join(str(row.querySelector(f'[data-person="{k}"]').value).split())
                for k in ("name", "relation", "about")}
        if any(vals.values()):
            out.append(vals)
    return out


def download_json(name: str, data: dict, fallback: str = "file") -> None:
    """Save `data` as <name>.json through the browser."""
    import json

    a = js.document.createElement("a")
    a.href = "data:application/json;charset=utf-8," + str(js.encodeURIComponent(json.dumps(data, indent=2)))
    a.download = ("".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in name).strip() or fallback) + ".json"
    js.document.body.appendChild(a)
    a.click()
    a.remove()


def waiting(job: dict) -> str:
    """"Waiting (2 ahead)", "Running: drawing", … for an npc_maker job (npc_maker's ui/tasks.waiting)."""
    state = job.get("state", "")
    if state == "queued":
        n = int(job.get("ahead") or 0)
        return f"Waiting ({n} ahead)" if n else "Waiting"
    if state == "running":
        return "Running" + (f": {job['progress']}" if job.get("progress") else "")
    if state == "failed":
        return "Failed" + (f": {job['error']}" if job.get("error") else "")
    if state == "lost":
        return "Lost when npc_maker restarted: start it again"
    return {"done": "Done", "cancelled": "Cancelled"}.get(state, state.capitalize())
