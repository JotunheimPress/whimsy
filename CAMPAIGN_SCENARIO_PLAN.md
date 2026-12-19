# A campaign shows the scenario it started from

Status: approved 2026-12-15 (owner)

The owner wants each campaign to show its scenario as a reference point (2026-12-15), and to play the same
scenario again with the same character in another campaign. The second already works (Campaigns → New:
world, scenario, who you play); nothing on a campaign says what it started from. narrative_engine keeps a
copy of the scenario at campaign start and serves it (JotunheimPress/narrative_engine
`CAMPAIGN_SCENARIO_PLAN.md`); Whimsy shows it on the campaign, names the scenario and character in the
campaign list, and starts another campaign from the same scenario and character in one click.

## Today
- The campaign screen (`appcode/ui/campaign.py`) has side tabs `TABS`: Cast, Scene, Saves, Debug. No
  scenario anywhere.
- The list (`appcode/bff/campaigns.py:75–96`, `appcode/ui/campaigns.py:94`) shows name, world, place and
  date; search matches name, world and place. It already loads every scenario and persona.
- The new-campaign `Wizard(view, world_id, scenario_id)` (`appcode/ui/campaigns.py:171`) takes a world and
  scenario but is opened only empty; `CampaignsView` and `PresetsView` (`appcode/ui/people.py:361`) ignore
  their route `arg`.
- `services/ne_client.py` maps narrative_engine's operation ids; `tests/conftest.py` FakeNE stands in.
- Must not change: how a turn is played, the scenario editor, what Debug shows.

## Decisions
- **D-1: a Scenario tab on the campaign**, after Scene: `("scenario", "Scenario",
  "mdi-book-open-page-variant-outline")`. The side panel is where the campaign's reference material
  already is. (Claude)
- **D-2: the AI-only setup and hidden world notes stay behind a button** ("Show the AI-only setup",
  which asks narrative_engine with `secrets=true`), not shown by default. An imported adventure pack's setup
  is spoilers for its player; on the owner's own scenario it's one click. The choice isn't remembered.
  (Claude)
- **D-3: the list names the scenario and character from the live catalog**, not the copy: the list
  already has both, and fetching every campaign's copy would double its calls. A deleted scenario
  shows nothing there; the tab says it was deleted. (Claude)
- **D-4: "Start another campaign" opens the wizard filled in** (world, scenario, this campaign's
  character), not a campaign made at once, so the player can rename it or pick someone else.
  Route: `#/campaigns/start/<scenario_id>/<persona_id>`. (Claude)

## Open questions
None.

## Steps
### [x] S-1: the client and BFF read a campaign's scenario
- Files: `services/ne_client.py` (`campaign_scenario(campaign_id, secrets=False)`), `services/campaign_view.py`
  (`scenario_view(d, names)`), `appcode/bff/campaigns.py` (`Campaigns.scenario(campaign_id: str,
  secrets: bool = False)`), `tests/conftest.py` (FakeNE route), `tests/test_campaign_scenario.py` (new).
- Interfaces: `Campaigns.scenario` returns `{"ok", "started_from": {name, premise, start_location,
  start_date, at_start: [names], storyline: [names], people: [{name, relation}], opening: [{kind, text}],
  setup_hidden: n, lore: [{name, content}], lore_hidden: n} | None, "current": {"id", "name"} | None,
  "changed", "deleted", "secrets_included", "persona_id", "world_id"}`. `premise` is the copy's
  `description`. Card names come from the copy's `names`, falling back to the live card's name, then
  "(gone)". `kind` stays narrative_engine's (`narrator`, `char`, `note_user`, `note_ai`).
- Check: `.venv/bin/python -m pytest -q tests/test_campaign_scenario.py`: the shape from a FakeNE copy; with
  `secrets=True` the `note_ai` lines come through; narrative_engine down gives the page's failure dict
  (`present.ne_failure`); `test_bff_signatures` passes.
- Needs: narrative_engine S-2 (the route; FakeNE stands in for tests).
- Ticket: #67
- Done 2026-12-15: pytest tests/test_campaign_scenario.py tests/test_ne_client.py tests/test_bff_signatures.py → 42 passed; full suite 458 passed, 1 skipped

### [x] S-2: the campaign's Scenario tab
- Files: `appcode/ui/campaign.py` (`TABS`, `_render_scenario`, click handling), `appcode/static/whimsy.css`
  (only if the existing `pt-` classes don't cover it), `tests/test_campaign_screens.py`.
- Values, in order:
  1. A banner when needed: changed: "This scenario has changed since this campaign started." with
     **Open the current scenario**; deleted: "This campaign's scenario has been deleted. This is what it
     started from."; no copy: "This campaign started before Whimsy kept a copy of its scenario. This is
     the scenario as it is now." (then the `current` one is shown, through the same S-1 call with no copy).
  2. The scenario's name, its premise, "Starts at <place>, <date>".
  3. "In the opening scene": names; "In this storyline": the other names; "People": name, relation.
  4. "Opening": each line with its kind's label from the scenario editor (`OPENING_KINDS` in
     `appcode/ui/people.py`): Narrator, The character speaks, Note: only you see it.
  5. "World notes for this scenario": public ones by name, "+ n hidden".
  6. "AI-only setup: n lines hidden." with **Show the AI-only setup**, which reloads with secrets and lists
     the setup lines and hidden notes, labelled "Setup: only the AI sees it".
  7. **Start another campaign from this scenario** (D-4). A campaign with no scenario shows "This
     campaign started in the world, with no scenario." and no button.
- Check: screen tests render each of the four cases (copy, changed, deleted, no copy) and the secrets
  reload; `tests/smoke_web.py` opens the tab with no console error.
- Needs: S-1.
- Ticket: #68
- Done 2026-12-15: pytest tests/test_scenario_tab.py → 4 passed; browser check on the scratch account against the rebuilt services (no model calls): the start route filled world, scenario and character; the tab showed the copy without its setup, then the setup on request; Start another campaign opened the wizard filled in; the list row read "Scen Check World · Scen Check Arrival · Smoke User"; an edit gave "has changed" and its link opened #/presets/<id>; no console errors. tests/smoke_web.py's two new steps not run: the scratch library is empty

### [x] S-3: the list names scenario and character
- Files: `appcode/bff/campaigns.py` (`list`: `scenario`, `persona` per campaign), `appcode/ui/campaigns.py`
  (`render`), `tests/test_campaigns_ne.py`.
- Values: subtitle `<world> · <scenario> · <character> — <place> · <date>`, each part left out when empty;
  search also matches scenario and character.
- Check: a test lists two campaigns from one scenario with the same persona and a third with none, and reads
  the three subtitles; search by the scenario's name finds the two.
- Needs: nothing.
- Ticket: #69
- Done 2026-12-15: pytest tests/test_campaign_scenario.py → 6 passed; full suite 463 passed, 1 skipped

### [x] S-4: the routes that open the wizard and a scenario
- Files: `appcode/ui/campaigns.py` (`CampaignsView` reads `arg` `start/<scenario_id>/<persona_id>`; `Wizard`
  takes `persona_id`), `appcode/ui/people.py` (`PresetsView` opens the editor for `arg` = a scenario id),
  `tests/test_campaign_screens.py`.
- Values: an unknown scenario or persona id opens the wizard empty, or with what is known; the wizard's
  world comes from the scenario.
- Check: tests: the route fills world, scenario and persona; a deleted persona leaves the choice to the
  player; `#/presets/<id>` opens that scenario's editor.
- Needs: nothing (S-2's buttons use it).
- Ticket: #70
- Done 2026-12-15: pytest tests/test_campaign_scenario.py → 7 passed; the routes in the same browser check as S-2

### [x] S-5: rebuild and check it live (changes running services: ask first)
- Files: `CLAUDE.md` (the campaign screen line), this plan's ticks.
- Check: after narrative_engine's S-4, `WHIMSY_NPC_MAKER=on ./run-podman.sh --rebuild` (image tagged
  `pre-campaign-scenario` first; undo: retag it `latest` and rerun). On a scratch account: start a campaign
  from a scenario, see its tab; edit the scenario, see "changed"; start another from the tab with the same
  character; the list shows both with the same scenario and character. The owner's Haldon and Amber
  campaigns show the "no copy" banner. No console error.
- Needs: S-1–S-4.
- Ticket: #71
- Done 2026-12-15: narrative_engine and Whimsy rebuilt from `feature/campaign-scenario` (rollback: `localhost/narrative_engine:pre-campaign-scenario`, `localhost/whimsy:pre-campaign-scenario`), health OK; browser check on the scratch account against the rebuilt services (no model calls): the start route filled world, scenario and character; the tab showed the copy without its setup, then the setup on request; Start another campaign opened the wizard filled in; the list row read "Scen Check World · Scen Check Arrival · Smoke User"; an edit gave "has changed" and its link opened #/presets/<id>; no console errors. tests/smoke_web.py's two new steps not run: the scratch library is empty. Haldon's campaign reads `started_from: null` with its current scenario, as planned

## Likely failures
1. An old campaign (no copy) whose scenario was deleted → nothing to show → the tab says the scenario is
   gone and nothing was kept; S-2's check adds that case.
2. A branch (`branched_from`) → shows its original's copy (narrative_engine D-6) → the tab adds "Branched
   from <campaign>" when `branched_from` is set; S-2's check renders a branch.
3. A long opening (dozens of lines) → the side panel scrolls; lines are shown whole, as in the story.
4. narrative_engine not yet rebuilt with its S-2 → the route 404s → the tab says "This needs a newer
   narrative_engine." instead of failing; S-1's check covers a 404.
5. A persona deleted since the campaign started → "Start another" opens the wizard without a character
   chosen; S-4's check covers it.

## Not doing
- Editing the scenario from the campaign, or saving a campaign's copy as a scenario.
- Showing the copy in the campaign list.
- narrative_engine's side: its own `CAMPAIGN_SCENARIO_PLAN.md`.

## Decided while building
- **D-5: `Campaigns.scenario` returns `{ok, kept, scenario, current, changed, deleted, secrets_included}`,**
  with `scenario` the page's shape for the kept copy or, with none kept, the live scenario filtered the same
  way; not the campaign's `persona_id`/`world_id`, which the campaign screen already has from `open`.
  `old_engine` when narrative_engine has no such route. (Claude, S-1)
- **D-6: the tab's HTML is a plain module, `appcode/ui/scenario_tab.py`,** so its cases are unit-tested
  (`tests/test_scenario_tab.py`) as `ui/cast_filter.py` is; the scenario editor's opening-line labels moved
  there, one set for both. A branch says it shows its original's scenario, without naming the original
  (that would be another call). (Claude, S-2)
- **D-7: the row's subtitle and search are a plain module, `appcode/ui/campaign_row.py`,** for the same reason
  as D-6. A deleted scenario or player character is left out of the row rather than shown as "(deleted)": the
  campaign still plays, and the Scenario tab says it. (Claude, S-3)
- **D-8: five side tabs stack each icon above its label,** and the button reads "Start another campaign" (D-4's
  wording, with the rest in its tooltip): side by side, Debug and the button ran past the 360 px panel. (Claude, S-5)
