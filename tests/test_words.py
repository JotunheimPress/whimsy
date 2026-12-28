"""The names on the screens (CLEAR_START_PLAN.md D-1, WORLD_ERAS_PLAN.md D-1): a world has eras, a story in one is a
campaign and one run of it a playthrough. So "scenario" is in no text a person or Create's AI reads, and neither is
"setting" for a place. The code keeps both words. A test can't tell which "world" is meant: read those."""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Text for the model about the character card format, whose field is called that.
CARD_FORMAT = {"services/card_convert.py"}
# What is behind someone in a portrait, or around them in one chat; none of these is a World.
BACKDROP = {"appcode/ui/portraits.py", "appcode/ui/studio.py", "services/card_fields.py", *CARD_FORMAT}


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


def test_no_screen_calls_a_world_a_setting():
    files = [*(ROOT / "appcode").rglob("*.py"), *(ROOT / "services").glob("*.py"), *(ROOT / "whimsy_web").rglob("*.py")]
    found = [f"{f.relative_to(ROOT)}:{line}: {text.strip()[:80]}" for f in files if str(f.relative_to(ROOT)) not in BACKDROP
             for line, text in texts(f) if re.search(r"(?<![\w#/.\[-])setting(?![\w\"'\]-])|\b[Bb]uilds? on\b", text)]
    assert found == []


def test_what_narrative_engine_says_is_put_in_the_same_words():
    from services.ne_client import Refused, screen_words
    assert Refused(400, {"detail": "this scenario has no persona, and 2 campaigns use it"}).detail == (
        "this campaign has no persona, and 2 playthroughs use it")
    assert screen_words("Winter Campaign: that campaign's scenario-id") == "Winter Campaign: that playthrough's scenario-id"
    for said, shown in (("a setting isn't played in: pick one of its worlds", "a world isn't played in: pick one of its eras"),
                        ("Amber is a world, not a setting: a world can only build on a setting",
                         "Amber is an era, not a world: an era can only build on a world"),
                        ("2 world(s) build on this setting: delete them first (War, B)",
                         "2 era(s) build on this world: delete them first (War, B)"),
                        ("those settings aren't yours, and World Info, world.json and extra worlds",
                         "those settings aren't yours, and World Info, world.json and extra eras")):
        assert screen_words(said) == shown


def test_the_guide_does_not_either():
    page = (ROOT / "whimsy_web/assets/help.html").read_text(encoding="utf-8")
    assert not re.search(r"scenario|\bsetting\b", re.sub(r"(?s)<pre>.*?</pre>", "", page), re.I)
    # Shown as it is, not through a template: a template's marks would be read by the player.
    assert "{%" not in page and "#}" not in page
    from html.parser import HTMLParser
    open_tags = []

    class Check(HTMLParser):
        def handle_starttag(self, tag, attrs):
            open_tags.append(tag)

        def handle_endtag(self, tag):
            assert open_tags.pop() == tag, self.getpos()
    Check().feed(page)
    assert open_tags == []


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


def test_playthroughs_are_named_only_where_there_are_several():
    import sys
    sys.path.insert(0, str(ROOT / "appcode"))
    from ui.campaign_row import lead_text, play_words
    assert play_words({"id": "s", "plays": []}) == ("", "Play")
    assert play_words({"id": "s", "plays": [1]}) == ("Continue", "Play it again from the start")
    assert play_words({"id": "s", "plays": [1, 2]}) == ("", "Play it again from the start")
    assert play_words({"id": "", "plays": [1]}) == ("Continue", "") and play_words({"id": "", "plays": [1, 2]}) == ("", "")
    one = {"scenarios": [{"id": "s"}], "campaigns": [{"scenario_id": "s"}, {"scenario_id": ""}, {"scenario_id": ""}]}
    assert lead_text(one) == "1 campaign. A campaign is a story you play in an era of a world."
    assert lead_text({**one, "campaigns": [{"scenario_id": "s"}] * 2}).startswith("1 campaign, 2 playthroughs. ")
