# Adventure packs

> **History.** The in-repo code this describes was removed in WHIMSY_SERVICES_PLAN.md S-12 (2026-12-15);
> narrative_engine, ported from it, does this now. Kept as the record of what was decided and measured.

Status: approved 2026-12-01

A player picks one of their campaigns and exports it as one file, an **adventure pack**: its
world, scenario and cast, and, if they choose, their persona and the story so far. Any user of
any Whimsy can import it. A pack says nothing about the account that made it: no username, user
id, password, settings, chats or other people's data. Importing only ever adds new copies.

## Today

- **`whimsy_library` zip** (`services/library_io.py`, Settings → Your library, `manage.py
  export-library`): one user's *whole* library. No accounts, hashes or keys, and library files
  hold no owner id, but the manifest (`:131`) and the filename (`whimsy_web/media.py:167`,
  `manage.py`) carry the username. It keeps the original ids and skips what is already there.
- **`whimsy_cast`** (`services/cast_io.py`): a campaign for other engines. There is no import.
- **Seed packs** (`services/world_io.py`, `manage.py import-world`): a folder, command line
  only. The scenario reader drops people, members, lore and scene buttons.
- **A campaign is a play-through** (`Campaign`, `models/schema.py:560`): it points at a world, a
  scenario (may be blank) and a persona. Its cast comes from `world.cast`, `scenario.members` and
  the starting state (`main.py:2176`). Cards can also join during play (promoted or linked), and
  many members have no card at all: in The First Legacy 16 of 33 have a card.
- **The persona runs through a played campaign:** the player's member id *is* the persona id
  (`services/cast.py:77`), and the events are about them.
- Must not touch: the library format's merge rules, seed packs, turn code, stored schemas.

## Decisions

- **D-1: The exporter chooses fresh start or continue the story.** Fresh start is the default;
  continue must include the persona. (user)
- **D-2: No account data in a pack.** (user) Content is built from an allow-list of models, never
  by copying a library folder. Zip times are constant and file names come from pack order.
- **D-3: The persona is optional in a fresh start.** (user) Left out, its id is cleared from the
  scenario, lore access and starting state. Text that *names* it isn't rewritten: the export
  lists where, so the player can edit it. Rewriting prose by machine would damage it.
- **D-4: New format `whimsy_adventure` v1**, not an extension of seed packs (they drop fields) or
  the library (it keeps ids, so two users' copies could collide). Cost if wrong: one more format
  to maintain. (Claude)
- **D-5: Every imported item gets a new id, always.** References follow; nothing is matched to
  or replaces what is there. Importing the same file twice makes a second copy and says so.
  World and campaign names already in use get " (2)"; card names don't, since the story uses them.
  (Claude)
- **D-6: Fresh start imports no campaign.** It brings the world, scenario and cards; the import
  then opens the New campaign wizard on them, where the player picks who they play. A campaign
  without a scenario gets one made in the pack, named after it. Continue imports the campaign,
  ready for its next turn. (Claude)
- **D-7: Cast choice.** Every member with a card is ticked: the world's, the scenario's and those
  who joined during play, who become scenario `members`. A continue pack takes every card the
  campaign uses, with no choice, because the story refers to them. In a fresh start, members
  without a card are listed unticked; ticking one makes a card of its name and `profile`.
  (user: "all associated cast"; Claude: the details)
- **D-8: Left out of a continue pack:** undone turns, old save points, recall indexes (rebuilt
  on the next memory job), `summary_history`, suggestions and event `provenance` except
  `opening` and `voice` (`main.py:2462` reads it). Undone text is what the player threw away; the
  rest is bulk or diagnostics. Cost: the importer can't go back past the point of export, or use
  Another take on the turn they arrive at. (Claude)
- **D-9: A pack holds the world's secrets**, which the narrator needs. The export says so. The
  persona's own secrets are a separate tick, on by default. (Claude)
- **D-10: Library exports stop carrying the username**, in the manifest and the filename. Same
  format version; old files still import. (user: isolate the user from the backup)

## Open questions

None.

## Steps

### [x] S-1: a test environment, and the baseline
- Done 2026-12-01: 669 passed, 1 skipped, nothing failing.
- Files: none in git (`.venv/`, as CLAUDE.md "host-side dev" says, wapyt from git at `WAPYT_REF`)
- Check: `.venv/bin/python -m pytest -q tests`; record the counts and any failures already there.
- Needs: nothing

### [x] S-2: library exports without the username
- Done 2026-12-01: tests/test_library_io.py → 20 passed.
- Files: `services/library_io.py`, `whimsy_web/media.py`, `manage.py`, `tests/test_library_io.py`, `CLAUDE.md`
- Values: filename `whimsy-library-YYYYMMDD-HHMM.zip`; no `username` key in the manifest.
- Check: a test that an export by user `zz-unique-name` has those bytes in no member, manifest
  or filename; an old manifest with `username` still imports.
- Needs: S-1

### [x] S-3: the export
- Done 2026-12-01: tests/test_adventure_io.py → 53 passed (S-3 and S-4 together).
- Files: `services/adventure_io.py`, `tests/test_adventure_io.py`
- Interfaces: `gather(lib, campaign_id) -> Contents`, for the dialog: cards, cardless members,
  persona, `mentions`. `export_pack(lib, campaign_id, choice: Choice, out) -> manifest`, where
  `Choice(mode="fresh"|"continue", card_ids, member_ids, persona, persona_secrets)`.
  `AdventureError(ValueError)`.
  Zip: `manifest.json` {format, version, pack_id (random), mode, name, exported_at (date only),
  counts}, `world.json`, `scenario.json`, `characters/NNN.json`, `persona.json`?,
  `campaign/{campaign,state}.json` and `campaign/events.jsonl` (continue only).
- Values: `mentions` = whole-word, case-insensitive hits for the persona's name and first name
  (when it is left out) and the account's username, as (item, field). `seed_pack` and
  `World.seed_id` are dropped, so a later seed import can't match or replace a copy.
  `is_default` is never set. Unticked cards leave `world.cast`, scenario `cast`/`members`, lore
  `access` and the starting state. Removing access only ever hides an entry.
- Check: tests for both modes; account name, user id, other cards, chats, settings and an undone
  turn's text appear nowhere in the bytes; continue without the persona is refused.
- Needs: S-1

### [x] S-4: the import
- Done 2026-12-01: as S-3. On a copy of the real library: the first 6.1 MB fresh, 6.8 MB continue;
  The Second Campaign 7.9 / 8.7 MB; all in 0.3 s; timelines equal (960 and 32 events); every portrait kept.
- Files: `services/adventure_io.py`, `tests/test_adventure_io.py`
- Interfaces: `read_pack(source) -> Pack` (checks, writes nothing), `import_pack(lib, pack) ->
  {mode, name, world_id, scenario_id, campaign_id, persona_id, counts, seen_before}`.
- Values: old ids → new UUIDs over every string and dict key in the pack. `pack_id` is kept in
  `World.extra["adventure_pack"]` to spot a repeat. Archive checks are library_io's, shared rather
  than copied, with 512 files, 64 MiB a file, 512 MiB in all. Portraits must be PNG or JPEG, else
  dropped. Everything is parsed through the models first. Order: cards, persona, world, scenario,
  campaign last; a failure removes what this import wrote. Event `seq`, `revision` and
  `summary_through` stay as they were.
- Check: round trip into a second user's library. No id is shared with the source; every
  reference resolves; a continued campaign's timeline equals the source's; `campaign_store.commit`
  lands the next turn, and Another take on the last imported turn is refused cleanly;
  importing twice gives two copies.
- Needs: S-3

### [x] S-5: command line and routes
- Done 2026-12-01: tests/test_adventure_routes.py; full suite in S-6.
- Files: `manage.py`, `whimsy_web/media.py`, `appcode/bff/campaigns.py`, tests
- Interfaces: `manage.py export-adventure CAMPAIGN_ID --user NAME [--continue] [--persona]
  [--out FILE]`, `import-adventure FILE --user NAME [--dry-run]`. `Campaigns.adventure(campaign_id)`
  gives the dialog's contents. `POST /pmedia/adventure/export` → a file;
  `/pmedia/adventure/import/start`, `…/{upload}/part`, `…/{upload}/check` (what's in it, keeps the
  upload), `…/{upload}/finish`. The upload code is shared with the library's. CSRF on every POST.
- Values: filename `<campaign-name>.whimsy-adventure.zip`. Export waits for a pending extraction
  (`_await_extraction`), so a turn's changes are in it.
- Check: route tests, including another user's campaign (404), no CSRF token, and a library zip
  sent as a pack.
- Needs: S-4

### [x] S-6: the screens
- Done 2026-12-01: tests/smoke_web.py (chat steps skipped) → 0 console errors; by browser, packs made by
  one account imported and opened by a second. Suite 736 passed, 1 skipped.
- Files: `appcode/ui/campaign.py` (the saves panel, above Export), `appcode/ui/campaigns.py`,
  `appcode/ui/settings.py` and `ui/common.py` (shared upload), `tests/smoke_web.py`, the guide
- Values: **Share as an adventure pack…** opens a dialog: Fresh start / Continue the story, cast
  ticks, *Include my persona (name)*, *and their secrets*, the mentions list, and "Anyone with the
  file can read the world's secrets." Fresh start has the persona unticked; continue ticks and
  locks it. **Import an adventure pack…** is on Campaigns, shown even with no worlds. It shows
  what is inside, then Add to my library, then the wizard (fresh) or the campaign (continue).
- Check: `tests/smoke_web.py` on a throwaway library with no console errors; by hand, export as
  one user and import as another.
- Needs: S-5

### [x] S-7: docs, and a trial on the real campaigns
- Done 2026-12-01, on a copy of data/, in the browser, one account to another: the first 6.1 MB fresh, 6.8 MB
  continue (33 cast, whole story); The Second Campaign 7.9 and 8.7 MB (12 cast). No console errors.
- Files: `CLAUDE.md`, `README.md`, `INSTALL.md`
- Check: on a **copy** of `data/`, export The First Legacy (both modes) and The Second Campaign
  Dreams (fresh, no persona), import each into a new library, read the mentions list, and compare
  counts. Record sizes and times here.
- Needs: S-6

### [x] S-8: rebuild the running Whimsy
- Done 2026-12-01: rebuilt (old image tagged `companion:before-adventure-packs`), data files identical
  before and after, health ok; sign-in, campaigns and a pack out and in confirmed by the user.
- **Changes a running service: ask first.** `./run-podman.sh --rebuild`. Undo: tag the current
  image first and run it again.
- Check: health is ok, sign-in works, both campaigns open, one export and import in the browser.
- Needs: S-7

## Likely failures

1. A card used only by a promoted member (`id != card_id`) is missed → it is in the pack and
   linked after import → S-3, S-4 tests with such a member.
2. A world card that no longer exists → skipped and reported, export still works → S-3 test.
3. A pack from a newer Whimsy, or a hostile zip (`..`, links, bomb, wrong types) → refused with
   the reason, nothing written → S-4 tests.
4. The disk fills or the server stops halfway → no half campaign is listed; leftovers are whole
   cards at worst → S-4 test with a failing write.
5. A turn is being played during export → state and events are of the same revision → S-5 test.

## Not doing

- Merging an imported pack into a world you already have, or updating an earlier import.
- Sharing straight to another user on the same Whimsy; a pack gallery; signing packs.
- Whole-server backup with accounts (INSTALL.md has it), and an import offer at first sign-in.
- Chats, relationships and long-term memories from chat scenes: these stay in the library export.

## Decided while building
- **D-11: Portraits lose their embedded text** (PNG text, EXIF and time chunks; JPEG EXIF, XMP and
  comments) on export. They can hold an earlier card or a generator's workflow with file paths.
  The pixels are untouched. Cost if wrong: someone loses a caption. (Claude)
- **D-12: A persona left out also leaves the People lists** of the scenario and cards (exact name).
  Otherwise they come back as an NPC; The Second Campaign lists the player there. (Claude)
- **D-13: The command line takes `--persona`, not `--no-persona`**, so a fresh start leaves the
  persona out unless asked, as the dialog does. (Claude)
- **D-14: Packs carry fresh ids from the export on**, not only after import. An id made by hand or
  by a seed could say something about the library, and shared ids would link packs. (Claude)
- **D-15: Packs leave out what an import left behind and the player can't see**: other apps' card
  and lore extensions, a converted card's source file, unused `extra` keys of worlds and personas.
  Found in review. Cost if wrong: another app's fields don't survive a trip through a pack; card
  and World Info exports still carry them. (Claude)
- **D-16: Ids are remapped to the last one.** Any UUID in a pack is new, members without a card
  included, and lore access names only people in the pack. Text fields are never remapped. Found
  in review: D-14 covered only the listed items. (Claude)
- **D-17: Facts and seed ids are new in every pack too** (lore entries, persona secrets, `seed_id`),
  changed only in the fields that hold them, since they can be ordinary words. A reference to a fact
  or seed that isn't in the pack is dropped. Found in the second review. (Claude)
- **D-18: Event payloads are an allow-list by type, out and in** (`_PAYLOADS`): the model's
  proposals, refusals and copies of the state stay behind, and wrong shapes are dropped. Packs hold
  no `rolled_back` events; what they undid isn't there. Cost: a new event type needs a line. (Claude)
- **D-19: The export reads its own pack before handing it out** (`read_pack` on the finished file), so "saved" means
  it can be imported. A scenario whose starting state doesn't load stops a fresh start with the
  reason; a continue pack leaves that state out, since play is past it. (Claude)
- **D-20: States name only people in the pack** (`_only`), an allow-list instead of removing the
  ones known to be missing. From the third review. (Claude)
