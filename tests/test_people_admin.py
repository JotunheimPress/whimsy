"""An admin manages accounts in Settings → People (WHIMSY_SERVICES_PLAN.md D-48)."""
from __future__ import annotations

import asyncio

import pytest

from appcode.bff.account import Account
from tests.fake_auth import signed_in

PW = "a first password"


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def boss(jp_auth, narrative_engine):
    return Account(_user=signed_in(jp_auth, "Boss", admin=True).claims)


def _names(boss):
    return {u["name"]: u for u in run(boss.users())["users"]}


def test_added_renamed_and_deleted(jp_auth, boss):
    made = run(boss.add_user(" Ann ", PW))
    assert made["ok"] and made["name"] == "Ann"
    assert _names(boss)["Ann"]["can_play"] is True                      # nothing more to tick
    assert jp_auth.store.sign_in("Ann", PW)
    assert run(boss.rename_user(made["id"], "Anna"))["ok"]
    assert "Anna" in _names(boss) and "Ann" not in _names(boss)
    assert run(boss.delete_user(made["id"]))["ok"]
    assert "Anna" not in _names(boss)
    assert run(boss.add_user("Anna", PW))["ok"]                         # the name is free again


def test_what_is_refused_says_why(boss):
    run(boss.add_user("Ann", PW))
    assert run(boss.add_user("ANN", PW))["error"] == "That name is taken"
    assert run(boss.add_user("  ", PW))["error"] == "A name is needed."
    assert "characters" in run(boss.add_user("Bo", "short"))["error"]
    me = run(boss.users())["me"]
    assert run(boss.delete_user(me))["error"] == "An admin can't delete their own account"


@pytest.mark.parametrize("change", ["disable", "delete", "password"])
def test_an_open_page_stops_at_the_next_call(jp_auth, boss, change):
    ann = signed_in(jp_auth, "Ann")
    page = Account(_user=ann.claims)
    assert run(page.settings())["ok"]
    r = run({"disable": lambda: boss.set_user_disabled(ann.user.id, True),
             "delete": lambda: boss.delete_user(ann.user.id),
             "password": lambda: boss.set_user_password(ann.user.id, "another password")}[change]())
    assert r["ok"]
    if change == "password":                                            # its access token runs out by itself
        assert jp_auth.store.sign_in("Ann", "another password").password_reset_notice
    else:
        assert run(page.settings()).get("signed_out") is True


def test_only_an_admin(jp_auth, boss):
    ann = signed_in(jp_auth, "Ann")
    page, uid = Account(_user=ann.claims), ann.user.id
    for call in (page.users(), page.add_user("Bo", PW), page.rename_user(uid, "Bo"), page.set_user_password(uid, PW),
                 page.set_user_can_play(uid, True), page.set_user_disabled(uid, True), page.delete_user(uid)):
        assert run(call) == {"ok": False, "error": "Only an admin manages accounts."}
    for call in (Account().users(), Account().delete_user(uid)):
        assert run(call)["signed_out"] is True
    assert set(_names(boss)) >= {"Ann", "Boss"}
