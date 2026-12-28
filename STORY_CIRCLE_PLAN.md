# The storyteller in Whimsy

Status: approved 2026-12-27 (owner)

A playthrough can have a story that shapes itself around the player's character, using narrative_engine's story
circles (its `STORY_CIRCLE_PLAN.md`). The player is never shown what is planned: they find out by playing. This is the
proof of concept; MythWarden's version for GMs follows it. "Campaign" and "playthrough" are used as in
`WORLD_ERAS_PLAN.md`.

## Today

- `Wizard` (`appcode/ui/campaigns.py:175`) starts a playthrough; `PresetEditor` (`appcode/ui/people.py:450`) edits a
  campaign; the side panel's tabs are in `appcode/ui/campaign.py`, and one of them is Debug.
- Nothing in Whimsy knows of a story's shape.

## Decisions

- **D-1: The circle is the player's, hidden, and revealed by the narrative.** (user)
- **D-2: No switch shows what is ahead,** in the Debug tab either, which says only that a story layer was used and its
  size. (Claude, from D-1)
- **D-3: The player is asked what their character wants, and not what they need.** (Claude; narrative_engine's D-8)
- **D-4: On for new playthroughs, off for those that exist,** with a switch in the playthrough's options. (Claude)

## Open questions

None.

## Steps

### [x] S-1: a playthrough can have a story
- Files: `appcode/ui/campaigns.py`, `appcode/ui/campaign.py`, `appcode/ui/people.py`, `appcode/bff/campaigns.py`,
  `services/catalog.py`, `services/ne_client.py`, `models/schema.py`, `tests/test_campaigns_ne.py`,
  `tests/test_people_ne.py`.
- Values: starting one has "What does your character want?" (optional) and "Let the storyteller shape this
  playthrough". A campaign's editor has "The story's question", "What the character wants" and "What they really
  need", the last marked "Players won't see this". Another user who plays the campaign is never sent the need.
- Check: tests for each field, and for a playthrough begun before this; with an older narrative_engine the controls
  are hidden.
- Needs: narrative_engine S-2
- Ticket: #14
- Done 2026-12-27: the whole suite, 507 passed, 1 skipped (`tests/test_story_tab.py`: starting with it, the switch, the campaign editor, an older narrative_engine); wizard, editor and switch used in a browser against scratch services.

### [x] S-2: a Story tab tells what has happened
- Files: `appcode/ui/story_tab.py` (new), `appcode/ui/campaign.py`, `appcode/bff/campaigns.py`,
  `services/ne_client.py`, `whimsy_web/assets/help.html`, `tests/test_story_tab.py` (new).
- Values: the told lines, oldest first, each opening the turn it came from. Before there are any: "Your story will
  gather here as you play." A finished circle is a card with its eight beats, what the character wanted and what they
  needed.
- Check: tests; in a browser, a marker placed in a planned beat is in no answer the server sends, Debug included.
- Needs: S-1, narrative_engine S-7
- Ticket: #15
- Done 2026-12-27: tests as in S-1; in a browser, a marker in the planned beats was in none of the 74 answers the page got, Debug included; a told line opens its turn; no console errors; also looked at on a phone-sized window.

### [x] S-3: live on the workstation
- **Changes a running service: ask first**, together with narrative_engine S-8. Undo: the tagged rollback image.
- Check: the suite passes; existing playthroughs open with the story off.
- Needs: S-2
- Ticket: #16
- Done 2026-12-28: live with #17; suite 537 passed; all 8 existing playthroughs have the storyteller off.

## Likely failures

1. The hidden plan reaches the page inside the state → S-2's marker check.
2. A player thinks nothing is happening → the empty text in S-2, and the guide.

## Not doing

- Tools to edit or steer a circle: those are the GM's, in MythWarden.
- Showing which beat the story is in.

## Decided while building

- **D-5: The switch and "What does your character want?" are in the Story tab,** not the row under the story, which is
  full, and where they sit beside what they shape. Cost if wrong: moving two controls. (S-1)
- **D-6: Whether narrative_engine has the storyteller is asked of its story route,** for a campaign that can't exist: an
  engine with the route refuses with its own code, an older one with a bare 404. One small call when the campaign list
  or the presets open. Cost if wrong: the fields are hidden or do nothing. (S-1)
- **D-7: The labels say "campaign" until World eras S-1 renames it to playthrough,** so one screen doesn't use two
  names for one thing. (S-1)
