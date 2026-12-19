"""Signing in through jp-auth, and each player's project (WHIMSY_SERVICES_PLAN.md S-3), through the real web
app (service.py) as a browser does where it matters, with the fake jp-auth behind it (tests/fake_auth.py,
npc_maker's) and the fake narrative_engine (tests/conftest.py).

    .venv/bin/python -m pytest -q tests/test_web_sign_in.py
"""
from __future__ import annotations

import asyncio
import base64
import html
import json
import re
import stat
import time

import httpx
import pytest
from fastapi.testclient import TestClient

import main
from whimsy_web import auth
from services import web_sessions
from tests.fake_auth import PASSWORD, signed_in

ADMIN_PW = "admin password 1"


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="module")
def web():
    import service
    return service.app


@pytest.fixture
def browser(web):
    with TestClient(web, base_url="http://127.0.0.1:7861", follow_redirects=False) as c:
        yield c


def _sign_in(c, name, password):
    page = c.get("/whimsy/login")
    token = re.search(r'name="login_csrf_token" value="([^"]+)"', page.text).group(1)
    return c.post("/whimsy/auth/user", data={"email": name, "password": password, "login_csrf_token": token},
                  headers={"accept": "text/html"})          # as a browser's form post


def _cookie_payloads(c) -> str:
    """Every cookie the browser holds, decoded as far as it can be (Starlette's are base64 JSON + a signature)."""
    out = []
    for name, value in c.cookies.items():
        out.append(f"{name}={value}")
        head = value.split(".")[0]
        try:
            out.append(base64.b64decode(head + "=" * (-len(head) % 4)).decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001
            pass
    return "\n".join(out)


def _admin(jp):
    return next((a for a in jp.store.accts.values() if a.is_admin), None) or jp.store.create_admin("Root Admin", ADMIN_PW)


def _person(jp, name, can_create=True):
    boss = _admin(jp)
    _, code = jp.store.create_invite(boss.id)
    made = jp.store.create_account(code, name, PASSWORD)
    if can_create:
        jp.store.update_account(boss.id, made.id, can_create_projects=True)
    return made


def _sessions():
    return sorted((main.AUTH / "sessions").glob("*.json")) if (main.AUTH / "sessions").exists() else []


def _projects(jp, account_id):
    return [(p.name, r) for p, r in jp.store.projects_of(account_id)]


# ---- the browser ----------------------------------------------------------------------------------
def test_signing_in_keeps_every_token_out_of_the_browser(browser, jp_auth):
    for f in _sessions():
        f.unlink()
    _person(jp_auth, "Gale")
    r = _sign_in(browser, "gale", PASSWORD)
    assert r.status_code == 303 and r.headers["location"].endswith("/whimsy/")
    held = _cookie_payloads(browser)
    assert '"session"' in held
    for secret in list(jp_auth.store.sessions) + [tok for tok, *_ in auth._tokens.values()]:
        assert secret not in held
    assert '"eyJ' not in held and "refresh_token" not in held           # no JWT, no token field, in any cookie
    [f] = _sessions()
    assert re.fullmatch(r"[0-9a-f]{64}\.json", f.name)                  # only the id's hash names it
    assert stat.S_IMODE(f.stat().st_mode) == 0o600
    row = json.loads(f.read_text())
    assert row["account_name"] == "Gale" and row["refresh_token"] in jp_auth.store.sessions


@pytest.mark.parametrize("case, expect", [("wrong", "bad"), ("disabled", "off"), ("down", "down")])
def test_a_failed_sign_in_comes_back_to_the_form_saying_why(browser, jp_auth, case, expect):
    from whimsy_web.sign_in_failover import MESSAGES
    for f in _sessions():
        f.unlink()
    p = _person(jp_auth, "Gale")
    if case == "disabled":
        jp_auth.store.update_account(_admin(jp_auth).id, p.id, disabled=True)
    if case == "down":
        jp_auth.backend.down = True
    r = _sign_in(browser, "Gale", "not the password" if case == "wrong" else PASSWORD)
    assert r.status_code == 303 and r.headers["location"] == f"/whimsy/login?e={expect}"
    page = browser.get(r.headers["location"])
    assert MESSAGES[expect] in page.text and "Have an invite code?" in page.text
    assert _sessions() == []


def test_signing_up_with_an_invite(browser, jp_auth):
    admin = _admin(jp_auth)
    _, code = jp_auth.store.create_invite(admin.id)
    form = browser.get("/pmedia/signup")
    assert form.status_code == 200 and 'name="code"' in form.text and "Whimsy" in form.text
    bad = browser.post("/pmedia/signup", data={"code": code, "name": "Pal", "password": PASSWORD, "again": "different!!"})
    assert bad.status_code == 400 and "The two passwords" in bad.text and PASSWORD not in bad.text and code not in bad.text
    ok = browser.post("/pmedia/signup", data={"code": code, "name": "Pal", "password": PASSWORD, "again": PASSWORD})
    assert ok.status_code == 303 and ok.headers["location"] == "/whimsy/login?e=made"
    assert "Your account is ready" in browser.get(ok.headers["location"]).text
    again = browser.post("/pmedia/signup", data={"code": code, "name": "Other", "password": PASSWORD, "again": PASSWORD})
    assert again.status_code == 400 and "can't be used" in html.unescape(again.text)
    assert _sign_in(browser, "Pal", PASSWORD).status_code == 303


def test_signing_out_ends_the_session_at_jp_auth_too(browser, jp_auth):
    for f in _sessions():
        f.unlink()
    p = _person(jp_auth, "Gale")
    _sign_in(browser, "Gale", PASSWORD)
    assert [s for s in jp_auth.store.sessions.values() if s[0] == p.id] and _sessions()
    csrf = next(v for k, v in browser.cookies.items() if k.endswith("csrf"))
    r = browser.post("/whimsy/auth/logout", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 302 and r.headers["location"] == "/whimsy/login"
    assert _sessions() == []
    assert not [s for s in jp_auth.store.sessions.values() if s[0] == p.id]


def test_a_signed_in_browser_reaches_its_library_and_a_signed_out_one_does_not(browser, jp_auth):
    _person(jp_auth, "Gale")
    assert browser.get("/pmedia/help.html").status_code == 401
    _sign_in(browser, "Gale", PASSWORD)
    assert browser.get("/pmedia/help.html").status_code == 200


# ---- the project ------------------------------------------------------------------------------------
def test_the_first_sign_in_makes_the_project_once_and_turns_intimacy_on(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    assert _projects(jp_auth, cur.user.id) == [("Whimsy: Gale", "owner")]
    pid = next(iter(jp_auth.store.projects))
    assert cur.project == pid
    [patch] = narrative_engine.calls("PATCH", "/chat-settings")
    assert patch.url.path == f"/api/v1/projects/{pid}/chat-settings" and json.loads(patch.content) == {"intimacy": True}
    assert web_sessions.project_of(cur.user.id) == (pid, True)

    again = run(auth.ctx_for(run(auth.authenticate("Gale", PASSWORD))))
    assert again.project == pid and len(jp_auth.store.projects) == 1
    assert len(narrative_engine.calls("PATCH", "/chat-settings")) == 1       # a ready project is left alone


def test_a_project_whose_record_was_lost_is_found_by_its_name(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    (main.AUTH / "projects" / f"{cur.user.id}.json").unlink()
    again = run(auth.ctx_for(run(auth.authenticate("Gale", PASSWORD))))
    assert again.project == cur.project and len(jp_auth.store.projects) == 1


def test_only_a_project_the_player_owns_is_taken_and_the_oldest_of_them(jp_auth, narrative_engine):
    gale = _person(jp_auth, "Gale")
    other = _person(jp_auth, "Other")
    theirs = jp_auth.store.create_project(other.id, "Whimsy: Gale")          # Gale only a member of it
    jp_auth.store.set_member(other.id, theirs.id, gale.id, "editor")
    jp_auth.store.projects[theirs.id] = theirs.__class__(theirs.id, theirs.name, theirs.created_at.replace(year=2019))
    first = jp_auth.store.create_project(gale.id, "Whimsy: Gale")
    jp_auth.store.projects[first.id] = first.__class__(first.id, first.name, first.created_at.replace(year=2020))
    jp_auth.store.create_project(gale.id, "Whimsy: Gale")
    cur = run(auth.ctx_for(run(auth.authenticate("Gale", PASSWORD))))
    assert cur.project == first.id and len(jp_auth.store.projects) == 3


def test_a_project_deleted_in_jp_auth_is_made_again(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    jp_auth.store.delete_project(cur.user.id, cur.project)
    again = run(auth.ctx_for(run(auth.authenticate("Gale", PASSWORD))))
    assert again.project and again.project != cur.project
    assert _projects(jp_auth, cur.user.id) == [("Whimsy: Gale", "owner")]


def test_a_project_made_while_narrative_engine_is_down_gets_its_settings_later(jp_auth, narrative_engine):
    narrative_engine.down = True
    cur = signed_in(jp_auth, "Gale")
    assert cur.project and web_sessions.project_of(cur.user.id) == (cur.project, False)
    narrative_engine.down = False
    run(auth.authenticate("Gale", PASSWORD))
    assert web_sessions.project_of(cur.user.id) == (cur.project, True)
    assert len(jp_auth.store.projects) == 1


def test_an_account_that_cant_make_projects_signs_in_without_one_until_it_may(jp_auth, narrative_engine, monkeypatch):
    from appcode.bff.shell import Shell

    gale = _person(jp_auth, "Gale", can_create=False)
    claims = run(auth.authenticate("Gale", PASSWORD))
    jp_auth.store.update_account(_admin(jp_auth).id, gale.id, can_create_projects=True)
    cur = run(auth.ctx_for(claims))
    assert cur is not None and cur.project == "" and jp_auth.store.projects == {}   # tried again only after CHECK_S
    assert run(Shell(_user=claims).shell())["project"] is False
    monkeypatch.setattr(auth, "CHECK_S", 0.0)
    now = run(auth.ctx_for(claims))
    assert now.project and now.project in jp_auth.store.projects
    assert web_sessions.get(cur.session).project_id == now.project      # kept for later calls
    assert run(Shell(_user=claims).shell())["project"] is True


def test_a_project_found_later_keeps_the_refresh_token_made_meanwhile(jp_auth, narrative_engine, monkeypatch):
    gale = _person(jp_auth, "Gale", can_create=False)
    claims = run(auth.authenticate("Gale", PASSWORD))
    h = auth._hash(claims["session"])
    jp_auth.store.update_account(_admin(jp_auth).id, gale.id, can_create_projects=True)
    monkeypatch.setattr(auth, "CHECK_S", 0.0)
    auth._tokens.clear()                                              # this call refreshes, then finds the project
    cur = run(auth.ctx_for(claims))
    assert cur.project
    row = web_sessions.get(h)
    assert row.project_id == cur.project
    assert jp_auth.store.sessions[row.refresh_token][2] is None       # the newest token, not one already spent
    auth._tokens.clear()
    assert run(auth.access_token(h))                                  # the kept token still works


def test_two_first_sign_ins_at_once_make_one_project(jp_auth, narrative_engine):
    _person(jp_auth, "Gale")

    async def both():
        return await asyncio.gather(auth.authenticate("Gale", PASSWORD), auth.authenticate("Gale", PASSWORD))

    a, b = run(both())
    pa = web_sessions.get(auth._hash(a["session"])).project_id
    pb = web_sessions.get(auth._hash(b["session"])).project_id
    assert pa == pb and len(jp_auth.store.projects) == 1


def test_a_slow_project_lookup_still_signs_in_and_is_tried_again(jp_auth, narrative_engine, monkeypatch):
    _person(jp_auth, "Gale")
    real = auth._project

    async def slow(access, account):
        await asyncio.sleep(0.3)
        return await real(access, account)
    monkeypatch.setattr(auth, "_project", slow)
    monkeypatch.setattr(auth, "PROJECT_SIGN_IN_S", 0.05)
    claims = run(auth.authenticate("Gale", PASSWORD))
    assert claims and web_sessions.get(auth._hash(claims["session"])).project_id == ""
    monkeypatch.setattr(auth, "_project", real)
    monkeypatch.setattr(auth, "CHECK_S", 0.0)
    assert run(auth.ctx_for(claims)).project


def test_a_session_ended_while_its_token_refreshes_is_signed_out(jp_auth, monkeypatch):
    cur = signed_in(jp_auth, "Gale")
    real = web_sessions.set_refresh

    def ended_meanwhile(h, token):
        web_sessions.delete(h)                                       # Sign out in another tab
        return real(h, token)
    monkeypatch.setattr(web_sessions, "set_refresh", ended_meanwhile)
    monkeypatch.setattr(auth, "CHECK_S", 0.0)
    auth._tokens.clear()
    with pytest.raises(auth.SignedOut):
        run(auth.access_token(cur.session))
    assert run(auth.ctx_for(cur.claims)) is None


# ---- each call ------------------------------------------------------------------------------------
def test_a_disabled_account_is_signed_out_on_its_next_call(jp_auth, monkeypatch):
    cur = signed_in(jp_auth, "Gale")
    assert run(auth.ctx_for(cur.claims)).user.username == "Gale"
    jp_auth.store.update_account(_admin(jp_auth).id, cur.user.id, disabled=True)
    monkeypatch.setattr(auth, "CHECK_S", 0.0)
    assert run(auth.ctx_for(cur.claims)) is None
    assert web_sessions.get(cur.session) is None


def test_jp_auth_down_keeps_a_signed_in_page_until_its_token_runs_out(jp_auth, monkeypatch):
    cur = signed_in(jp_auth, "Gale")
    monkeypatch.setattr(auth, "CHECK_S", 0.0)
    jp_auth.backend.down = True
    assert run(auth.ctx_for(cur.claims)).user.username == "Gale"
    auth._tokens[cur.session] = (auth._tokens[cur.session][0], time.monotonic() + 30, auth._tokens[cur.session][2])   # within the margin: due
    assert run(auth.ctx_for(cur.claims)) is None                         # can't refresh, can't check
    assert web_sessions.get(cur.session) is not None                     # but not thrown away
    jp_auth.backend.down = False
    assert run(auth.ctx_for(cur.claims)).user.username == "Gale"


def test_a_refresh_keeps_the_new_refresh_token(jp_auth):
    cur = signed_in(jp_auth, "Gale")
    before = web_sessions.get(cur.session).refresh_token
    auth._tokens.clear()
    assert run(auth.access_token(cur.session))
    after = web_sessions.get(cur.session).refresh_token
    assert after != before and after in jp_auth.store.sessions
    auth._tokens.clear()
    assert run(auth.access_token(cur.session))                           # the kept one works


def test_two_tabs_refreshing_at_once_ask_jp_auth_once(jp_auth):
    cur = signed_in(jp_auth, "Gale")
    auth._tokens.clear()
    jp_auth.store.calls.clear()

    async def both():
        return await asyncio.gather(auth.access_token(cur.session), auth.access_token(cur.session))

    a, b = run(both())
    assert a == b and jp_auth.store.calls.count("token") == 1


def test_a_refresh_token_write_that_fails_once_is_tried_again(jp_auth, monkeypatch):
    cur = signed_in(jp_auth, "Gale")
    real, calls = web_sessions.set_refresh, []

    def blink(h, token):
        calls.append(h)
        if len(calls) == 1:
            raise OSError("disk blinked")
        return real(h, token)
    monkeypatch.setattr(web_sessions, "set_refresh", blink)
    auth._tokens.clear()
    run(auth.access_token(cur.session))
    assert len(calls) == 2
    auth._tokens.clear()
    assert run(auth.access_token(cur.session))                           # the stored refresh token still works


def test_the_session_cookie_names_nothing_but_the_session(jp_auth):
    claims = run(auth.authenticate(_person(jp_auth, "Gale").name, PASSWORD))
    assert list(claims) == ["session"] and json.dumps(claims).count(".") == 0


def test_a_cookie_for_no_session_file_is_signed_out():
    assert run(auth.ctx_for({"session": "made up"})) is None
    assert run(auth.ctx_for({})) is None and run(auth.ctx_for(None)) is None
    assert web_sessions.get("../../etc/passwd") is None
    with pytest.raises(ValueError):
        web_sessions.create(web_sessions.WebSession("../projects/x", "a", "A", False, "r"))


# ---- the account screen ---------------------------------------------------------------------------
def test_changing_your_password_keeps_this_browser_and_ends_the_others(jp_auth):
    from appcode.bff.account import Account

    here = signed_in(jp_auth, "Gale")
    there = run(auth.authenticate("Gale", PASSWORD))
    assert run(Account(_user=here.claims).change_password("wrong one!!", "a new password"))["error"] == \
        "The current password is wrong."
    assert "10–256" in run(Account(_user=here.claims).change_password(PASSWORD, "short"))["error"]
    assert run(Account(_user=here.claims).change_password(PASSWORD, "a new password"))["ok"]
    auth._checked.clear()
    auth._tokens.clear()                                            # make both ask jp-auth again
    assert run(auth.ctx_for(here.claims)) is not None
    assert run(auth.ctx_for(there)) is None


def test_changing_your_password_with_a_token_due_keeps_the_new_refresh_token(jp_auth):
    """The access token is fetched first: refreshing it replaces the refresh token, which is the one to keep."""
    from appcode.bff.account import Account

    here = signed_in(jp_auth, "Gale")
    auth._tokens[here.session] = (auth._tokens[here.session][0], time.monotonic() + 30, auth._tokens[here.session][2])   # within the margin
    assert run(Account(_user=here.claims).change_password(PASSWORD, "a new password"))["ok"]
    auth._checked.clear()
    auth._tokens.clear()
    assert run(auth.ctx_for(here.claims)) is not None


def test_the_settings_screen_has_no_account_admin(jp_auth):
    from appcode.bff.account import Account

    boss = signed_in(jp_auth, "Boss", admin=True)
    r = run(Account(_user=boss.claims).settings())
    assert r["me"] == {"username": "Boss", "role": "admin"} and r["password"] == {"min": 10, "max": 256}
    for gone in ("users", "create_user", "delete_user", "reset_password", "copy_to_user", "copy_sources"):
        assert not hasattr(Account, gone), gone


# ---- the top bar ------------------------------------------------------------------------------------
def test_the_status_names_each_service(jp_auth, narrative_engine, monkeypatch):
    from appcode.bff.shell import Shell

    async def kobold():
        return {"online": True, "model": "koboldcpp/m"}
    monkeypatch.setattr(main.kobold, "check_status", kobold)
    up = {"ok": True, "store": {"up": True}, "model": {"online": True, "model": "koboldcpp/m", "context": 32768}}
    narrative_engine.answer = lambda req: httpx.Response(200, json=up)
    r = run(Shell().status())
    assert r["jp_auth"] is True and r["narrative_engine"] == up and r["kobold"]["online"]
    assert narrative_engine.requests[-1].url.path == "/api/v1/health"

    jp_auth.backend.down = True
    narrative_engine.down = True
    r = run(Shell().status())
    assert r["jp_auth"] is False and r["narrative_engine"] is None and r["ok"]


def test_no_secret_is_kept_beside_the_sessions(jp_auth):
    cur = signed_in(jp_auth, "Gale")
    names = sorted(p.name for p in main.AUTH.iterdir())
    assert "INITIAL_PASSWORD" not in names                       # no seeded admin any more
    assert stat.S_IMODE((main.AUTH / "projects" / f"{cur.user.id}.json").stat().st_mode) == 0o600


def test_a_session_left_behind_is_ended_and_one_in_use_is_kept(jp_auth):
    import os
    for f in _sessions():
        f.unlink()
    old, new = signed_in(jp_auth, "Old Tab"), signed_in(jp_auth, "New Tab")
    old_h, new_h = auth._hash(old.claims["session"]), auth._hash(new.claims["session"])
    gone = time.time() - auth.DEAD_AFTER_S - 60
    os.utime(web_sessions._session_file(old_h), (gone, gone))
    near = time.time() - auth.DEAD_AFTER_S + 600
    os.utime(web_sessions._session_file(new_h), (near, near))
    assert run(auth.sweep()) == 1
    assert web_sessions.get(old_h) is None and web_sessions.get(new_h) is not None
    owners = {s[0] for s in jp_auth.store.sessions.values()}
    assert old.user.id not in owners and new.user.id in owners          # ended at jp-auth, not only here


def test_signing_in_sweeps_away_sessions_left_behind(jp_auth):
    import os
    for f in _sessions():
        f.unlink()
    old = signed_in(jp_auth, "Old Tab")
    h = auth._hash(old.claims["session"])
    gone = time.time() - auth.DEAD_AFTER_S - 60
    os.utime(web_sessions._session_file(h), (gone, gone))

    async def sign_in_and_wait():
        await auth.authenticate("Old Tab", PASSWORD)
        await auth._sweeping
    run(sign_in_and_wait())
    assert web_sessions.get(h) is None and len(_sessions()) == 1


def test_a_session_is_only_swept_once_its_cookie_cannot_be_alive():
    """No cookie outlives pytincture's absolute session age, which service.py leaves at its default."""
    import dataclasses

    from pytincture.configuration import PytinctureConfig
    life = next(f for f in dataclasses.fields(PytinctureConfig) if f.name == "session_absolute_max_age_seconds")
    assert auth.DEAD_AFTER_S >= life.default
    assert "session_absolute_max_age" not in (main.BASE / "service.py").read_text()   # else compare with that


# ---- the access token is for the player's project (NPC_MAKER_PLAN.md S-1, D-3) ---------------------
def _claims_of(token: str) -> dict:
    body = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def test_a_signed_in_sessions_token_is_for_its_project_as_its_owner(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    got = _claims_of(run(auth.access_token(cur.session)))
    assert got["project_id"] == cur.project and got["role"] == "owner"
    before = jp_auth.store.calls.count("token")
    assert _claims_of(run(auth.access_token(cur.session)))["project_id"] == cur.project
    assert jp_auth.store.calls.count("token") == before                  # kept, not asked again


def test_a_token_cached_for_no_project_is_replaced_at_the_next_call(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    old = run(auth.access_token(cur.session))
    t = auth._tokens[cur.session]
    auth._tokens[cur.session] = (t[0], t[1], "")                         # as a session from before this change
    new = run(auth.access_token(cur.session))
    assert new != old and _claims_of(new)["project_id"] == cur.project
    assert jp_auth.store.sessions[web_sessions.get(cur.session).refresh_token][2] is None   # the newest kept


def test_a_session_without_a_project_gets_an_account_token_then_a_project_one(jp_auth, narrative_engine, monkeypatch):
    gale = _person(jp_auth, "Gale", can_create=False)
    claims = run(auth.authenticate("Gale", PASSWORD))
    h = auth._hash(claims["session"])
    assert not _claims_of(run(auth.access_token(h))).get("project_id")      # no project yet: the account's
    jp_auth.store.update_account(_admin(jp_auth).id, gale.id, can_create_projects=True)
    monkeypatch.setattr(auth, "CHECK_S", 0.0)
    cur = run(auth.ctx_for(claims))
    assert cur.project
    got = _claims_of(run(auth.access_token(h)))
    assert got["project_id"] == cur.project and got["role"] == "owner"


def test_a_project_token_refresh_jp_auth_refuses_still_signs_out(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    run(auth.access_token(cur.session))
    jp_auth.store.sessions.clear()                                       # every session ended at jp-auth
    auth._tokens.clear()
    with pytest.raises(auth.SignedOut):
        run(auth.access_token(cur.session))
