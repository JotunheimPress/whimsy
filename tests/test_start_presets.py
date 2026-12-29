"""The "Start as" list of Where you start…, and who isn't offered its romance group."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "appcode"))

from services.ages import under_18
from ui import start_presets as sp

ALL = [p for _, ps in sp.GROUPS for p in ps]


def test_every_preset_fits_the_sliders_and_is_its_own():
    assert len({p[0] for p in ALL}) == len({p[1] for p in ALL}) == len({p[3] for p in ALL}) == len(ALL)
    for pid, label, hint, nums in ALL:
        assert label and hint and len(nums) == len(sp.AXES)
        assert all(0 <= n <= 100 and n % 5 == 0 for n in nums), pid            # the sliders move by 5
        v = sp.values(pid)
        assert v["emotional_intimacy"] <= v["trust"] + 20, pid                 # the engine's cap
        assert sp.matching(v) == pid
    assert sp.values("nope") == {} and sp.matching({"affection": 1}) == ""


def test_only_romance_has_attraction_and_it_can_be_left_out():
    left = sp.groups(romance=False)
    assert [g for g, _ in left] == ["Family", "Friends", "Rivals and enemies"]
    assert all(sp.values(p[0])["attraction"] == 0 for _, ps in left for p in ps)
    assert sp.matching(sp.values("dating"), romance=False) == ""


@pytest.mark.parametrize("age", ["17", "17, or 18 by spring", "12 years", "9yo", "16-17", "sixteen", "mid-teens", "Teenager",
                                 "a child", "looks 15"])
def test_under_18(age):
    assert under_18(age)


@pytest.mark.parametrize("age", ["", "18", "35", "late 30s", "19-20", "4,000 years", "Born 1985", "twenty-six", "ageless",
                                 "thirty-five", "early twenties"])
def test_not_under_18(age):
    assert not under_18(age)


def test_the_description_counts_only_without_an_age():
    assert under_18("", "Pip is a 14-year-old deckhand.") and under_18("", "", "A twelve year old.")
    assert not under_18("", "A 40-year-old captain with an 8-year-old boat.")
    assert not under_18("41", "He raises an 8-year-old daughter.")
