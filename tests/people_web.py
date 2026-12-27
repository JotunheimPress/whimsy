"""Settings → People in a real browser, against a fake jp-auth and nothing else (WHIMSY_SERVICES_PLAN.md D-48).

    CHROME=… uv run --with playwright python tests/people_web.py     # needs .venv and the browser wheel

Starts its own fake jp-auth and Whimsy on loopback ports with a throwaway library, and stops both.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
AUTH_PORT, PORT = 18091, 7891
URL, ADMIN, ADMIN_PW, PW = f"http://127.0.0.1:{PORT}", "Smoke", "smoke admin pw", "first password"
SHOTS = Path(os.environ.get("SHOTS") or tempfile.mkdtemp(prefix="whimsy-people-"))


def up(url: str) -> None:
    for _ in range(80):
        try:
            urllib.request.urlopen(url, timeout=2)
            return
        except OSError:
            time.sleep(0.25)
    raise SystemExit(f"{url} did not start")


def sign_in(page, name: str, password: str) -> None:
    page.goto(f"{URL}/whimsy/#/settings")
    page.wait_for_selector("input[name=email]", timeout=30_000)
    page.fill("input[name=email]", name)
    page.fill("input[name=password]", password)
    page.keyboard.press("Enter")


def steps(browser) -> None:
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    sign_in(page, ADMIN, ADMIN_PW)
    page.wait_for_function("location.pathname.startsWith('/whimsy') && !location.pathname.includes('login')")
    page.evaluate("location.hash = '#/settings'")

    def row(name):
        return page.locator(f'.pt-urow[data-name="{name}"]')

    def answer(label, text=None):
        box = page.locator(".wapyt-msg-overlay").last
        box.wait_for(timeout=10_000)
        if text is not None:
            box.locator("input").fill(text)
        box.get_by_role("button", name=label, exact=True).click()

    row(ADMIN).wait_for(timeout=120_000)
    assert row(ADMIN).locator('[data-person="delete"]').count() == 0, "no deleting yourself"
    for name in ("Ann", '<b>"Bo"</b>'):
        page.fill("#new-name", name)
        page.fill("#new-pass", PW)
        page.click('[data-act="add-person"]')
        page.wait_for_function("document.querySelector('#new-name').value === ''", timeout=10_000)
    page.wait_for_function("document.querySelectorAll('.pt-urow').length === 3", timeout=10_000)
    assert page.locator(".pt-urow b b").count() == 0, "a name is text, never markup"
    assert row("Ann").locator("[data-play]").is_checked()
    page.locator("#set-people").screenshot(path=str(SHOTS / "people.png"))

    row("Ann").locator('[data-person="rename"]').click()
    answer("Rename", "Anna")
    row("Anna").wait_for(timeout=10_000)
    row("Anna").locator('[data-person="password"]').click()
    answer("Set password", "second password")
    page.locator("text=Anna has a new password.").wait_for(timeout=10_000)
    other = browser.new_context().new_page()
    sign_in(other, "Anna", "second password")
    other.wait_for_selector("#pt-user", timeout=120_000)
    other.evaluate("location.hash = '#/settings'")
    other.wait_for_selector("#set-account", timeout=30_000)
    assert other.locator("#set-people").count() == 0, "only an admin sees People"

    row("Anna").locator('[data-person="disable"]').click()
    answer("Disable")
    row("Anna").locator('[data-person="enable"]').click(timeout=10_000)
    row("Anna").locator('[data-person="disable"]').wait_for(timeout=10_000)
    row("Anna").locator("[data-play]").click()
    page.wait_for_function("!document.querySelector('.pt-urow[data-name=Anna] [data-play]').checked", timeout=10_000)
    row("Anna").locator('[data-person="delete"]').click()
    answer("Cancel")
    assert row("Anna").count() == 1, "Cancel deletes nothing"
    row("Anna").locator('[data-person="delete"]').click()
    page.wait_for_timeout(300)
    page.screenshot(path=str(SHOTS / "delete.png"))
    answer("Delete")
    row("Anna").wait_for(state="detached", timeout=10_000)
    page.set_viewport_size({"width": 400, "height": 860})
    page.wait_for_timeout(300)
    page.locator("#set-people").screenshot(path=str(SHOTS / "people-phone.png"))
    wide = page.evaluate("document.querySelector('#set-people').scrollWidth - document.querySelector('#set-people').clientWidth")
    assert wide <= 1, f"the list is {wide}px too wide on a phone"
    # The story engine isn't running here, and its calls say so; anything else is a fault.
    assert not [e for e in errors if "Failed to load resource" not in e], errors


def main() -> int:
    py = str(ROOT / ".venv" / "bin" / "python")
    env = {**os.environ, "FAKE_ADMIN": ADMIN, "FAKE_ADMIN_PASSWORD": ADMIN_PW, "WHIMSY_PORT": str(PORT),
           "WHIMSY_DATA_DIR": tempfile.mkdtemp(prefix="whimsy-people-data-"),
           "JP_AUTH_URL": f"http://127.0.0.1:{AUTH_PORT}", "NARRATIVE_ENGINE_URL": "http://127.0.0.1:9",
           "NPC_MAKER_URL": "http://127.0.0.1:9", "KOBOLD_URL": "http://127.0.0.1:9"}
    log = open(SHOTS / "server.log", "w")
    running = [subprocess.Popen([py, *args], cwd=ROOT, env=env, stdout=log, stderr=log)
               for args in (["-m", "tests.fake_auth_server", str(AUTH_PORT)], ["service.py"])]
    try:
        up(f"http://127.0.0.1:{AUTH_PORT}/api/v1/auth/jwks")
        up(f"{URL}/whimsy/login")
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get("CHROME") or None)
            try:
                steps(browser)
            except Exception:
                for c in browser.contexts:
                    for i, pg in enumerate(c.pages):
                        pg.screenshot(path=str(SHOTS / f"failure-{i}.png"))
                print(f"FAILED; see {SHOTS}")
                raise
            browser.close()
    finally:
        for r in running:
            r.terminate()
            r.wait(10)
    print(f"PASS; screenshots in {SHOTS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
