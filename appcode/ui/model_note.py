"""Where the story text goes (JotunheimPress/whimsy#74): narrative_engine's health says, per its text service,
whether the model's text is sent to a third party (`model.leaves_machine`, with `where`). When it is, the
user is told so where the model is shown. Plain functions, so tests can read them without a browser.
"""
from __future__ import annotations

NOTE = "leaves this machine"


def leaves(model: dict) -> bool:
    """Only a literal true counts, as in `bff.account._model`: "false" or "yes" must not tell the user their text
    goes elsewhere (the status bar reads narrative_engine's health as it comes)."""
    return isinstance(model, dict) and model.get("leaves_machine") is True


def status_label(name: str, model: dict) -> str:
    """The status bar's text for a model that's up: its name, shortened, and the note when the text leaves."""
    if leaves(model):
        return (name[:16] + ("…" if len(name) > 16 else "")) + f" · {NOTE}"
    return name[:28] + ("…" if len(name) > 28 else "")


def status_down(down: str, model: dict) -> str:
    """The status bar's text when something is down. While the story model itself is up (only KoboldCPP, which
    Create with AI and the card converter use, is down), the note still shows: it is about the story text."""
    if leaves(model) and model.get("online"):
        return f"{down} · story text {NOTE}"
    return down


def detail(model: dict) -> str:
    """One sentence for Settings and the status tooltip; empty while the text stays on this machine."""
    if not leaves(model):
        return ""
    where = str((model or {}).get("where") or "").strip()
    return f"Its text {NOTE}: it is sent to {where or 'an outside service'} to be written."
