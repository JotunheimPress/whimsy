"""What a character is based on, for ``ui/creator.py``: npc_maker's choice, shown in Whimsy's Create with AI
(npc_maker's CHARACTER_BASIS_PLAN.md S-6). The words are npc_maker's own page's.

Plain functions from the interview to HTML, so the tests can read them without a browser.
"""
from __future__ import annotations

from html import escape

UNCHECKED = ("AI, not checked", "AI-generated from model knowledge. Not independently verified against source material.")
BASES = {"original": "My own character", "established": "From a book, film or game", "altered": "Alternate version"}
TEXTS = ("work", "moment", "changes")


def esc(text) -> str:
    return escape(str(text or ""), quote=True)


def offered(iv: dict) -> bool:
    """Only npc_maker's interviews have the choice, and only from an npc_maker that knows it."""
    return str(iv.get("id") or "").startswith("npc-") and "basis" in iv


def saved(iv: dict) -> dict:
    return {k: iv.get(k) or "" for k in ("basis", *TEXTS)}


def form(b: dict, began: bool) -> str:
    """The question, with `b` as it stands on the page. `began`: opened again after the questions began."""
    now = b["basis"] or "original"
    choices = "".join(
        f'<label><input type="radio" name="cr-basis" value="{k}"{" checked" if k == now else ""}>'
        f'<span>{esc(label)}</span></label>' for k, label in BASES.items())

    def field(key, label, hint):
        return (f'<label class="pt-field"><span>{label}</span><input type="text" id="cr-b-{key}" data-bf="{key}" '
                f'maxlength="200" value="{esc(b[key])}" placeholder="{hint}"></label>')
    fields = ""
    if now != "original":
        fields = ('<div class="pt-basis-fields">'
                  + field("work", "Which one?", "The Chronicles of Amber")
                  + field("moment", "When in the story? (optional)", "Just after Patternfall")
                  + ('<label class="pt-field"><span>What’s different? (optional)</span><textarea id="cr-b-changes" '
                     'data-bf="changes" rows="2" maxlength="1000" placeholder="Her brother never fell">'
                     f'{esc(b["changes"])}</textarea></label>' if now == "altered" else "")
                  + '</div><p class="pt-dim">The AI often gets details wrong from memory. Adding a document about '
                    'them helps.</p>')
    return ('<fieldset class="pt-radio pt-basis" id="cr-basis"><legend>What are they based on?</legend>'
            f'<div class="pt-basis-pick">{choices}</div>{fields}'
            + ('<button class="pt-rpbtn" data-basis-done="1"><i class="mdi mdi-check"></i>Done</button>' if began else "")
            + '</fieldset>')


def row(iv: dict) -> str:
    """The draft's first row: what was chosen, and a way to change it until the character is generated."""
    now = iv.get("basis") or "original"
    said = BASES.get(now, "") + ("" if now == "original" else ": " + ". ".join(
        iv[k] for k in TEXTS if iv.get(k) and (k != "changes" or now == "altered")))
    inside = f'<span class="pt-asp-head"><b>Based on</b></span><span class="pt-asp-val">{esc(said)}</span>'
    if iv.get("status") in ("generated", "imported"):
        return f'<div class="pt-asp still">{inside}</div>'
    return f'<button class="pt-asp" data-basis-edit="1" title="Click to change">{inside}</button>'
