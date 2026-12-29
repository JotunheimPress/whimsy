"""The Writing style box of a World, an era and a campaign: its HTML and what it holds. No browser imports.

narrative_engine puts the style among the narrator's rules, so one that came in a file or from the Hub is off
(`writing_style_off`) until someone here ticks it (its WRITING_STYLE_PLAN.md D-1, D-2)."""
from __future__ import annotations

STYLE_MAX = 1200                         # narrative_engine's models.STYLE_MAX
GUIDE = "https://github.com/JotunheimPress/whimsy/wiki/Writing-Styles"
WHERE = {"World": "Every era and campaign in this World uses it, unless it has a style of its own.",
         "era": "Used instead of its World's. A campaign's own style comes before it.",
         "campaign": "Used instead of the era's and the World's."}


def style_box(item: dict, prefix: str, what: str, esc) -> str:
    off = bool(item.get("writing_style_off") and item.get("writing_style"))
    return ('<label>Writing style'
            f'<textarea id="{prefix}-style-text" rows="4" maxlength="{STYLE_MAX}" placeholder="Short, dry sentences. People say '
            f'less than they mean. End on a small, concrete detail.">{esc(item.get("writing_style") or "")}</textarea></label>'
            f'<label class="pt-check plain"><input type="checkbox" id="{prefix}-style-on"{"" if off else " checked"}>'
            'Use this writing style</label>'
            + ('<p class="pt-dim pt-open-tip"><b>Not in use.</b> If it came with a file or from the Hub, read it before you tick '
               'this: the AI follows it as one of its rules.</p>' if off else "")
            + f'<p class="pt-dim pt-open-tip">How the sentences sound, for the narrator and a core AI character. {WHERE[what]} '
              f'<a href="{GUIDE}" target="_blank" rel="noopener">Examples to copy</a></p>')


def read_style(panel, prefix: str) -> dict:
    text = " ".join(str(panel.querySelector(f"#{prefix}-style-text").value).split())
    return {"writing_style": text,
            "writing_style_off": bool(text) and not bool(panel.querySelector(f"#{prefix}-style-on").checked)}


def waiting(item: dict) -> bool:
    """It has a style that isn't used."""
    return bool(item.get("writing_style") and item.get("writing_style_off"))
