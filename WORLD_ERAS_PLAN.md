# Worlds as eras: the screens

Status: approved 2026-12-27 (owner)

Whimsy shows the four layers of narrative_engine's `WORLD_ERAS_PLAN.md`: a **setting**, a **world** that is one era of
it, a **campaign** that is a story in that world, and a **playthrough** of it. The rules and storage are
narrative_engine's; this plan covers the names and the screens.

## Today

- A story is a "scenario" and one run of it a "campaign", in about 220 places in `appcode/ui`.
- `appcode/ui/worlds.py` (`WorldEditor`, line 171) edits a world; the story's editor is `PresetEditor` in
  `appcode/ui/people.py:450`; `Wizard` in `appcode/ui/campaigns.py:175` starts a run.
- `services/catalog.py` maps worlds and scenarios (`WORLD_FIELDS`, `SCENARIO_FIELDS`, lines 37-40). A save starts from
  the stored record, so fields it doesn't list survive.
- Must not change: addresses (`#/campaign/…`), adventure pack files, BFF method names.

## Decisions

- **D-1: "Scenario" becomes "campaign" and "campaign" becomes "playthrough" on every screen and in the guide.** (user)
- **D-2: Code, addresses and routes keep their names.** Saved links and open pages go on working, and the names match
  narrative_engine's. Cost: code and screens differ, so `CLAUDE.md` gets the table. (Claude)
- **D-3: A playthrough never shows coming events.** The owner wants the story to reveal itself (`STORY_CIRCLE_PLAN.md`,
  D-1), so there is no switch for spoilers. The world's author still sees its timeline in the world editor. (Claude)
- **D-4: The rename ships first, on its own,** so it can be judged before anything else changes. (Claude)

## Open questions

None.

## Steps

### [x] S-1: the screens say campaign and playthrough
- Files: `appcode/ui/*.py`, `appcode/whimsy.py`, messages in `appcode/bff/*.py`, `whimsy_web/assets/help.html`,
  `README.md`, `CLAUDE.md`, `tests/test_words.py` (new).
- Values: "Campaigns" in the rail opens stories with their playthroughs under them. The buttons are "Start a
  playthrough" and "New campaign". Text the AI reads in Create is changed in the same step.
- Check: `tests/test_words.py` finds no "scenario" in the text of any screen; the suite passes; every screen is looked
  at in a browser, on a phone's width too.
- Needs: nothing.
- Ticket: #8
- Done 2026-12-28: `tests/test_words.py` → 4 passed; whole suite → 510 passed, 1 skipped, 1 failed (the route list, until S-4 and S-5 use narrative_engine's new routes); 26 pictures of the screens taken in a browser, four of them phone-sized, with no "scenario" on any page and no console errors.

### [x] S-2: a world can be a setting, or build on one
- Files: `appcode/ui/worlds.py`, `appcode/bff/campaigns.py`, `services/catalog.py`, `models/schema.py`,
  `tests/ne_campaigns.py`, `tests/test_campaigns_ne.py`, `tests/test_ne_client.py`.
- Values: worlds are listed under their setting. The editor has "This is a setting", "Builds on", "Starts" and "Ends",
  and shows the setting's lore read-only with "Replace here". A setting has no "Start a playthrough".
- Check: tests for saving, replacing and the refusals; a browser look. `test_the_routes_match_narrative_engines_spec`
  passes again: the campaign member and player routes it lacks go on its unused list.
- Needs: narrative_engine S-1
- Ticket: #9
- Done 2026-12-28: whole suite → 520 passed, 1 skipped, the route list among them; in a browser a setting, a world in it, "Replace here", both refusals and the delete warning worked, on a phone's width too, with no console errors.

### [x] S-3: a campaign has its own rules and says what it changes
- Files: `appcode/ui/people.py`, `appcode/bff/people.py`, `services/catalog.py`, `models/schema.py`,
  `tests/test_people_ne.py`.
- Values: "This story's rules", "How to narrate it", "Starts on", its lore, and "Leave out of this story" as ticks on
  the world's cast, lore and events.
- Check: each field survives a save and a reload; an old campaign opens and saves unchanged.
- Needs: S-2, narrative_engine S-2 and S-3
- Ticket: #10
- Done 2026-12-28: `tests/test_people_ne.py` → 16 passed; whole suite → 522 passed, 1 skipped; in a browser each field came back after a save and a reload.

### [x] S-4: timelines are edited and followed
- Files: `appcode/ui/timeline.py` (new), `appcode/ui/worlds.py`, `appcode/ui/people.py`, `appcode/ui/campaign.py`,
  `appcode/bff/campaigns.py`, `services/ne_client.py`, `tests/test_timeline.py` (new).
- Values: an editor row has name, date, optional end, what happens, who knows beforehand, who knows after, and what it
  depends on. A playthrough shows its day in the header, can set it in the scene form, and has a Timeline tab: what
  has happened, what the character knows is coming, and, on an event whose day has passed, "It went differently…" and
  "It didn't happen".
- Check: tests; in a browser, no coming event the character doesn't know of is in any answer the playthrough's page gets.
- Needs: S-3, narrative_engine S-4 and S-6
- Ticket: #11
- Done 2026-12-28: `tests/test_timeline.py` → 9 passed; whole suite → 531 passed, 1 skipped; in a browser on a real narrative_engine, a coming event the character doesn't know of was in none of the 7 answers the playthrough's page got, and appeared once its day had passed; a timeline of 200 events opened in 0.03 s.

### [x] S-5: a playthrough can be moved
- Files: `appcode/ui/campaign.py`, `appcode/bff/campaigns.py`, `services/ne_client.py`, `tests/test_campaigns_ne.py`.
- Values: "Move to another world…" shows the dry run first: what would be missing, by name.
- Check: a test for each answer of the dry run; Cancel writes nothing.
- Needs: S-2, narrative_engine S-8
- Ticket: #12
- Done 2026-12-28: `tests/test_move.py` → 6 passed; whole suite → 537 passed, 1 skipped; in a browser on a real narrative_engine, Cancel left the playthrough where it was, a bad day kept "Move it" off, and a move went through.

### [x] S-6: live on the workstation
- **Changes a running service: ask first**, together with narrative_engine S-9. S-1 may go live before
  the rest, if the owner likes it. Undo: the tagged rollback image.
- Check: the suite passes; after the restart the owner's worlds and campaigns open.
- Needs: S-1 to S-5
- Ticket: #13
- Done 2026-12-28: merged as #17 (a861743) and live; suite 537 passed; every world, campaign and playthrough is answered by narrative_engine and the sign-in page loads. Rollback image: rollback-pre-world-eras.

## Likely failures

1. A message still says "campaign" for a run → `tests/test_words.py` can't tell which is meant, so S-1's look at every
   screen covers it.
2. narrative_engine is older than the page → the new controls are hidden when its answers lack the fields (S-2).
3. A world with a long timeline is slow to edit → S-4 is tried with 200 events.

## Not doing

- Renaming addresses, BFF methods or files (D-2).
- MythWarden's screens (narrative_engine's plan, Q-1).

## Decided while building

- **D-5: A chat started from a preset is a "one-off scene",** not a campaign: it has no world or story to replay. On a
  character's card the field called scenario is "Situation". Cost if wrong: two labels. (S-1)
- **D-6: What narrative_engine says is put in these words where Whimsy reads it** (`ne_client.screen_words`), since its
  refusals say "scenario" and "campaign". Only lower-case words change, so a title keeps its own. (S-1)
- **D-7: A campaign is still written in Presets.** "New campaign" on the Campaigns page opens that editor with a world
  already picked. Moving campaigns out of Presets would be a change of its own. (S-1)
- **D-8: Whether narrative_engine has settings is asked once per page load** (`campaign_view.has_eras`), as for the
  storyteller, and without them the controls aren't shown. (S-2)
- **D-9: "Replace here" copies the setting's entry with its id,** so who knows it still counts. A setting's own cast, if a
  world with one is made a setting, is kept but not shown: people belong to an era. (S-2)
- **D-10: Create's AI reads a world with its setting in it** (`catalog.world_whole`), so a story it writes fits both. (S-2)
- **D-11: Someone in the story can't also be left out of it:** ticking one unticks the other, and the save drops them from
  the list. (S-3)
- **D-12: Only the open event has a form.** The rest are one line each, so a timeline of 200 opens at once. (S-4)
- **D-13: The Timeline tab shows only in a world with dates,** and asks narrative_engine for the player's view alone: what
  has happened and what the character was told of (its D-29). "As it was written" takes a mark back. (S-4)
- **D-14: The scene form sends its day only when it was changed,** so "the next morning" typed as the time still moves the
  day by itself. (S-4)
- **D-15: The names of what would be lost in a move are behind a click,** since they can be secrets that only other
  characters know. How many there are is always shown. (S-5)
- **D-16: "Move it" works only on the answer that was shown.** Another choice is looked at first, and a turn that came
  meanwhile makes narrative_engine refuse it, so it is looked at again. (S-5)
