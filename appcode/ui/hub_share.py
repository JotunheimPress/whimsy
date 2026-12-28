"""Share to the hub… (jp-parent docs/spec-content-hub.md S-8), for admins: a World, an era, a character or a portrait style of
theirs goes into the hub on this machine, after they have said what it is and read every text that goes out (D-20).

What goes out is what was last saved, and only what was read: if it changed since, it has to be read again. npc_maker
decides who may publish, whatever this page shows.
"""
from __future__ import annotations

from bff.hub import HubPage
from ui.common import Modal, attr, closest, esc, failed, portrait_url, spawn, toast
from ui.hub_text import KIND, RATING, not_there, review

BASIS = (("original", "My own work"), ("fan work", "A fan work of someone else's"), ("licensed", "Used under a licence"))


def may_share(app) -> bool:
    return ((app.shell or {}).get("me") or {}).get("role") == "admin"


def share_button(app) -> str:
    return ('<button class="pt-btn" data-act="share" title="Put a copy in the hub, for others to add"><i class="mdi '
            'mdi-bookshelf"></i>Share to the hub…</button>' if may_share(app) else "")


class ShareDialog:
    """`kind`: "world" (a World or an era), "character" or "style"."""

    def __init__(self, app, kind: str, item_id: str, done=None) -> None:
        self.app, self.kind, self.item_id = app, kind, item_id
        self.done = done                       # awaited once it is in the hub
        self.modal: Modal | None = None
        self.read: tuple | None = None         # (what was said, the mark of what was read)
        self.busy = False

    async def open(self) -> None:
        r = await HubPage().share_start(self.kind, self.item_id)
        if failed(r, "share it"):
            return
        self.d = r
        self.modal = Modal(self._html(), cls="pt-wide")
        self.modal.listeners.on(self.modal.panel, "click", self._on_click)

    def _html(self) -> str:
        d, last = self.d, self.d["last"] or {}

        def line(key: str, label: str, hint: str = "", most: int = 80) -> str:
            return (f'<label>{label}<input type="text" data-say="{key}" maxlength="{most}" placeholder="{esc(hint)}" '
                    f'value="{esc(last.get(key) or "")}"></label>')

        def pick(key: str, label: str, options) -> str:
            rows = '<option value="">Choose…</option>' + "".join(
                f'<option value="{esc(v)}"{" selected" if v == last.get(key) else ""}>{esc(t)}</option>' for v, t in options)
            return f'<label>{label}<select data-say="{key}">{rows}</select></label>'
        styles = "".join(f'<option value="{esc(s["id"])}"{" selected" if s["id"] in d["suggested"] else ""}>{esc(s["name"])}</option>'
                         for s in d["styles"]) if self.kind == "world" else ""
        out = f' Version {last["version"]} is there already; this makes the next one.' if last else ""
        return (
            f'<div class="pt-form pt-pad pt-hub-dialog"><h2>Share {esc(d["name"])}</h2>'
            f'<p class="pt-dim">A copy of this {KIND[d["kind"]]}, as you last saved it, goes into the hub. Everyone who signs in '
            f'can add it, and a version that is out can\'t be taken back or changed here.{out}</p>'
            + line("by", "By", "A name to show. It isn't taken from your account")
            + line("about", "About", "A sentence or two, without giving anything away", 600)
            + '<div class="pt-row2">' + pick("basis", "What it is", BASIS) + pick("rating", "Who it is for",
                                                                               [(k, v) for k, v in RATING.items()]) + '</div>'
            + (f'<label>Portrait style to suggest<select data-say="style"><option value="">None</option>{styles}</select></label>'
               if styles else "")
            + (line("notes", "What changed", "", 600).replace(f'value="{esc(last.get("notes") or "")}"', 'value=""') if last else "")
            + '<div id="hub-out"></div><div class="pt-form-actions"><button class="pt-btn ghost" data-close="1">Cancel</button>'
            '<button class="pt-btn primary" data-share="read">See what goes out</button></div></div>')

    def _said(self) -> dict:
        return {attr(el, "data-say"): str(el.value or "").strip() for el in self.modal.panel.querySelectorAll("[data-say]")}

    def _on_click(self, ev) -> None:
        b = closest(ev, "[data-share]")
        if b and not self.busy:
            spawn(self._run(self._read() if attr(b, "data-share") == "read" else self._send()), "share to the hub")

    async def _run(self, step) -> None:
        self.busy = True                   # a double click would make two versions
        try:
            await step
        finally:
            self.busy = False

    async def _read(self) -> None:
        said = self._said()
        r = await HubPage().share_preview(self.kind, self.item_id, said)
        if not self.modal.open or failed(r, "show what goes out"):
            return
        self.read = (said, r["read"])
        texts, ids = review(r["texts"])

        def rows(items: list) -> str:
            return "".join(f'<li><small>{esc(t["where"])}</small> {esc(t["text"])}</li>' for t in items)
        portrait = (f'<h3 class="pt-sub">The portrait</h3><img class="pt-hub-portrait" src="{esc(portrait_url(self.item_id))}" '
                    'alt="The portrait that goes out">' if r["picture"] else "")
        left = "".join(f"<li>{esc(x)}</li>" for x in r["left_out"])
        missing = not_there(r["missing"])
        out = self.modal.panel.querySelector("#hub-out")
        out.innerHTML = (
            portrait + f'<h3 class="pt-sub">Every text that goes out</h3><ul class="pt-hub-texts">{rows(texts)}</ul>'
            + (f'<details><summary>Ids and settings ({len(ids)})</summary><ul class="pt-hub-texts">{rows(ids)}</ul></details>'
               if ids else "")
            + (f'<h3 class="pt-sub">Stays here</h3><ul>{left}</ul>' if left else "")
            + (f'<p class="pt-hub-problem">{esc(missing)}</p>' if missing else "")
            + '<div class="pt-form-actions pt-left"><button class="pt-btn primary" data-share="send"><i class="mdi '
            'mdi-upload-outline"></i>I have read it: share it</button></div>')
        self.modal.panel.querySelector("[data-share=read]").classList.remove("primary")
        out.scrollIntoView()

    async def _send(self) -> None:
        said = self._said()
        if self.read is None or said != self.read[0]:
            toast("You changed something: look at what goes out again.", "info")
            await self._read()
            return
        r = await HubPage().share(self.kind, self.item_id, said, self.read[1])
        if r.get("changed"):
            toast(r["error"], "info", 7000)
            await self._read()
            return
        if failed(r, "share it"):
            return
        toast(f'{r["item"]["name"]} version {r["item"]["version"]} is in the hub {r["item"]["source"]}.', "success", 6000)
        self.modal.close()
        if self.done is not None:
            await self.done()
