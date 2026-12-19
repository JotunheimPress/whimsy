"""Search and filter on a campaign's Cast tab (appcode/ui/cast_filter.py, used by ui/campaign.py).

    .venv/bin/python -m pytest -q tests/test_cast_filter.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "appcode"))

from ui.cast_filter import is_filtered, matches, select  # noqa: E402


def _m(mid, name, tier="side", presence="absent", status="active", **kw):
    return {"id": mid, "display_name": name, "tier": tier, "presence": presence, "status": status,
            "role": kw.pop("role", "npc"), **kw}


CAST = {m["id"]: m for m in [
    _m("p", "Brian Halden", tier="core", presence="present", role="player"),
    _m("h", "Hermione Granger", presence="present", aliases=["Mione"], notes="Owes Brian a favour"),
    _m("l", "Luna Lovegood", presence="nearby"),
    _m("u", "Lucius Malfoy", tier="associate", profile="Cold patriarch of the Malfoys"),
    _m("a", "Gringotts auctioneer", tier="ephemeral", presence="present"),
    _m("x", "Old porter", tier="ephemeral", status="disposable"),
    _m("r", "Rita Skeeter", tier="associate", status="archived"),
]}
EDGES = {("l", "p"): {"source": "l", "target": "p", "relation": "friend", "note": "Trusts him since the lake"},
         ("u", "p"): {"source": "u", "target": "p", "relation": "rival", "note": ""}}


def _ids(**kw):
    return sorted(m["id"] for m in select(CAST, EDGES, "p", **kw))


def test_no_filter_shows_everyone():
    assert _ids() == sorted(CAST)
    assert not is_filtered("  ", "", "")


def test_search_reads_name_alias_profile_notes_and_how_they_stand():
    assert _ids(query="luna") == ["l"]
    assert _ids(query="mione") == ["h"]                     # alias
    assert _ids(query="patriarch") == ["u"]                 # profile
    assert _ids(query="favour") == ["h"]                    # campaign notes
    assert _ids(query="lake") == ["l"]                      # edge note
    assert _ids(query="rival") == ["u"]                     # edge relation
    assert _ids(query="LUCIUS malfoy") == ["u"]             # every word, any case
    assert _ids(query="lucius granger") == []


def test_tier_filter_is_one_circle_of_active_members():
    assert _ids(tier="side") == ["h", "l"]
    assert _ids(tier="associate") == ["u"]                  # Rita is archived, not shown here
    assert _ids(tier="ephemeral") == ["a"]                  # the disposable porter is not active
    assert _ids(tier="archived") == ["r", "x"]


def test_presence_is_apart_from_tier():
    assert _ids(presence="present") == ["a", "h", "p"]      # core, side and ephemeral alike
    assert _ids(presence="nearby") == ["l"]
    assert _ids(tier="side", presence="present") == ["h"]


def test_filters_combine_with_search():
    assert _ids(query="lu", tier="associate") == ["u"]
    assert _ids(query="lu") == ["l", "u"]
    assert is_filtered("lu") and is_filtered(tier="side") and is_filtered(presence="nearby")


def test_a_member_with_missing_fields_still_matches():
    assert matches({"id": "q", "display_name": "Quill"}, None, "quill")
    assert not matches({"id": "q", "display_name": "Quill"}, None, "", "side")
