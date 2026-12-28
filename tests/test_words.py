"""The names on the screens (WORLD_ERAS_PLAN.md S-1, D-1): a story is a campaign and one run of it a playthrough, so
"scenario" is in no text a person or Create's AI reads. The code keeps the word (D-2)."""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Text for the model about the character card format, whose field is called that.
CARD_FORMAT = {"services/card_convert.py"}


def texts(path: Path):
    """The strings of a file that read as text, without docstrings: (line, text), HTML's attributes left out
    except the ones that are shown."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and n.body and isinstance(n.body[0], ast.Expr)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
            text = re.sub(r"(?<![\w-])(?!title|placeholder|alt)[\w-]+=\"[^\"]*(\"|$)", " ", n.value)
            if re.search(r"[A-Z ]", text.strip()):
                yield n.lineno, text


def test_no_screen_says_scenario():
    files = [*(ROOT / "appcode").rglob("*.py"), *(ROOT / "services").glob("*.py"), *(ROOT / "whimsy_web").rglob("*.py")]
    found = [f"{f.relative_to(ROOT)}:{line}: {text.strip()[:80]}" for f in files if str(f.relative_to(ROOT)) not in CARD_FORMAT
             for line, text in texts(f) if re.search(r"(?<![\w#/-])scenarios?(?![\w-])", text, re.I)]
    assert found == []


def test_what_narrative_engine_says_is_put_in_the_same_words():
    from services.ne_client import Refused, screen_words
    assert Refused(400, {"detail": "this scenario has no persona, and 2 campaigns use it"}).detail == (
        "this campaign has no persona, and 2 playthroughs use it")
    assert screen_words("Winter Campaign: that campaign's scenario-id") == "Winter Campaign: that playthrough's scenario-id"


def test_the_guide_does_not_either():
    page = (ROOT / "whimsy_web/assets/help.html").read_text(encoding="utf-8")
    assert not re.search(r"scenario", page, re.I)


def test_a_campaign_is_listed_with_its_playthroughs():
    import sys
    sys.path.insert(0, str(ROOT / "appcode"))
    from ui.campaign_row import DELETED, NO_CAMPAIGN, groups
    data = {"scenarios": [{"id": "s1", "name": "Arrival", "world": "Harbor", "world_id": "w"},
                          {"id": "s2", "name": "The Vault", "world": "Harbor", "world_id": "w"},
                          {"id": "s3", "name": "Winter", "world": "Coast", "world_id": "c"}],
            "campaigns": [{"id": "a", "name": "First run", "scenario_id": "s1", "scenario": "Arrival", "updated_at": "2026-01-01"},
                          {"id": "b", "name": "Heist", "scenario_id": "s2", "scenario": "The Vault", "updated_at": "2026-03-01"},
                          {"id": "c", "name": "Second run", "scenario_id": "s1", "scenario": "Arrival", "updated_at": "2026-02-01"},
                          {"id": "d", "name": "Just walking", "scenario_id": "", "world": "Harbor", "updated_at": "2026-04-01"},
                          {"id": "e", "name": "Lost", "scenario_id": "gone", "updated_at": "2026-05-01"}]}

    def shape(q=""):
        return [(g["name"], [c["id"] for c in g["plays"]]) for g in groups(data, q)]
    assert shape() == [("The Vault", ["b"]), ("Arrival", ["c", "a"]), ("Winter", []), (NO_CAMPAIGN, ["d"]), (DELETED, ["e"])]
    assert shape("second") == [("Arrival", ["c"])] and shape("winter") == [("Winter", [])] and shape("nothing") == []
    assert groups({}) == []
    assert [g["id"] for g in groups(data)] == ["s2", "s1", "s3", "", ""]         # only these can be started
