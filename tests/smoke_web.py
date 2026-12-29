"""Smoke test for the pytincture page: every screen, zero console errors, screenshots.

    WHIMSY_URL=http://127.0.0.1:7861 WHIMSY_USER=… WHIMSY_PASS=… \\
    CHROME=~/.cache/ms-playwright/chromium-1243/chrome-linux64/chrome \\
      uv run --with playwright python tests/smoke_web.py [shots_dir]

Writes to the library and talks to KoboldCPP: it starts chats, sends messages, takes
swipes, edits and deletes messages, and switches the theme to Ember and back. Run it
against a scratch library (WHIMSY_DATA_DIR), never your real one — it signs in as a
real account. WHIMSY_SMOKE=pages,cast runs only those parts (see PARTS), so
parts can run side by side, each on its own scratch server ("people" changes the password and back). WHIMSY_SMOKE=hub is
the Hub's steps (hub+: those, then the rest), which need narrative_engine and npc_maker with HUB_SOURCES
naming "Halo" at a folder from `python -m tests.seed_hub DIR`, and WHIMSY_NPC_MAKER=on. Needs KoboldCPP up (WHIMSY_SKIP_CHAT=1 skips the chat steps).

Sign-in is jp-auth's (WHIMSY_SERVICES_PLAN.md S-3): run it against the fake one,
`FAKE_ADMIN=… FAKE_ADMIN_PASSWORD=… .venv/bin/python -m tests.fake_auth_server 18080`, with WHIMSY_USER and
WHIMSY_PASS as its admin and the app's JP_AUTH_URL=http://127.0.0.1:18080. The password needs 10+ characters.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = os.environ.get("WHIMSY_URL", "http://127.0.0.1:7861").rstrip("/")
USER = os.environ["WHIMSY_USER"]
PASS = os.environ["WHIMSY_PASS"]
CHROME = os.path.expanduser(os.environ.get("CHROME", ""))
SHOTS = Path(sys.argv[1] if len(sys.argv) > 1 else "tests/shots")
PARTS = ("pages", "cast", "studio", "people", "campaigns", "settings")       # what runs without WHIMSY_SMOKE
if os.environ.get("WHIMSY_SMOKE"):
    PARTS = tuple(p for w in os.environ["WHIMSY_SMOKE"].split(",") for p in (("hub", *PARTS) if w == "hub+" else (w,)))
# Each address and the part of the menu it lights up (ui/menu.py), "" for none.
ROUTES = {"play": "play", "worlds": "worlds", "campaigns": "worlds", "packs": "worlds", "hub": "hub", "discover": "people",
          "personas": "people", "create": "people", "chats": "chats", "relationships": "chats", "create-ai": "",
          "settings": "settings", "help": "help"}


def _idle(page, timeout=180_000):
    """Wait until no reply is streaming (the send button is not Stop)."""
    page.wait_for_function("!document.querySelector('#ch-send.stop')", timeout=timeout)
    page.wait_for_timeout(600)


def _send(page, text):
    page.fill("#ch-input", text)
    page.keyboard.press("Enter")


def chat_steps(page) -> None:
    """Phase 3: the chat view, against the live backend."""
    # The chat started above is fresh: only the greeting.
    page.wait_for_selector("#ch-msgs .pt-msg", timeout=30_000)
    assert page.locator("#ch-msgs .pt-msg").count() == 1, "a fresh chat has only the greeting"
    sugs = page.locator(".pt-sug")
    if sugs.count():
        page.screenshot(path=str(SHOTS / "chat-fresh.png"))
        sugs.first.click()
    else:
        _send(page, "Hello! Tell me one thing about yourself in a sentence.")
    page.wait_for_selector("#ch-live", timeout=10_000)
    page.wait_for_timeout(400)
    page.screenshot(path=str(SHOTS / "chat-streaming.png"))
    _idle(page)
    assert page.locator(".pt-sug").count() == 0 or page.locator("#ch-sugs[hidden]").count() == 1
    assert page.locator("#ch-msgs .pt-msg.user").count() == 1
    assert page.locator("#ch-msgs .pt-msg.char").count() == 2, "greeting + reply"

    # another take: › past the end, then ‹ back
    page.hover("#ch-msgs .pt-msg.char >> nth=-1")
    page.click("#ch-msgs .pt-msg.char >> nth=-1 >> [data-swipe='1']")
    _idle(page)
    assert "2/2" in page.inner_text("#ch-msgs .pt-msg.char >> nth=-1 >> .pt-swipe")
    page.hover("#ch-msgs .pt-msg.char >> nth=-1")
    page.click("#ch-msgs .pt-msg.char >> nth=-1 >> [data-swipe='-1']")
    page.wait_for_timeout(800)
    assert "1/2" in page.inner_text("#ch-msgs .pt-msg.char >> nth=-1 >> .pt-swipe")
    page.screenshot(path=str(SHOTS / "chat.png"))

    # edit your message in place (Save, not resend)
    page.hover("#ch-msgs .pt-msg.user")
    page.click("#ch-msgs .pt-msg.user >> [data-mmenu]")
    page.click(".wapyt-cmenu-item:has-text('Edit & resend')")
    page.wait_for_selector("#ch-edit", timeout=5_000)
    page.wait_for_timeout(300)
    assert page.evaluate("document.querySelector('.pt-chead').getBoundingClientRect().top") >= 0, \
        "focusing the editor must not scroll the chat header away"
    page.screenshot(path=str(SHOTS / "chat-edit.png"))
    page.fill("#ch-edit", "An edited question, smoke test.")
    page.click("[data-edit=save]")
    page.wait_for_function("document.querySelector('#ch-msgs .pt-msg.user .pt-bubble')"
                           "?.textContent.includes('edited question')", timeout=10_000)
    assert page.evaluate("document.querySelector('.pt-chead').getBoundingClientRect().top") >= 0, \
        "the chat header must not scroll out of view"

    # delete the reply
    before = page.locator("#ch-msgs .pt-msg").count()
    page.hover("#ch-msgs .pt-msg.char >> nth=-1")
    page.click("#ch-msgs .pt-msg.char >> nth=-1 >> [data-mmenu]")
    page.click(".wapyt-cmenu-item:has-text('Delete')")
    page.wait_for_timeout(800)
    assert page.locator("#ch-msgs .pt-msg").count() == before - 1, "message deleted"

    # stop mid-reply: the turn is not saved and the text comes back
    text = "Please describe the room around you in great detail, at length."
    _send(page, text)
    page.wait_for_selector("#ch-send.stop", timeout=10_000)
    page.click("#ch-send")
    _idle(page)
    assert page.input_value("#ch-input") == text, "stopped text is restored to the input"


def studio_steps(page) -> None:
    """Phase 4: create, edit, draft restore, duplicate, import."""
    page.evaluate("location.hash = '#/create'")
    page.wait_for_selector('[data-f="name"]', timeout=20_000)
    page.fill('[data-f="name"]', "Smoke Tester")
    page.fill('[data-f="creator_notes"]', "Exists only to be tested")
    page.fill('[data-f="tags"]', "test, smoke")
    page.fill("[data-greet]", "*{{char}} waves.* Hello, {{user}}!")
    page.click('[data-act="add-greet"]')
    page.fill('[data-rep="greet"] >> nth=1 >> textarea', "Back again?")
    page.click('[data-act="add-starter"]')
    page.fill("[data-starter]", "Run the tests")
    page.click('[data-act="add-lore"]')
    page.fill('[data-lore="keys"]', "smoke")
    page.fill('[data-lore="content"]', "Smoke is what the tests make.")
    page.wait_for_timeout(300)
    preview = page.inner_text("#st-preview")
    assert "Smoke Tester" in preview and "Hello," in preview and "Run the tests" in preview, preview
    page.screenshot(path=str(SHOTS / "studio-new.png"))
    page.click('[data-act="save"]')
    page.wait_for_function("/^#\\/create\\/.+/.test(location.hash)", timeout=15_000)
    card_id = page.evaluate("location.hash.split('/')[2]")
    page.wait_for_selector('[data-f="name"]', timeout=20_000)
    assert page.input_value('[data-f="name"]') == "Smoke Tester"
    assert page.locator('[data-rep="greet"]').count() == 2
    assert page.input_value("[data-starter]") == "Run the tests"
    assert page.input_value('[data-lore="keys"]') == "smoke"

    # edit + save: back on the profile, which shows it
    page.fill('[data-f="creator_notes"]', "Edited tagline")
    page.select_option('[data-f="w_content_rating"]', "pg13")
    page.locator("#sec-context").scroll_into_view_if_needed()
    page.screenshot(path=str(SHOTS / "content-rating.png"))
    page.click('[data-act="save"]')
    page.wait_for_function(f"location.hash === '#/character/{card_id}'", timeout=15_000)
    page.wait_for_selector(".pt-prof-head h2", timeout=20_000)
    assert "Edited tagline" in page.inner_text(".pt-prof-head")
    assert page.locator(".pt-greet").count() and "2" in page.inner_text(".pt-prof-sec .pt-swipe")

    # copied as a persona, whose editor opens; a second copy is asked about first
    page.screenshot(path=str(SHOTS / "profile-actions.png"))
    page.click('[data-act="persona"]')
    page.wait_for_selector("#pe-name", timeout=20_000)
    assert page.input_value("#pe-name") == "Smoke Tester"
    page.screenshot(path=str(SHOTS / "copied-persona.png"))
    page.click(".pt-modal [data-close]")
    page.evaluate(f"location.hash = '#/character/{card_id}'")
    page.wait_for_selector('[data-act="persona"]', timeout=20_000)
    page.click('[data-act="persona"]')
    page.wait_for_selector(".wapyt-msg-dialog", timeout=15_000)
    page.click(".wapyt-msg-dialog .wapyt-msg-btn:has-text('Cancel')")
    page.wait_for_function("!document.querySelector('[data-act=\"persona\"]').disabled", timeout=5_000)
    assert page.evaluate("location.hash") == f"#/character/{card_id}"
    page.keyboard.press("Escape")

    # draft: leave with unsaved changes, come back, restore
    page.evaluate(f"location.hash = '#/create/{card_id}'")
    page.wait_for_selector('[data-f="name"]', timeout=20_000)
    assert page.input_value('[data-f="w_content_rating"]') == "pg13"
    page.fill('[data-f="personality"]', "unsaved draft text")
    page.evaluate("location.hash = '#/discover'")
    page.wait_for_timeout(500)
    page.evaluate(f"location.hash = '#/create/{card_id}'")
    page.wait_for_selector('[data-act="restore"]', timeout=20_000)
    page.click('[data-act="restore"]')
    page.wait_for_timeout(300)
    assert page.input_value('[data-f="personality"]') == "unsaved draft text"
    # typed while it is being saved: the editor stays open with it, and the next Save leaves
    page.evaluate("""() => {
        document.querySelector('[data-act="save"]').click();
        const wait = setInterval(() => {
            if (document.querySelector('#st-status').textContent !== 'Saving…') return;
            clearInterval(wait);
            const box = document.querySelector('[data-f="nickname"]');
            box.value = 'Typed late';
            box.dispatchEvent(new Event('input', {bubbles: true}));
        }, 1);
    }""")
    page.wait_for_selector("text=Smoke Tester saved.", timeout=15_000)
    page.wait_for_timeout(500)
    assert page.evaluate("location.hash") == f"#/create/{card_id}"
    assert page.inner_text("#st-status") == "Unsaved changes"
    page.click('[data-act="save"]')
    page.wait_for_function(f"location.hash === '#/character/{card_id}'", timeout=15_000)
    page.evaluate(f"location.hash = '#/create/{card_id}'")
    page.wait_for_selector('[data-f="name"]', timeout=20_000)
    assert page.input_value('[data-f="nickname"]') == "Typed late"
    assert page.locator('[data-act="restore"]').count() == 0, "a saved draft was offered again"

    page.click('[data-jump="look"]')
    page.wait_for_timeout(600)
    page.screenshot(path=str(SHOTS / "studio-appearance.png"))

    # duplicate: with unsaved changes it asks first
    page.fill('[data-f="personality"]', "unsaved before duplicating")
    page.click('[data-act="duplicate"]')
    page.wait_for_selector(".wapyt-msg-dialog", timeout=5_000)
    page.click(".wapyt-msg-dialog .wapyt-msg-btn:has-text('Duplicate')")
    page.wait_for_function(f"location.hash.startsWith('#/create/') && !location.hash.endsWith('{card_id}')",
                           timeout=15_000)
    page.wait_for_selector('[data-f="name"]', timeout=20_000)
    assert page.input_value('[data-f="name"]') == "Smoke Tester (copy)"

    # import: export the copy as a V2 PNG card, then import it back as a new character
    copy_id = page.evaluate("location.hash.split('/')[2]")
    png = page.request.get(f"{URL}/pmedia/card/{copy_id}/export.png?version=2")
    assert png.ok and png.body()[:8] == b"\x89PNG\r\n\x1a\n", "export should be a PNG card"
    card_file = SHOTS / "smoke-export.png"
    card_file.write_bytes(png.body())
    page.evaluate("location.hash = '#/create'")
    page.wait_for_selector("#st-import", state="attached", timeout=20_000)
    page.set_input_files("#st-import", str(card_file))
    page.wait_for_function(f"location.hash.startsWith('#/create/') && !location.hash.endsWith('{copy_id}')",
                           timeout=20_000)
    page.wait_for_selector('[data-f="name"]', timeout=20_000)
    assert page.input_value('[data-f="name"]') == "Smoke Tester (copy)", "imported card keeps its name"
    assert page.input_value("[data-starter]") == "Run the tests", "starters round-trip through V2 export"
    return card_id


def settings_steps(page) -> None:
    """The context window round-trips, then goes back to Auto."""
    page.evaluate("location.hash = '#/settings'")
    page.wait_for_selector("#set-ctx", timeout=20_000)
    assert page.locator("#set-voice").count() == 0, "voice settings moved to companion-assistant"
    page.select_option("#set-ctx", "16384")
    page.click("[data-act=save]")
    page.wait_for_function("document.querySelector('#set-status').textContent === 'Saved'", timeout=15_000)
    page.reload()
    page.wait_for_selector("#set-ctx", timeout=20_000)
    assert page.input_value("#set-ctx") == "16384"
    page.locator("#set-ctx").scroll_into_view_if_needed()
    page.screenshot(path=str(SHOTS / "settings-context.png"))
    page.select_option("#set-ctx", "0")
    page.click("[data-act=save]")
    page.wait_for_function("document.querySelector('#set-status').textContent === 'Saved'", timeout=15_000)


def switchover_steps(page) -> None:
    """Phase 7: one server. Redirects and the health probe; the voice and desktop routes
    are gone (they live in companion-assistant)."""
    r = page.request.get(f"{URL}/", max_redirects=0)
    assert r.status in (302, 307) and r.headers["location"].rstrip("/").endswith("/whimsy"), (r.status, r.headers)
    assert page.request.get(f"{URL}/api/health").json() == {"ok": True}
    local = URL.replace("127.0.0.1", "localhost")
    r = page.request.get(f"{local}/whimsy/?x=1", max_redirects=0)
    assert r.status == 307 and r.headers["location"] == f"{URL}/whimsy/?x=1", (r.status, r.headers)

def _confirm(page, label):
    page.wait_for_selector(".wapyt-msg-dialog", timeout=5_000)
    page.click(f".wapyt-msg-dialog .wapyt-msg-btn:has-text('{label}')")


def phase5_steps(page) -> None:
    """Personas, presets, settings, password, users, guide, chat memory + context."""
    # personas: create, use, delete
    page.evaluate("location.hash = '#/personas'")
    page.wait_for_selector("[data-new]", timeout=20_000)
    page.click("[data-new]")
    page.fill("#pe-name", "Smoke Persona")
    page.fill("#pe-title", "Test pilot")
    page.uncheck("#pe-default")
    page.click("[data-save]")
    page.wait_for_selector(".pt-pcard:has-text('Smoke Persona')", timeout=10_000)
    page.screenshot(path=str(SHOTS / "personas.png"))
    before = page.inner_text("#pt-persona-name")
    page.locator(".pt-pcard:has-text('Smoke Persona') [data-use]").first.click()
    page.wait_for_function("document.querySelector('#pt-persona-name').textContent === 'Smoke Persona'", timeout=10_000)
    page.click(f".pt-pcard:has-text('{before}') [data-use]")         # back to the original
    page.wait_for_function(f"document.querySelector('#pt-persona-name').textContent === '{before}'", timeout=10_000)
    n = page.locator(".pt-pcard:has-text('Smoke Persona')").count()
    page.locator(".pt-pcard:has-text('Smoke Persona')").first.click()
    page.click(".pt-modal [data-delete]")
    _confirm(page, "Delete")
    page.wait_for_function(f"document.querySelectorAll('.pt-pcard').length && "
                           f"[...document.querySelectorAll('.pt-pcard')].filter(c => c.innerText.includes('Smoke Persona')).length === {n - 1}",
                           timeout=10_000)

    # presets: create with a slider, then delete
    page.evaluate("location.hash = '#/presets'")
    page.wait_for_selector("[data-new]", timeout=20_000)
    page.click("[data-new]")
    page.fill("#pr-name", "Smoke Preset")
    page.select_option("#pr-rating", "pg")
    page.locator("#pr-rating").scroll_into_view_if_needed()
    page.screenshot(path=str(SHOTS / "campaign-rating.png"))
    page.fill("#pr-note", "The test begins.")
    page.eval_on_selector('[data-key="trust"]', "el => { el.value = 40; el.dispatchEvent(new Event('input', {bubbles: true})); }")
    page.screenshot(path=str(SHOTS / "preset-editor.png"))
    page.click("[data-save]")
    page.wait_for_selector(".pt-crow:has-text('Smoke Preset')", timeout=10_000)
    assert "trust 40" in page.locator(".pt-crow:has-text('Smoke Preset')").last.inner_text()
    n = page.locator(".pt-crow:has-text('Smoke Preset')").count()
    pid = page.locator(".pt-crow:has-text('Smoke Preset')").first.get_attribute("data-edit")
    page.evaluate("location.hash = '#/settings'")                 # #/presets/<id> opens its editor (S-4)
    page.wait_for_selector('[data-s="recall_enabled"]', timeout=20_000)
    page.evaluate(f"location.hash = '#/presets/{pid}'")
    page.wait_for_function("document.querySelector('#pr-name') && document.querySelector('#pr-name').value === 'Smoke Preset' && document.querySelector('#pr-rating').value === 'pg'",
                           timeout=20_000)
    page.click(".pt-modal [data-close]")
    page.evaluate("location.hash = '#/presets'")
    page.wait_for_selector(".pt-crow:has-text('Smoke Preset')", timeout=20_000)
    page.locator(".pt-crow:has-text('Smoke Preset')").first.click()
    page.click(".pt-modal [data-delete]")
    _confirm(page, "Delete")
    page.wait_for_function(f"[...document.querySelectorAll('.pt-crow')].filter(c => c.innerText.includes('Smoke Preset')).length === {n - 1}",
                           timeout=10_000)

    # settings: change, save, reload, restore
    page.evaluate("location.hash = '#/settings'")
    page.wait_for_selector('[data-s="recall_enabled"]', timeout=20_000)
    was = page.is_checked('[data-s="recall_enabled"]')
    page.click('[data-s="recall_enabled"]')
    page.click('[data-act="save"]')
    page.wait_for_function("document.querySelector('#set-status').textContent === 'Saved'", timeout=10_000)
    page.screenshot(path=str(SHOTS / "settings.png"), full_page=False)
    page.reload()
    page.wait_for_selector('[data-s="recall_enabled"]', timeout=120_000)
    assert page.is_checked('[data-s="recall_enabled"]') != was, "setting persisted"
    page.click('[data-s="recall_enabled"]')
    page.click('[data-act="save"]')
    page.wait_for_function("document.querySelector('#set-status').textContent === 'Saved'", timeout=10_000)

    # password: change and change back
    page.fill("#pw-cur", PASS)
    page.fill("#pw-new", PASS + "-x")
    page.click('[data-act="password"]')
    page.wait_for_function("document.querySelector('#pw-cur').value === ''", timeout=10_000)
    page.fill("#pw-cur", PASS + "-x")
    page.fill("#pw-new", PASS)
    page.click('[data-act="password"]')
    page.wait_for_function("document.querySelector('#pw-cur').value === ''", timeout=10_000)

    # people: the admin adds someone, then deletes them (D-48; tests/people_web.py drives the rest)
    page.fill("#new-name", "Smoke Person")
    page.fill("#new-pass", "smoke person pw")
    page.click('[data-act="add-person"]')
    row = page.locator('.pt-urow[data-name="Smoke Person"]')
    row.wait_for(timeout=10_000)
    row.locator('[data-person="delete"]').click()
    _confirm(page, "Delete")
    row.wait_for(state="detached", timeout=10_000)

    # the guide keeps its {{char}} macros (the classic page lost them to Jinja)
    page.evaluate("location.hash = '#/help'")
    page.wait_for_function("document.querySelector('#help-body').textContent.includes('{{char}}')", timeout=15_000)
    page.screenshot(path=str(SHOTS / "help.png"))

    # chat memory + relationship context, in the first roleplay chat in the list
    page.evaluate("location.hash = '#/chats'")
    page.wait_for_selector(".pt-crow:not(:has(.pt-tag))", timeout=20_000)
    page.locator(".pt-crow:not(:has(.pt-tag))").first.click()
    page.wait_for_selector("#ch-msgs .pt-msg", timeout=20_000)
    page.click('[data-menu="head"]')
    page.click(".wapyt-cmenu-item:has-text('Memory')")
    page.wait_for_selector('[data-add="pinned"]', timeout=10_000)
    page.click('[data-add="pinned"]')
    page.fill('[data-row="pinned"] >> nth=-1 >> input', "Smoke pinned fact")
    page.click('[data-tab="long"]')
    page.click('[data-add="fact"]')
    page.fill('[data-row="fact"] >> nth=-1 >> input', "Smoke long-term fact")
    page.screenshot(path=str(SHOTS / "memory.png"))
    page.click("[data-save]")
    page.wait_for_timeout(800)
    page.click('[data-menu="head"]')
    page.click(".wapyt-cmenu-item:has-text('Memory')")
    page.wait_for_selector('[data-row="pinned"]', timeout=10_000)
    vals = page.eval_on_selector_all('[data-row] input', "els => els.map(e => e.value)")
    assert "Smoke pinned fact" in vals and "Smoke long-term fact" in vals, vals
    page.keyboard.press("Escape")
    page.click('[data-menu="head"]')
    page.click(".wapyt-cmenu-item:has-text('Relationship context')")
    page.wait_for_selector("#cx-power", timeout=10_000)
    page.eval_on_selector("#cx-power", "el => { el.value = 30; el.dispatchEvent(new Event('input', {bubbles: true})); }")
    page.screenshot(path=str(SHOTS / "context.png"))
    page.click("[data-save]")
    page.wait_for_timeout(1000)
    page.click('[data-menu="head"]')
    page.click(".wapyt-cmenu-item:has-text('Relationship context')")
    page.wait_for_selector("#cx-power", timeout=10_000)
    assert page.input_value("#cx-power") == "30"
    page.click("[data-clear]")
    page.wait_for_timeout(800)


def cast_search_steps(page) -> None:
    """The Cast tab's search and filters: typing keeps the box focused, a miss says so,
    Clear brings everyone back, and the circle pills narrow by tier."""
    rows = page.locator("#cg-side-body .pt-mrow").count()
    name = page.locator("#cg-side-body .pt-mrow b").first.inner_text()
    page.fill("#cg-cast-q", name.split()[0])
    page.wait_for_selector("#cg-side-body .pt-cfind-count", timeout=10_000)
    assert page.evaluate("document.activeElement && document.activeElement.id") == "cg-cast-q"
    assert page.locator(f"#cg-cast-list .pt-mrow:has-text('{name}')").count() >= 1
    page.screenshot(path=str(SHOTS / "campaign-search.png"))
    page.fill("#cg-cast-q", "zzz-nobody-zzz")
    page.wait_for_selector("#cg-cast-list :text('No one in the cast matches')", timeout=10_000)
    page.click("[data-cclear]")
    page.wait_for_function(f"document.querySelectorAll('#cg-side-body .pt-mrow').length === {rows}",
                           timeout=10_000)
    assert page.input_value("#cg-cast-q") == ""
    page.click('[data-ctier="core"]')
    page.wait_for_selector('[data-ctier="core"].on', timeout=10_000)
    assert page.locator("#cg-cast-list .pt-mrow [data-mmenu]").count() == 0   # just you
    page.select_option("#cg-cast-presence", "absent")
    page.wait_for_selector("#cg-cast-list :text('No one in the cast matches')", timeout=10_000)
    page.click("[data-cclear]")
    page.wait_for_function(f"document.querySelectorAll('#cg-side-body .pt-mrow').length === {rows}",
                           timeout=10_000)


def start_presets_steps(page) -> None:
    """On an open profile nobody has chatted with: Where you start… filled in from a preset, then by hand."""
    def number(key):
        return page.inner_text(f"#st-{key}-v")

    page.click("[data-act=start-rel]")
    page.wait_for_selector("#st-preset", timeout=10_000)
    page.select_option("#st-preset", "enemy")
    assert (number("affection"), number("tension")) == ("0", "100")
    page.select_option("#st-preset", "dating")
    assert (number("affection"), number("attraction"), number("tension")) == ("65", "70", "5")
    assert "Together" in page.inner_text("#st-hint")
    page.wait_for_timeout(400)
    page.screenshot(path=str(SHOTS / "start-presets.png"))
    page.locator("#st-trust").press("ArrowRight")
    assert number("trust") == "60" and page.input_value("#st-preset") == ""
    page.select_option("#st-preset", "friend-best")
    page.click(".pt-narrow [data-save]")
    page.wait_for_selector(".pt-prof-sec .pt-acc:text-is('Close')", timeout=10_000)
    page.click("[data-act=start-rel]")
    page.wait_for_selector("#st-preset", timeout=10_000)
    assert page.input_value("#st-preset") == "friend-best"
    page.click(".pt-narrow [data-clear]")
    page.wait_for_selector(".pt-prof-sec .pt-acc:text-is('Stranger')", timeout=10_000)
    # Playing someone of 16: no romance to start from.
    profile, age = page.evaluate("location.hash"), ""
    for new in ("16", None):
        page.evaluate("location.hash = '#/personas'")
        page.click(".pt-pcard.on", timeout=20_000)
        page.wait_for_selector("#pe-age", state="attached", timeout=10_000)
        page.locator(".pt-modal details:has(#pe-age)").evaluate_all("es => es.forEach(e => { e.open = true })")
        age = page.input_value("#pe-age") if new else age
        page.fill("#pe-age", new or age)
        page.click(".pt-modal [data-save]")
        page.wait_for_selector("#pe-age", state="detached", timeout=10_000)
        page.evaluate(f"location.hash = '{profile}'")
        page.click("[data-act=start-rel]", timeout=20_000)
        page.wait_for_selector("#st-preset", timeout=10_000)
        assert page.locator("#st-young").count() == (1 if new else 0)
        assert page.locator("#st-preset optgroup").count() == (3 if new else 4)
        if new:
            page.screenshot(path=str(SHOTS / "start-presets-young.png"))
        page.click(".pt-narrow [data-close]")
        page.wait_for_timeout(400)


def played_steps(page) -> None:
    """Someone in Smoke World's cast is copied as a persona: the campaign editor stops offering them as cast while that
    persona is picked, and offers them again, ticks kept, for anyone. Deletes the persona."""
    page.evaluate("location.hash = '#/worlds'")
    page.wait_for_selector(".pt-era:has(h3:text-is('Smoke World')) [data-camp-in]", timeout=20_000)
    era = page.get_attribute(".pt-era:has(h3:text-is('Smoke World')) [data-camp-in]", "data-camp-in")
    page.evaluate(f"location.hash = '#/presets/new/{era}'")
    page.wait_for_selector("[data-leave-row]", state="attached", timeout=20_000)
    card = page.get_attribute("[data-leave-row]", "data-leave-row")          # its cast comes first
    page.click(".pt-modal [data-close] >> nth=0")
    page.evaluate(f"location.hash = '#/character/{card}'")
    page.click('[data-act="persona"]', timeout=20_000)
    page.wait_for_selector("#pe-name", timeout=20_000)
    pid = page.evaluate("location.hash").split("/")[2]
    page.click(".pt-modal [data-close]")

    page.evaluate(f"location.hash = '#/presets/new/{era}'")
    page.wait_for_selector("#pr-name", timeout=20_000)
    row, leave = f'[data-member="{card}"]', f'[data-leave-row="{card}"]'
    page.locator("#pr-leave").evaluate("e => { e.open = true }")
    page.check(f'[data-pcast="{card}"]')
    page.select_option("#pr-char", card)
    page.select_option("#pr-persona", pid)
    assert not page.is_visible(row) and not page.is_visible(leave) and page.input_value("#pr-char") == ""
    assert "stays out of the story" in page.inner_text("#pr-played")
    page.locator("#pr-played").scroll_into_view_if_needed()
    page.screenshot(path=str(SHOTS / "played-persona.png"))
    page.select_option("#pr-persona", "")
    assert page.is_visible(row) and page.is_visible(leave) and page.is_checked(f'[data-pcast="{card}"]')
    assert not page.is_visible("#pr-played")
    page.click(".pt-modal [data-close] >> nth=0")
    page.evaluate(f"location.hash = '#/personas/{pid}'")
    page.click(".pt-modal [data-delete]", timeout=20_000)
    _confirm(page, "Delete")
    page.wait_for_selector("#pe-name", state="detached", timeout=10_000)


def adventure_steps(page) -> None:
    """A campaign written in Smoke World is made into a pack without a persona, exported, and imported again: a copy of the
    world and the campaign, ending in the wizard. Deletes the copies and the campaign."""
    page.evaluate("location.hash = '#/worlds'")
    page.wait_for_selector(".pt-era:has(h3:text-is('Smoke World')) [data-camp-in]", timeout=20_000)
    era = page.get_attribute(".pt-era:has(h3:text-is('Smoke World')) [data-camp-in]", "data-camp-in")
    page.evaluate(f"location.hash = '#/presets/new/{era}'")
    page.wait_for_selector("#pr-name", timeout=20_000)
    page.fill("#pr-name", "Smoke Adventure")
    page.locator("#pr-style-text").evaluate("e => { e.closest('details').open = true }")
    page.fill("#pr-style-text", "Short and dry.")
    page.click(".pt-modal [data-save]")
    card = ".pt-crow:has-text('Smoke Adventure')"
    page.evaluate("location.hash = '#/presets'")
    page.click(card, timeout=20_000)
    page.click("[data-pack]", timeout=10_000)
    page.wait_for_selector("#pk-name", timeout=10_000)
    page.fill("#pk-about", "Made by the smoke test.")
    page.click(".pt-modal:has(#pk-name) [data-save]")
    page.wait_for_selector("[data-export]:visible", timeout=10_000)
    page.wait_for_timeout(400)
    page.screenshot(path=str(SHOTS / "adventure-share.png"))
    with page.expect_download(timeout=30_000) as dl:
        page.click(".pt-modal:has(#pk-name) [data-export]")
    path = SHOTS / "smoke-adventure.zip"
    dl.value.save_as(str(path))
    assert dl.value.suggested_filename.endswith(".whimsy-adventure.zip"), dl.value.suggested_filename
    page.wait_for_selector("#pk-name", state="detached", timeout=10_000)
    page.click(".pt-modal [data-close] >> nth=0")

    page.evaluate("location.hash = '#/packs'")
    page.wait_for_selector("#cp-adv-file", state="attached", timeout=20_000)
    page.set_input_files("#cp-adv-file", str(path))
    page.wait_for_selector(".wapyt-msg-overlay", timeout=20_000)
    shown = page.inner_text(".wapyt-msg-overlay")
    assert "World: Smoke World" in shown and "you choose who you play next" in shown, shown
    page.wait_for_timeout(500)                        # let the fade-in finish
    page.screenshot(path=str(SHOTS / "adventure-import.png"))
    _confirm(page, "Add to my library")
    page.wait_for_selector("#cw-world", timeout=30_000)   # the wizard, on the new world
    copy = page.inner_text("#cw-world option:checked").rsplit(" (", 1)[0]
    assert copy.startswith("Smoke World") and "Smoke Adventure" in page.inner_text("#cw-scen option:checked"), copy
    page.click(".pt-modal [data-close] >> nth=0")
    page.evaluate("location.hash = '#/worlds'")
    page.wait_for_selector(".pt-era h3:text('Smoke World') >> nth=1", timeout=20_000)
    used = []
    for _ in range(2):                                    # an era with a campaign can't be deleted
        page.evaluate("location.hash = '#/presets'")
        page.wait_for_selector(card, timeout=20_000)
        n = page.locator(card).count()
        page.locator(card).first.click()
        page.wait_for_selector("#pr-style-text", state="attached", timeout=10_000)
        assert page.input_value("#pr-style-text") == "Short and dry."
        used.append(page.is_checked("#pr-style-on"))
        page.click(".pt-modal [data-delete]")
        _confirm(page, "Delete")
        page.wait_for_function(f"[...document.querySelectorAll('.pt-crow')].filter(c => c.innerText.includes('Smoke Adventure')).length === {n - 1}",
                               timeout=10_000)
    assert sorted(used) == [False, True], used            # on where it was written, off in the copy from a file
    _delete_era(page, copy)


def _delete_era(page, name: str) -> None:
    era = f".pt-era:has(h3:text-is('{name}'))"
    page.evaluate("location.hash = '#/worlds'")
    page.wait_for_selector(era, timeout=20_000)
    page.click(f"{era} >> .pt-era-h >> [data-edit]")
    page.wait_for_selector(".pt-modal [data-delete]", timeout=10_000)
    page.click(".pt-modal [data-delete]")
    _confirm(page, "Delete")
    page.wait_for_selector(era, state="detached", timeout=10_000)


def to_picker_steps(page) -> None:
    """The To picker (TURN_TO_PLAN.md S-2): lists the scene, keeps its pick over a reload, and goes back
    to Auto when the picked character leaves the scene. No model call."""
    assert page.locator("#cg-to option").all_inner_texts()[:2] == ["Auto", "Everyone"]
    page.click('[data-tab="scene"]')                                         # a new campaign starts with nobody here
    page.wait_for_selector("#cg-side-body [data-present]", timeout=20_000)
    for box in page.locator("#cg-side-body [data-present]").all():
        box.check()
    page.click("[data-newscene]")
    page.wait_for_selector("#cg-to option >> nth=2", state="attached", timeout=20_000)
    opts = page.locator("#cg-to option")
    labels = [opts.nth(i).inner_text() for i in range(opts.count())]
    assert len(labels) >= 3, labels
    assert page.locator(".pt-beats [data-rp='narrate']").count() == 1          # Narrate sits with the scene buttons
    who = opts.nth(2).get_attribute("value")
    page.select_option("#cg-to", who)
    assert labels[2].split()[0] in page.get_attribute("#cg-input", "placeholder")
    page.select_option("#cg-to", "all")
    assert "Everyone" in page.get_attribute("#cg-input", "placeholder")
    page.select_option("#cg-to", who)
    page.reload()
    page.wait_for_selector("#cg-to option >> nth=2", state="attached", timeout=30_000)
    assert page.input_value("#cg-to") == who
    page.screenshot(path=str(SHOTS / "campaign-to.png"))
    page.click('[data-tab="scene"]')
    page.wait_for_selector(f'#cg-side-body [data-present="{who}"]', timeout=20_000)
    page.uncheck(f'#cg-side-body [data-present="{who}"]')
    page.click("[data-newscene]")
    page.wait_for_function(f"!document.querySelector('#cg-to option[value=\"{who}\"]')", timeout=20_000)
    assert page.input_value("#cg-to") == ""
    page.check(f'#cg-side-body [data-present="{who}"]')                      # put them back for the steps after
    page.click("[data-newscene]")
    page.wait_for_selector(f'#cg-to option[value="{who}"]', state="attached", timeout=20_000)
    page.click('[data-tab="cast"]')
    page.wait_for_selector("#cg-side-body .pt-mrow", timeout=20_000)


def campaign_steps(page) -> None:
    """RPG campaigns (phase 6): a world from the library's characters, a campaign from the
    wizard, the story and every side tab. No model call is needed: the opening is stored and
    the tabs read state."""
    page.evaluate("location.hash = '#/worlds'")
    page.wait_for_selector("[data-new]", timeout=20_000)
    page.click("[data-new]")
    page.wait_for_selector("#we-name", timeout=10_000)
    page.fill("#we-name", "Smoke World")
    page.fill("#we-rules", "Fog never lifts.")
    boxes = page.locator("[data-cast]")
    for i in range(min(2, boxes.count())):            # two, so one can be merged into the other
        boxes.nth(i).check()
    page.click("[data-add-lore]")
    page.locator('[data-wl="name"]').last.fill("The bell")
    page.locator('[data-wl="content"]').last.fill("The harbour bell rings for the drowned.")
    page.locator('[data-wl="visibility"]').last.select_option("narrator")
    page.click("[data-save]")
    page.wait_for_selector(".pt-era:has(h3:text-is('Smoke World'))", timeout=10_000)
    page.screenshot(path=str(SHOTS / "worlds.png"))
    page.evaluate("location.hash = '#/campaigns'")
    page.wait_for_selector("[data-new]", timeout=20_000)
    page.click("[data-new]")
    page.wait_for_selector("#cw-world", timeout=10_000)
    page.select_option("#cw-world", label=page.locator("#cw-world option:has-text('Smoke World')").inner_text())
    page.fill("#cw-name", "Smoke Campaign")
    page.click("[data-start]")
    page.wait_for_function("location.hash.startsWith('#/campaign/')", timeout=20_000)
    page.wait_for_selector("#cg-side-body .pt-mrow", timeout=20_000)
    page.screenshot(path=str(SHOTS / "campaign.png"))
    for tab, ready in (("scene", "#cg-place"), ("scenario", ".pt-dim:has-text('with no campaign')"),
                       ("saves", "#cg-pin"), ("debug", ".pt-dtable"), ("cast", ".pt-mrow")):
        page.click(f'[data-tab="{tab}"]')
        page.wait_for_selector(f"#cg-side-body {ready}", timeout=20_000)
    cast_search_steps(page)
    to_picker_steps(page)
    npcs = page.locator("#cg-side-body [data-mmenu]")
    if npcs.count() >= 2:                             # Merge into…: one person in the cast twice
        rows = page.locator("#cg-side-body .pt-mrow").count()
        npcs.last.click()
        page.get_by_text("Merge into…").click()
        page.wait_for_selector("#mgp-into", timeout=10_000)
        page.select_option("#mgp-into", index=1)
        page.wait_for_timeout(500)                    # let the fade-in finish
        page.screenshot(path=str(SHOTS / "campaign-merge.png"))
        page.click("[data-merge]")
        page.wait_for_function(f"document.querySelectorAll('#cg-side-body .pt-mrow').length === {rows - 1}",
                               timeout=10_000)
    page.click('[data-tab="saves"]')
    page.fill("#cg-pin", "Smoke point")
    page.click("[data-pin]")
    page.wait_for_selector("#cg-side-body .pt-save:has-text('Smoke point')", timeout=10_000)
    played_steps(page)
    adventure_steps(page)
    page.evaluate("location.hash = '#/campaigns'")
    page.wait_for_selector(".pt-crow:has-text('Smoke Campaign') [data-del]", timeout=20_000)
    page.click(".pt-crow:has-text('Smoke Campaign') [data-del]")
    page.click(".pt-crow:has-text('Smoke Campaign') [data-del]")
    page.wait_for_selector(".pt-crow:has-text('Smoke Campaign')", state="detached", timeout=10_000)
    _delete_era(page, "Smoke World")


def setup_steps(page) -> None:
    """Home, and a story set up step by step (CLEAR_START_PLAN.md S-8) up to its last step, typed by hand; then the draft
    is thrown away. Nothing is started, and no model is called."""
    page.evaluate("location.hash = '#/play'")
    page.wait_for_selector("#pt-view a[href='#/new-story']", timeout=20_000)
    assert page.locator("#pt-view .pt-card").count() == 0, "no character cards on the first screen"
    page.click("#pt-view a[href='#/new-story'] >> nth=0")
    steps = (("world", {"world_name": "Smoke Harbor", "world_about": "A port that is only a test."}),
             ("era", {"era_name": "Smoke Autumn", "era_about": "The last ferries run."}),
             ("cast", {"p0-name": "Tess Ward", "p0-about": "A ferry pilot. Dry and patient"}),
             ("you", {"you_name": "Smoke Player"}), ("beginning", {"opening": "You stand on the pier."}))
    for step, fields in steps:
        for key, text in fields.items():
            page.wait_for_selector(f"#ns-{key}", timeout=20_000)
            page.fill(f"#ns-{key}", text)
        page.wait_for_timeout(400)
        page.screenshot(path=str(SHOTS / f"setup-{step}.png"))
        if step != "beginning":
            page.click("[data-next]")
    assert "Tess Ward" in page.inner_text("#ns-sofar")
    assert page.is_visible("[data-play]") and "Still needed" not in page.inner_text("#ns-notes"), page.inner_text("#ns-notes")
    here = page.evaluate("location.hash")
    page.click("[data-later]")
    draft = ".pt-play-rows :text('Smoke Harbor')"
    page.wait_for_selector(draft, timeout=20_000)
    page.screenshot(path=str(SHOTS / "play-draft.png"))
    page.evaluate(f"location.hash = '{here}'")
    page.wait_for_selector("[data-drop]", timeout=20_000)
    page.click("[data-drop]")
    _confirm(page, "Delete")
    page.wait_for_function("location.hash === '#/play'", timeout=20_000)
    page.wait_for_timeout(800)
    assert page.locator(draft).count() == 0, "the draft is gone"


def _default_style(page) -> str:
    page.evaluate("location.hash = '#/portrait-style'")
    chosen = page.locator("#pt-view button:has(small:has-text('· default'))")
    chosen.first.wait_for(timeout=20_000)
    return chosen.first.inner_text()


def hub_steps(page) -> None:
    """The Hub (jp-parent spec-content-hub.md S-7), over a folder made by tests/seed_hub.py and real services: an era
    with one of its characters and no World, then the other character from Characters. The portrait style stays."""
    def hub(tab=""):
        page.evaluate("location.hash = '#/chats'")
        page.wait_for_timeout(300)
        page.evaluate(f"location.hash = '#/hub{'/' + tab if tab else ''}'")
        page.wait_for_selector(".pt-hub [data-item]", timeout=30_000)

    def body():
        return page.inner_text(".pt-modal")

    before = _default_style(page)
    hub()
    assert page.locator(".pt-hub b:text-is('unescaped')").count() == 0, "a hub's text is never markup"
    page.wait_for_timeout(400)
    page.screenshot(path=str(SHOTS / "hub.png"))
    page.click("[data-item=smoke-winter-00000002] [data-act=add]")
    page.wait_for_selector(".pt-modal input[value=suggested]:checked", timeout=30_000)
    assert "What holds in every era of Smoke World stays out" in body() and "SMOKE-SECRET" not in body()
    page.click("[data-step=rules]")
    page.wait_for_selector(".pt-hub-rules:has-text('No thaw.')", timeout=20_000)
    assert "not used until you turn it on" in body() and "SMOKE-STYLE" in body()
    page.wait_for_timeout(400)
    page.screenshot(path=str(SHOTS / "hub-world.png"))
    page.check(".pt-modal input[value=none]")
    page.click("[data-step=people]")
    page.wait_for_selector("[data-person=smoke-first-00000003]:checked", timeout=5_000)
    page.uncheck("[data-person=smoke-second-00000004]")
    page.screenshot(path=str(SHOTS / "hub-people.png"))
    page.click("[data-step=check]")
    page.wait_for_selector("[data-step=add]", timeout=20_000)
    assert "No World" in body() and "Smoke Second (1)" in body() and "Character: Smoke Second" not in body(), body()
    page.screenshot(path=str(SHOTS / "hub-check.png"))
    page.click("[data-step=add]")
    page.wait_for_selector("[data-step=play]", timeout=30_000)
    page.screenshot(path=str(SHOTS / "hub-added.png"))
    page.click("[data-step=play]")                              # the new-playthrough wizard, on that era
    page.wait_for_selector("#cw-world", timeout=30_000)
    assert "Smoke Winter" in page.evaluate("document.querySelector('#cw-world').selectedOptions[0].textContent")
    page.screenshot(path=str(SHOTS / "hub-play.png"))
    page.click(".pt-modal [data-close]")

    hub("character")
    page.click("[data-item=smoke-second-00000004] [data-act=add]")
    page.wait_for_selector(".pt-modal [data-into]:checked", timeout=20_000)
    assert "Add to Smoke Winter" in body(), body()
    page.wait_for_timeout(400)
    page.screenshot(path=str(SHOTS / "hub-character.png"))
    page.click("[data-go]")
    page.wait_for_selector("[data-item=smoke-second-00000004]:has-text('You have it')", timeout=30_000)
    page.click("[data-item=smoke-second-00000004] [data-act=add]")
    page.wait_for_selector(".pt-modal [data-taken]", timeout=20_000)       # here already: asked, not added again
    page.click(".pt-modal [data-close]")
    assert _default_style(page) == before, "the portrait style changed"

    hub("style")
    page.click("[data-item=smoke-ink-00000005] [data-act=add]")
    page.wait_for_selector("[data-item=smoke-ink-00000005]:has-text('You have it')", timeout=30_000)
    page.screenshot(path=str(SHOTS / "hub-styles.png"))
    assert _default_style(page) == before, "adding a style made it the default"
    page.set_viewport_size({"width": 390, "height": 844})
    hub()
    page.wait_for_timeout(500)
    page.screenshot(path=str(SHOTS / "hub-phone.png"))
    page.click("[data-item=smoke-winter-00000002] [data-act=add]")
    page.wait_for_selector(".pt-modal [data-step=people]", timeout=30_000)
    page.wait_for_timeout(400)
    page.screenshot(path=str(SHOTS / "hub-phone-world.png"))
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 1440, "height": 900})


def style_steps(page) -> None:
    """The Writing style of an era that came from the Hub: off, said on its row, and on once it is ticked."""
    def era():
        page.evaluate("location.hash = '#/chats'")
        page.wait_for_timeout(300)
        page.evaluate("location.hash = '#/worlds'")
        page.wait_for_selector(".pt-era:has(h3:text-is('Smoke Winter'))", timeout=20_000)
        return page.locator(".pt-era:has(h3:text-is('Smoke Winter'))").first

    def edit():
        era().locator("[data-edit]").first.click()
        page.wait_for_selector("#we-style-text", timeout=10_000)
        page.locator("#we-style-text").scroll_into_view_if_needed()
        page.wait_for_timeout(400)

    assert "writing style isn't in use" in era().inner_text()
    page.screenshot(path=str(SHOTS / "style-row.png"))
    edit()
    assert "SMOKE-STYLE" in page.input_value("#we-style-text") and not page.is_checked("#we-style-on")
    page.screenshot(path=str(SHOTS / "style-off.png"))
    page.check("#we-style-on")
    page.click("[data-save]")
    page.wait_for_selector("#we-style-text", state="detached", timeout=10_000)
    assert "writing style isn't in use" not in era().inner_text()
    edit()
    assert page.is_checked("#we-style-on") and page.locator(".pt-modal :text('Not in use')").count() == 0
    page.keyboard.press("Escape")


def share_steps(page) -> None:
    """Sharing (S-8), as an admin: a World and an era in it go into the hub, are deleted here, and come back from it
    with the same text, the era offering its World. Then a character's dialog, over their profile."""
    def worlds():
        page.evaluate("location.hash = '#/chats'")
        page.wait_for_timeout(300)
        page.evaluate("location.hash = '#/worlds'")
        page.wait_for_selector("#wd-list [data-edit]", timeout=20_000)

    def row(name):
        return page.locator(f".pt-world-h:has(h2:text('{name}')) [data-edit], .pt-era-h:has(h3:text('{name}')) [data-edit]").first

    def save():
        page.click(".pt-modal [data-save]")
        page.wait_for_selector(".pt-modal", state="detached", timeout=20_000)

    def share(name, *shown):
        row(name).click()
        page.click(".pt-modal [data-act=share]")
        fill()
        page.click("[data-share=read]")
        page.wait_for_selector("[data-share=send]", timeout=20_000)
        out = page.inner_text("#hub-out")
        assert all(t in out for t in shown) and "Not in the hub yet" not in out, out
        page.wait_for_timeout(300)
        page.screenshot(path=str(SHOTS / f"hub-share-{name.split()[-1].lower()}.png"))
        page.click("[data-share=send]")
        page.wait_for_selector("[data-share]", state="detached", timeout=30_000)
        page.wait_for_selector(f"text={name} version 1 is in the hub Halo.", timeout=5_000)
        page.click(".pt-modal [data-close]")

    def fill():
        page.wait_for_selector("[data-say=by]", timeout=20_000)
        page.fill("[data-say=by]", "Smoke")
        page.select_option("[data-say=basis]", "original")
        page.select_option("[data-say=rating]", "everyone")

    def delete(name):
        row(name).click()
        page.click(".pt-modal [data-delete]")
        page.wait_for_selector(".wapyt-msg-dialog", timeout=5_000)
        page.click(".wapyt-msg-dialog .wapyt-msg-btn:has-text('Delete')")
        page.wait_for_selector(".pt-modal", state="detached", timeout=20_000)

    worlds()
    page.click("[data-new]")
    page.fill("#we-name", "Shared Land")
    page.fill("#we-rules", "Salt <b>burns</b> here.")
    page.check("#we-setting")
    # Four messages fading out, as wapyt leaves them for 200 ms: the next one froze the page (ui/common.toast).
    page.evaluate("""() => { let h = document.querySelector('.wapyt-toasts');
        if (!h) { h = document.createElement('div'); h.className = 'wapyt-toasts'; document.body.appendChild(h); }
        for (let i = 0; i < 4; i++) { const e = document.createElement('div'); e.className = 'wapyt-toast'; h.appendChild(e);
            setTimeout(() => e.remove(), 3000); } }""")
    save()
    row("Shared Land").wait_for(timeout=20_000)
    page.locator("section:has-text('Shared Land') [data-era]").first.click()
    page.fill("#we-name", "Shared Dusk")
    page.fill("#we-rules", "The sun is late.")
    save()
    share("Shared Land", "Salt <b>burns</b> here.")
    share("Shared Dusk", "The sun is late.")
    delete("Shared Dusk")
    delete("Shared Land")
    row("Shared").wait_for(state="detached", timeout=20_000)
    page.evaluate("location.hash = '#/hub'")
    page.click("[data-item^=shared-dusk-] [data-act=add]")
    page.wait_for_selector(".pt-modal input[value=suggested]:checked", timeout=30_000)
    assert "Shared Land" in page.inner_text(".pt-modal")
    page.click("[data-step=people], [data-step=check]")
    if page.locator("[data-step=add]").count() == 0 and page.locator("[data-step=check]").count():
        page.click("[data-step=check]")
    page.click("[data-step=add]")
    page.wait_for_selector("[data-step=play]", timeout=30_000)
    page.click(".pt-modal [data-close]")
    worlds()
    for name, rules in (("Shared Land", "Salt <b>burns</b> here."), ("Shared Dusk", "The sun is late.")):
        row(name).click()
        assert page.input_value("#we-rules") == rules
        if name == "Shared Dusk":
            assert "Shared Land" in page.evaluate("document.querySelector('#we-builds').selectedOptions[0].textContent")
        page.click(".pt-modal [data-close]")

    page.evaluate("location.hash = '#/discover'")
    page.locator("[data-open]:has-text('Smoke Second')").first.click()
    page.click(".pt-modal [data-act=share]")
    fill()
    page.click("[data-share=read]")
    page.wait_for_selector("[data-share=send]", timeout=20_000)
    page.wait_for_timeout(300)
    page.screenshot(path=str(SHOTS / "hub-share-character.png"))
    page.keyboard.press("Escape")                                # closes the dialog, not the profile under it
    page.wait_for_selector("[data-share]", state="detached", timeout=5_000)
    assert page.locator(".pt-modal").count() == 1
    page.keyboard.press("Escape")

    # A portrait style: one's own has the button, a preset doesn't. Sharing it changes its revision, so it is edited after.
    page.evaluate("location.hash = '#/portrait-style'")
    page.locator("[data-tpl]:has-text('preset')").first.click()
    page.wait_for_selector("[data-act=copy]", timeout=20_000)
    assert page.locator("[data-act=share]").count() == 0
    page.locator("[data-tpl]:has-text('Smoke Ink')").first.click()
    page.screenshot(path=str(SHOTS / "style-share-button.png"))
    page.click("[data-act=share]")
    fill()
    page.click("[data-share=read]")
    page.wait_for_selector("#hub-out li:has-text('ink drawing')", timeout=20_000)
    page.wait_for_timeout(300)
    page.screenshot(path=str(SHOTS / "hub-share-style.png"))
    page.click("[data-share=send]")
    page.wait_for_selector("text=version 1 is in the hub Halo.", timeout=20_000)
    page.wait_for_timeout(800)
    page.click("[data-act=edit]")
    page.fill("[data-tf=name]", "Smoke Ink Two")
    page.click("[data-act=save]")
    page.wait_for_selector("[data-tpl]:has-text('Smoke Ink Two')", timeout=20_000)
    page.click(".pt-nav [data-tile=hub]")
    page.wait_for_selector(".pt-nav [data-tile=hub].on, .pt-nav [data-tile=hub][aria-current]", timeout=10_000)
    page.evaluate("location.hash = '#/hub/style'")
    page.wait_for_function("document.querySelectorAll('[data-item^=smoke-ink-]').length === 2", timeout=20_000)
    page.wait_for_timeout(300)
    page.screenshot(path=str(SHOTS / "hub-menu.png"))


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME or None)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(15_000)
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror {e}"))

        try:
            run_steps(browser, page, errors)
        except Exception:
            import traceback

            traceback.print_exc()
            page.screenshot(path=str(SHOTS / "failure.png"))
            for e in errors:
                print("CONSOLE", e[:2000])
            print(f"FAILED; screenshot {SHOTS / 'failure.png'}")
            return 1
        browser.close()

    real = [e for e in errors if "favicon" not in e]
    for e in real:
        print("ERROR", e)
    print(f"{len(real)} console error(s); screenshots in {SHOTS}")
    return 1 if real else 0


def run_steps(browser, page, errors: list) -> None:
    if True:
        page.goto(f"{URL}/whimsy/")
        page.wait_for_selector("input[name=email]", timeout=30_000)
        page.screenshot(path=str(SHOTS / "login.png"))
        page.fill("input[name=email]", USER)
        page.fill("input[name=password]", PASS)
        page.keyboard.press("Enter")
        page.wait_for_selector("#pt-persona-name", state="attached", timeout=120_000)
        page.wait_for_timeout(1500)
        original = page.evaluate("document.documentElement.getAttribute('data-ptheme')")
        if page.inner_text("#pt-persona-name") == "No persona":
            # A new chat needs a persona marked Use (none is made for you any more).
            page.evaluate("location.hash = '#/personas'")
            page.wait_for_selector("[data-new]", timeout=20_000)
            page.click("[data-new]")
            page.fill("#pe-name", "Smoke User")
            page.click("[data-save]")
            page.wait_for_selector(".pt-pcard:has-text('Smoke User')", timeout=10_000)
            if page.locator(".pt-pcard:has-text('Smoke User') [data-use]").count():
                page.click(".pt-pcard:has-text('Smoke User') [data-use]")
            page.wait_for_function("document.querySelector('#pt-persona-name').textContent === 'Smoke User'",
                                   timeout=10_000)

        if "hub" in PARTS:                                 # with a folder from tests/seed_hub.py
            hub_steps(page)
            style_steps(page)
            share_steps(page)
        if "pages" in PARTS:
            pages_steps(page)
        if "cast" in PARTS:
            cast_steps(browser, page, errors)
        if "studio" in PARTS:
            studio_steps(page)
        if "people" in PARTS:
            phase5_steps(page)
        if "campaigns" in PARTS:
            campaign_steps(page)
        if "settings" in PARTS:
            settings_steps(page)
            switchover_steps(page)
            page.click("[data-theme=ember]")
            page.wait_for_timeout(800)
            assert page.evaluate("document.documentElement.getAttribute('data-ptheme')") == "ember"
            page.screenshot(path=str(SHOTS / "theme-ember.png"))
            page.click(f"[data-theme={original}]")
            page.wait_for_timeout(500)


def pages_steps(page) -> None:
    """Every page in the menu, and the guided setup."""
    if True:
        for route, tile in ROUTES.items():
            page.evaluate(f"location.hash = '#/{route}'")
            page.wait_for_timeout(700)
            on = page.eval_on_selector_all(".pt-tile.on", "els => els.map(e => e.dataset.tile)")
            assert on == ([tile] if tile else []), (route, on)
            page.screenshot(path=str(SHOTS / f"{route}.png"))

        setup_steps(page)


def cast_steps(browser, page, errors: list) -> None:
    """The Cast page, a profile, a chat started from it, the persona menu, and the same on a phone."""
    if True:
        # --- Phase 2: the Cast page, profile, scenario, start chat -------------------
        page.evaluate("location.hash = '#/discover'")
        page.wait_for_selector(".pt-card", timeout=15_000)
        page.screenshot(path=str(SHOTS / "discover-grid.png"), full_page=True)
        cards = page.locator(".pt-card").count()
        page.fill("#pt-q", "zzzz-no-such-character")
        page.wait_for_timeout(300)
        assert page.locator(".pt-card").count() == 0, "search should filter the grid"
        page.fill("#pt-q", "")
        page.dispatch_event("#pt-q", "input")
        page.wait_for_timeout(300)
        assert page.locator(".pt-card").count() == cards
        page.locator(".pt-card").first.click()
        page.wait_for_selector(".pt-prof-head h2", timeout=15_000)
        assert "#/character/" in page.evaluate("location.hash")
        page.wait_for_timeout(600)
        page.screenshot(path=str(SHOTS / "profile.png"))
        if page.locator("[data-greet='1']").count():
            before = page.inner_text(".pt-greet")
            page.click("[data-greet='1']")
            assert page.inner_text(".pt-greet") != before, "greeting picker should switch text"
        if page.locator("[data-act=scenario]").count():
            page.click("[data-act=scenario]")
            page.wait_for_selector("#sc-preset", timeout=5_000)
            page.wait_for_timeout(500)                      # let the fade-in finish
            page.screenshot(path=str(SHOTS / "scenario.png"))
            page.click(".pt-narrow [data-close]")
            page.wait_for_timeout(300)
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)
        assert page.locator(".pt-prof").count() == 0, "Esc should close the profile"
        assert page.evaluate("location.hash") == "#/discover"
        # deep link survives a reload
        first_id = page.locator(".pt-card").first.get_attribute("data-open")
        page.goto(f"{URL}/whimsy/#/character/{first_id}")
        page.wait_for_selector(".pt-prof-head h2", timeout=120_000)
        start_presets_steps(page)
        before_chats = page.locator("[data-chat]").count()
        page.click("[data-act=start]")
        page.wait_for_function("location.hash.startsWith('#/chat/')", timeout=15_000)
        page.wait_for_timeout(800)
        assert page.locator(".pt-prof").count() == 0
        assert page.locator("[data-chat]").count() == min(before_chats + 1, 30), "new chat in the rail"
        page.screenshot(path=str(SHOTS / "started-chat.png"))

        if not os.environ.get("WHIMSY_SKIP_CHAT"):
            chat_steps(page)
        page.click("#pt-persona")
        page.wait_for_timeout(400)
        page.screenshot(path=str(SHOTS / "persona-menu.png"))
        page.keyboard.press("Escape")

        mobile = browser.new_page(viewport={"width": 400, "height": 860},
                                  storage_state=page.context.storage_state())
        mobile.on("console", lambda m: errors.append(f"[mobile] {m.text}") if m.type == "error" else None)
        mobile.goto(f"{URL}/whimsy/#/discover")
        mobile.wait_for_selector("#pt-persona-name", state="attached", timeout=120_000)
        mobile.wait_for_timeout(1000)
        mobile.screenshot(path=str(SHOTS / "mobile.png"))
        mobile.goto(f"{URL}/whimsy/#/character/{first_id}")
        mobile.wait_for_selector(".pt-prof-head h2", timeout=120_000)
        mobile.wait_for_timeout(600)
        mobile.screenshot(path=str(SHOTS / "mobile-profile.png"))
        mobile.goto(f"{URL}/whimsy/#/discover")
        mobile.wait_for_selector(".pt-card", timeout=60_000)
        mobile.click("#pt-burger")
        mobile.wait_for_timeout(500)
        mobile.screenshot(path=str(SHOTS / "mobile-drawer.png"))


if __name__ == "__main__":
    raise SystemExit(main())
