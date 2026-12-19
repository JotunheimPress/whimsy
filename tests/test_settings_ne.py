"""Settings are narrative_engine's (WHIMSY_SERVICES_PLAN.md S-10): the project's chat settings, read and
PATCHed there; the model and its context window from its health; the theme is the browser's own."""
import asyncio
import json

import httpx

from tests.fake_auth import signed_in

UP = {"ok": True, "store": {"up": True}, "model": {"online": True, "model": "koboldcpp/Cydonia", "context": 32768}}


def run(coro):
    return asyncio.run(coro)


def _health(ne, body=UP, status=200):
    ne.answer = lambda req: httpx.Response(status, json=body) if req.url.path == "/api/v1/health" else None


def _account(cur):
    from appcode.bff.account import Account
    return Account(_user=cur.claims)


def test_settings_are_the_projects_chat_settings_and_the_model_its_health(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    narrative_engine.chat_settings[cur.project] = {"summarize_after": 30, "recall_top_k": 7, "context_limit": 65536,
                                                   "intimacy": True, "default_player_id": ""}
    _health(narrative_engine)
    r = run(_account(cur).settings())
    assert r["ok"] and r["settings_error"] == ""
    assert r["settings"] == {"summarize_after": 30, "recall_top_k": 7, "context_limit": 65536}
    assert r["model"] == {"online": True, "model": "koboldcpp/Cydonia", "context": 32768, "where": "",
                          "leaves_machine": False}
    assert r["context"]["backend"] == 32768 and r["context"]["effective"] == 32768     # never above the model's
    assert 4096 in r["context"]["sizes"] and 131072 in r["context"]["sizes"]
    assert any(q.url.path == f"/api/v1/projects/{cur.project}/chat-settings" and q.method == "GET"
               for q in narrative_engine.requests)


def test_saving_patches_only_what_the_screen_edits(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    before = len(narrative_engine.calls("PATCH", "/chat-settings"))
    r = run(_account(cur).save_settings({"keep_recent": 8, "story_memory": False, "disable_thinking": True,
                                          "ui_theme": "moss", "default_player_id": "someone", "intimacy": False}))
    assert r["ok"] and r["settings"]["keep_recent"] == 8 and r["settings"]["story_memory"] is False
    patch = narrative_engine.calls("PATCH", "/chat-settings")[before:]
    assert [json.loads(p.content) for p in patch] == [{"keep_recent": 8, "story_memory": False}]
    assert narrative_engine.chat_settings[cur.project]["keep_recent"] == 8


def test_a_bound_narrative_engine_refuses_is_named(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    narrative_engine.answer = lambda req: httpx.Response(422, json={
        "type": "urn:narrative-engine:problem:invalid-request", "title": "Invalid request",
        "errors": [{"loc": ["body", "summarize_after"], "msg": "Input should be greater than or equal to 6"}]},
        headers={"content-type": "application/problem+json"}) if req.method == "PATCH" else None
    r = run(_account(cur).save_settings({"summarize_after": 2}))
    assert r == {"ok": False, "error": "summarize_after: Input should be greater than or equal to 6"}


def test_with_narrative_engine_down_the_account_part_still_shows(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    narrative_engine.down = True
    r = run(_account(cur).settings())
    assert r["ok"] and r["settings"] is None and r["settings_error"] and r["me"]["username"] == "Gale"
    assert r["model"] == {"online": False, "model": "", "context": None, "where": "", "leaves_machine": False}
    assert r["context"]["effective"] is None
    saved = run(_account(cur).save_settings({"keep_recent": 8}))
    assert saved["ok"] is False and saved.get("service_down")


def test_a_model_that_is_down_leaves_the_window_unknown(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    narrative_engine.chat_settings[cur.project] = {"context_limit": 16384}
    _health(narrative_engine, {"ok": False, "store": {"up": True}, "model": {"online": False, "model": "", "context": None}})
    r = run(_account(cur).settings())
    assert r["model"]["online"] is False and r["context"]["backend"] is None
    assert r["context"]["effective"] == 16384                  # what was chosen, until the model can say


def test_the_theme_is_the_browsers_own(jp_auth, narrative_engine):
    from appcode.bff.shell import Shell
    cur = signed_in(jp_auth, "Gale")
    assert not hasattr(Shell, "set_theme")
    r = run(Shell(_user=cur.claims).shell())
    assert r["ok"] and "theme" not in r


def test_the_thinking_switch_is_gone():
    from appcode.bff.account import SETTINGS
    assert "disable_thinking" not in SETTINGS


def test_a_window_of_zero_reads_as_unknown(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    _health(narrative_engine, {**UP, "model": {"online": True, "model": "m", "context": 0}})
    r = run(_account(cur).settings())
    assert r["model"]["context"] is None and r["context"]["backend"] is None and r["context"]["effective"] is None


def test_an_odd_health_answer_reads_as_unknown(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    for body in ({"model": "koboldcpp"}, ["not", "a", "dict"]):
        _health(narrative_engine, body)
        r = run(_account(cur).settings())
        assert r["ok"] and r["model"] == {"online": False, "model": "", "context": None, "where": "",
                                          "leaves_machine": False} and r["me"]


def test_text_that_leaves_the_machine_is_passed_on(jp_auth, narrative_engine):
    """narrative_engine's health says where the text goes (its ORACLE_API_PLAN.md D-7); Settings shows it (#74)."""
    cur = signed_in(jp_auth, "Gale")
    _health(narrative_engine, {**UP, "model": {**UP["model"], "where": "openrouter", "leaves_machine": True}})
    r = run(_account(cur).settings())
    assert (r["model"]["where"], r["model"]["leaves_machine"]) == ("openrouter", True)
    _health(narrative_engine, {**UP, "model": {**UP["model"], "leaves_machine": "yes"}})      # only true counts
    assert run(_account(cur).settings())["model"]["leaves_machine"] is False
