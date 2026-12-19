# Adventure packs in Whimsy V2

Status: approved 2026-12-13

An adventure pack becomes something a player makes, sees, shares, imports and deletes, instead of a file
that a campaign's Saves tab builds on the spot:

- A scenario with a world gets **Create adventure pack**.
- A new **Adventure packs** page lists the packs you made and the packs you imported.
- From there you export a pack you made, or play or delete one you imported. Deleting removes everything it
  brought in.

Asked for by the owner on 2026-12-13, after D-38 made an import end in a campaign: "we also need a way to
delete an adventure pack … more formal about the creation of an adventure pack as a designation". narrative_engine's
side is JotunheimPress/narrative_engine `ADVENTURE_PACKS_PLAN.md` (NE below).

## Today

- **Sharing** is the Saves tab's "Share as an adventure pack…":
  - The button is `appcode/ui/campaign.py:767`, wired at line 908, with `_adventure` at line 1055.
  - It opens `ShareDialog` (`appcode/ui/adventure.py`), using `Campaigns.adventure`
    (`appcode/bff/campaigns.py:490`).
  - It downloads through `POST /pmedia/adventure/export` (`whimsy_web/media.py:311`), which passes
    `persona`/`secrets` to NE's `GET /scenarios/{id}/adventure` (`services/ne_client.py:385`).
- **Importing** is on the Campaigns screen:
  - The button is `appcode/ui/campaigns.py:32`, handled by `import_adventure` (`appcode/ui/adventure.py`).
  - It goes through `/pmedia/adventure/import/…` (`whimsy_web/media.py:255–365`).
  - It ends in a campaign (D-38 in `WHIMSY_SERVICES_PLAN.md`).
- **Scenarios** are edited as Presets:
  - The editor is `PresetEditor` in `appcode/ui/people.py:437`, and `_world_html` at line 516 shows the
    world part.
  - It saves through `People` (`appcode/bff/people.py:241`) and `catalog.preset_to_scenario`
    (`services/catalog.py:178`), which keeps the stored record's other fields, so NE's new `pack` field
    survives a save.
- **Pages** are listed in `TILES` and `SCREENS` (`appcode/whimsy.py:42–62`).
- **Nothing lists or deletes a pack.** The owner's V2 project holds one import from before this plan: Haldon
  Legacy and The First Legacy, plus Rowan Halden, who was copied in by hand.

## Decisions

- **D-1: Packs live on a new Adventure packs page.** (owner) The page:
  - has a tile after Campaigns: route `packs`, label "Adventure packs", icon `mdi-package-variant`;
  - lists "Made by you" with Export, Edit and Unmark;
  - lists "Imported" with Play and Delete;
  - has the import button.

  Campaigns keeps its import button. The Saves tab's share button goes, and `ShareDialog` and
  `Campaigns.adventure` go with it.
- **D-2: "Create adventure pack" is in the scenario editor, for a scenario with a world.** (owner) It opens the
  pack dialog: name, about, the persona boxes. After the pack is made, the editor's button reads "Adventure
  pack…" and opens the same dialog, which then also offers Export and Unmark.
- **D-3: The pack dialog's defaults.** (Claude)
  - **Name** defaults to the scenario's name.
  - **About** is empty.
  - **Include the persona** is ticked when the scenario names one. The note from D-38 says what unticking
    means.
  - **And their secrets** is **unticked**: making a pack is now a deliberate step that is saved, and a
    secret leaving by default was the one point PR #29 left unfixed.
  - Cost if wrong: one more box to tick for someone who wants secrets in.
- **D-4: Export downloads the pack as its settings say, with no questions.** It uses
  `POST /pmedia/adventure/export {scenario_id}`, and NE reads the settings (NE D-7). (Claude)
- **D-5: Play on an imported pack starts a campaign as D-38's import does.** With the pack's persona, it
  starts and opens the campaign. Otherwise it opens the wizard on the pack's world and scenario. (Claude)
- **D-6: Delete asks once, showing NE's dry run.** (owner: items and campaigns; reused ones kept and named)
  - The confirmation lists the campaigns, world, scenarios, characters and persona that go, then "Kept,
    because they're in use:" with each kept item and its reason.
  - After a yes the page deletes, refreshes the sidebar, and says what went. When something failed, it says
    "Some of it couldn't be deleted: … Delete again to finish."
  - Cost if wrong: one dialog for a large pack is long. It shows the first 12 characters and "and N more".
- **D-7: A pack whose persona is gone shows "its persona was deleted" on its row.** Export is refused, with
  the reason, until the pack is edited. (Claude)

## Open questions

None.

## Steps

### [x] S-1: The client and the BFF know packs
- Files:
  - `services/ne_client.py`;
  - `appcode/bff/packs.py` (new);
  - `whimsy_web/media.py`: export takes `{scenario_id}` only;
  - `tests/ne_files.py`: the fake NE learns the NE routes;
  - `tests/test_packs.py` (new).
- Interfaces:
  - Client: `set_pack(scenario_id, body)`, `unmark_pack(scenario_id)`, `packs()`,
    `delete_import(import_id, dry_run)`.
  - `Packs` (BFF): `list()`, `save(scenario_id, name, about, persona, persona_secrets)`,
    `unmark(scenario_id)`, `check_delete(import_id)` and `delete(import_id)`.
  - Each returns `{"ok": True, …}` or `{"ok": False, "error"}`, as `Campaigns` does.
- Check: `.venv/bin/python -m pytest -q tests` passes. New tests cover each `Packs` method against the fake
  NE, and export with no persona arguments.
- Needs: NE S-1..S-3 merged
- Ticket: #30
- Done 2026-12-13: `pytest -q tests` → 1111 passed, 1 skipped; `tests/test_packs.py` 7 (4 mutants caught); the spec test matches narrative_engine's branch
### [x] S-2: A scenario can be made into a pack, and the Saves tab no longer shares
- Files:
  - `appcode/ui/people.py`: a section in `PresetEditor` when a world is picked;
  - `appcode/ui/adventure.py`: `PackDialog` replaces `ShareDialog`;
  - `appcode/ui/campaign.py` and `appcode/bff/campaigns.py`: the share button and `adventure` go;
  - tests.
- Values:
  - The section's heading is "Adventure pack". Its help text: "Share this scenario and its world as a
    pack anyone can import and play from the start."
  - The dialog's buttons: "Save", then "Export", "Unmark" and "Cancel".
  - A scenario with no world shows "Pick a world to make this scenario an adventure pack."
- Check:
  - The tests pass.
  - A source test shows the Saves tab has no `data-adventure`.
  - A preset saved after its pack was made still has `pack`.
- Needs: S-1
- Ticket: #31
- Done 2026-12-13: `pytest -q tests` → 1113 passed, 1 skipped (S-2's: a preset saved after its pack keeps it and sends it back, source checks for the Saves tab, editor and dialog defaults); the page itself is checked in S-4
### [x] S-3: The Adventure packs page
- Files:
  - `appcode/ui/packs.py` (new);
  - `appcode/whimsy.py`: the tile and screen;
  - `appcode/ui/adventure.py`: `import_adventure` and the start-after-import step are shared with the page;
  - tests.
- Values:
  - Empty states: "You haven't made a pack yet. Open a scenario in Presets and choose Create adventure
    pack." and "Nothing imported yet."
  - Each row's sub-line:
    - made: world · "with <persona>" or "no persona";
    - imported: world · imported <date> · "imported again" when `seen_before`.
- Check: tests, then the browser check in S-4.
- Needs: S-1, S-2
- Ticket: #32
- Done 2026-12-14: `pytest -q tests` → 1116 passed, 1 skipped; the page passes S-4's browser check
### [x] S-4: The whole round trip works in a browser
- On a dev V2 on `:7871`, against two scratch NE projects, with the D-38 harness (`launch.py` and
  `check.py` in the session scratchpad; no GPU):
  1. Account A makes Lantern Harbor's scenario into a pack and exports it. The same pack exported again
     has the same `pack_id`.
  2. Account B imports it, sees it under Imported, plays it, and a campaign opens.
  3. B adds one of the pack's characters to a world of their own, then deletes the pack.
  4. The dialog lists the campaign, world, scenario, characters and persona, with that character under
     Kept.
  5. After the delete, B's project holds only that character and their own world.
  6. A unmarks the pack. The scenario stays, and the pack leaves Made by you.
- Check: every step passes, with no console errors, and the scratch projects are emptied afterwards.
- Needs: S-3, NE running the S-3 code (NE S-4, or a dev NE)
- Ticket: #33
- Done 2026-12-14: 20/20 on the final code, no console errors or warnings. Ran against a dev narrative_engine on its branch (port 7876, scratch Postgres in podman), so neither live service was touched. The servers, the database and the worktree were removed afterwards
### [x] S-5: Live (running service: ask)
- Rebuild the `whimsy` container on the merged code (`./run-podman.sh --rebuild`).
- Undo: run it on `localhost/whimsy:pre-packs`, tagged first.
- Check: `/whimsy/login` returns 200. The owner's Adventure packs page lists Haldon Legacy under Imported,
  and its Delete dry run names the world, The First Legacy, the 16 characters and Rowan Halden. That's
  only looked at, not deleted.
- Needs: S-4, merged; NE S-4 done
- Ticket: #34
- Done 2026-12-14: rebuilt on `7decac5` (old image kept as `localhost/whimsy:pre-packs`); `/whimsy/login` → 200, healthy, and from inside the container narrative_engine's `/packs` lists Haldon Legacy. The page itself wasn't opened as the owner (no login here). The delete dry run names the world, The First Legacy and the 16 characters but not Rowan Halden: narrative_engine D-15
## Likely failures

1. The page is open while NE runs the old code → `GET /packs` returns 404 → the page says "narrative_engine
   needs updating for adventure packs" instead of an empty list → S-1 test.
2. A double click on Delete or Play → one request, like the wizard's busy guard → S-3 source test plus S-4.
3. Deleting the pack whose campaign is open in another tab → that tab's next call gets 404 and shows "this
   campaign no longer exists", as a deleted campaign does today → S-4 step 5, with a second tab.
4. A scenario edited in Presets while its pack dialog is open → the dialog saves only the pack fields
   (`PUT …/pack`), so neither overwrites the other → S-2 test.
5. A sidebar listing campaigns that are gone → the page calls `app.refresh()` after a delete → S-4.

## Not doing

- Frozen snapshots of a pack, or updating an imported pack from a newer file (NE's "Not doing").
- Sharing a campaign's story (continue mode).
- Deleting a pack you made deletes nothing but the designation; the scenario stays.

## Decided while building
- **D-8: Built before narrative_engine's steps merged**, against the fake and narrative_engine's branch spec
  (`tests/test_ne_client.py` reads the sibling checkout). S-4 still needs a narrative_engine running them.
  (Claude)
- **D-9: `Packs.offer(scenario_id)` feeds the pack dialog** (scenario, world, persona and secret count, the pack if
  any), beside S-1's five methods. A test pins that Whimsy's world, persona and card editors keep an import's
  tag, so an edited item still goes with its pack. (Claude)
- **D-10: A new scenario says "Save this scenario, then make it an adventure pack."** The dialog works on the stored
  scenario, so it needs one. Presets lists a pack with an "adventure pack" tag. (Claude)
- **D-11: `tests/smoke_web.py`'s adventure steps were already stale** (they click the companion-era dialog's
  `#ad-fresh` / `#ad-continue`, gone since S-8) and are left as they are; S-4's check covers packs in the
  browser. (Claude)
- **D-12: S-4 ran against a dev narrative_engine** on its branch: a worktree on port 7876 with a scratch Postgres
  container, so neither running service was touched before review. "B adds a character to a world of their own" was
  done through narrative_engine's API rather than the world editor, which the S-1 tests cover. (Claude)
- **D-13: Play is shared with the import** (`ui/adventure.play_pack`). A screen with a `wizard_data` method (Adventure
  packs) loads what the wizard picks from only when Play needs the wizard. The page's text helpers are plain Python
  in `ui/pack_text.py`, so tests can run them. (Claude)
- **D-14: The test engine follows narrative_engine's review fixes** (its D-12..D-14): a PUT never changes a
  scenario's `pack` and keeps an item's import tag, and a POST can't make a pack. From Whimsy's own review:
  Presets stops if it is left while the pack list loads. Not fixed, since both ship together: with a
  narrative_engine from before packs, Save in the pack dialog says "Not Found" and an export has no persona. (Claude)

