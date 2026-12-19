# Prompt cache reuse

> **History.** The in-repo code this describes was removed in WHIMSY_SERVICES_PLAN.md S-12 (2026-12-15);
> narrative_engine, ported from it, does this now. Kept as the record of what was decided and measured.

Status: approved 2026-12-03

Hermione's turns (the core AI) wait about 33 s before the first word, because KoboldCPP reads her whole
~10K-token prompt again every turn. After this work it should read only what's new since her last turn
(about 2K tokens, ~7 s). The narrator's turns already reuse most of their prompt, but they're
kept fully only if the saved cache survives the calls made between turns.

## Today

Measured 2026-12-03 on The First Legacy. The prompts for turns seq 1137–1170 were rebuilt from the
campaign's checkpoints by a scratch script, which reads the files and calls no model. S-1 adds it to the
repo as `scripts/prompt_reuse.py`.

- **The layout:** `CAMPAIGN_PROMPT_ORDER=stable_first` is the default and is live (`services/campaign_prompt.py:59`).
  - The first system message holds what changes only at a memory fold: rules, the card, the player, the story so far.
  - Then come the turns.
  - Then a second system message with what changes every turn: the scene, lore, recalled turns.
  - Last comes the tail.
- **Narrator (`compile_turn`):** consecutive prompts share 74–82% of their text. The rest is the new turn,
  plus the scene, lore and recall, which sit after the turns on purpose. This is fine.
- **Core AI (`compile_core`):** consecutive prompts share only 6–9%. They differ at character ~2,860, in
  the first system message: `_core_self` puts the tie toward the player there, and that tie includes
  the turn's passing feeling, "With Rowan Halden: has met Rowan Halden; just now: vulnerable, seen,
  grateful". `campaign_state.apply` (`services/campaign_state.py:381`) rewrites `edge.note` every turn, so
  everything after it is read again.
  - The test `tests/test_core_ai.py:102` checks reuse, but never changes the feeling between the two prompts.
- **KoboldCPP (`koboldcpp-local`):**
  - It has an 8-bit KV cache.
  - `--smartcache` keeps 5 snapshots in RAM.
  - It processes prompts at about 290 tokens/s.
  - In the last 2 h, 59 requests found no saved cache to start from and 11 did. Each turn also makes side calls: extraction, where/when, the memory job and relation fills. Each of those takes a snapshot slot.
  - When a narrator turn and a Hermione turn alternate, the two prompts share nothing, so each needs a slot of its own to survive.
- **Memory:** the machine has 125 GB, 74 GB of it available. On this box the GPU and system RAM share one pool.
  A snapshot of a 10K-token prompt is about 0.85 GB.

This work touches `compile_core` (only the stable_first layout) and KoboldCPP's settings. It must not change
what the model is told, only where in the prompt it is told it. `classic` stays as it is.

## Decisions

- **D-1: The feeling moves out of the first system message.** The player-tie line in `_core_self` keeps
  "has met" and "relationship: …". "just now: …" goes to the "=== {NAME} NOW ===" block after the turns,
  as `With {user} just now: {note}`. Why: this is the only per-turn change before the turns. Cost if wrong:
  the feeling sits further from the card. It's still in the prompt, and it's closer to the reply. (Claude)
- **D-2: The relation and "Remembers about" stay in the first message.** They change only when memories
  change, at a fold or a relation fill, and a fold already rewrites the story so far there. Cost if wrong:
  one more full read after each fold or relation fill. (Claude)
- **D-3: The rule is tested, not just this case.** A test applies a turn's extraction changes (feelings,
  presence, place, date) and checks that the first system message is identical before and after, for
  both the narrator and the core AI. Why: the next line someone adds to a card block would bring the
  problem back unnoticed. (Claude)
- **D-4: 10 smartcache slots instead of 5, as the AMD default in KoboldCPP's `start.sh`** (JotunheimPress/
  ai_ecosystem, `ai-stack/koboldcpp/start.sh`; the stack's `koboldcpp/` folder links to it). Why 10: a
  narrator snapshot and a Hermione snapshot, plus ~4 side calls a turn, need more than 5 slots to survive.
  Why the default and not a setting: `model.env` isn't read for `KOBOLDCPP_SMARTCACHE`, and stack-ui
  drops every key but the context when it switches models (`stack-ui/appcode/services/inventory.py:528`).
  `KOBOLDCPP_SMARTCACHE` in the environment still wins. Only AMD gets it, because that box's memory is
  unified and large. Cost: up to ~8.5 GB of RAM, from the 74 GB free. Restarting KoboldCPP is a live
  change, so I'll ask when it's reached. (Claude)
- **D-5: The narrator's layout stays as it is.** 82% shared is the most this layout allows. Moving the
  scene and lore further back would change what the narrator reads last before writing. (Claude)

## Open questions

None.

## Steps

### [x] S-1: The core AI's prompt survives a turn's changes
- Files: `services/campaign_prompt.py` (`_core_self`, `_ties` or `_tie_bits`), `scripts/prompt_reuse.py`
  (new: for the last N turns of a campaign, the shared prefix between consecutive prompts; it only
  reads files), `tests/test_core_ai.py`,
  `tests/test_campaign_prompt.py`, `CLAUDE.md` (the `CAMPAIGN_PROMPT_ORDER` row: the rule)
- Interfaces: none change; `_ties(member, scene, shown)` may gain a flag to leave out the feeling.
- Values:
  - Stable line: `With {user}: has met {user}; relationship: {relation}`.
  - Moving line, in "=== {NAME} NOW ===": `With {user} just now: {note}`.
  - `classic` keeps today's combined line.
- Check:
  - New tests: for `compile_turn` and `compile_core`, `messages[0]` is identical after
    `campaign_state.apply` writes a new feeling, presence, place and date. The core AI's feeling is still in the prompt.
  - `.venv/bin/python -m pytest -q tests/` all pass.
  - `scripts/prompt_reuse.py` on The First Legacy shows core→core shared ≥ 70% (6–9% today).
- Needs: nothing
- Ticket: El-Iguana/companion#152
- Done 2026-12-03: pytest tests/ → 922 passed, 1 skipped (the new test fails on the old code);
  `scripts/prompt_reuse.py` on The First Legacy: core→core 88–92% shared (12% at a memory fold), was 6–9%.

### [ ] S-2: Ten cache slots in KoboldCPP (restart: ask first)
- Files: `ai-stack/koboldcpp/start.sh` and `ai-stack/koboldcpp/CLAUDE.md` (the settings table), in
  JotunheimPress/ai_ecosystem. It's a separate PR there. The repo is public, so no campaign names go in it.
- Values:
  - Unset, or `on`, on AMD: `--smartcache 10`.
  - Elsewhere: `--smartcache` as today.
  - `0` and a number work as today.
- Check:
  - `bash -n start.sh`, plus the repo's own tests.
  - After merging, KoboldCPP is restarted (your OK, with the GPU idle: you may be playing).
  - `podman inspect koboldcpp-local` shows `--smartcache 10`.
  - `free -g` shows over 50 GB available with the model loaded.
- Undo: `KOBOLDCPP_SMARTCACHE=5` in the environment, or revert the PR, then restart KoboldCPP.
- Needs: your OK at the time
- Ticket: El-Iguana/companion#153

### [ ] S-3: Measured in play
- After S-1 is merged and Whimsy rebuilt, and S-2 is done, you play about 6 turns, mixing Hermione's and narrated ones.
- Check: in the KoboldCPP log for that stretch:
  - Hermione's turns show "SmartCache Match" (or no reprocess at all), with Process ≤ 10 s each, against ~30 s today.
  - Narrated turns do the same at ≤ 10 s.
- Needs: S-1, S-2
- Ticket: El-Iguana/companion#154

## Likely failures

1. **The new default only applies at KoboldCPP's next start.** Until the restart, the old 5 slots stay. →
   S-2 checks the running command line, not just the file. → S-2.
2. **Side calls still push the turn's snapshot out**, even with 10 slots (more calls on a fold turn). →
   Read the log in S-3. If matches still fail, count the calls per turn before adding more slots. → S-3.
3. **KoboldCPP's match needs most of the prompt to be shared.** The match at 0.74 was accepted, but a
   threshold above ~0.8 would reject Hermione's long new turns. → S-3 shows the ratios it accepted. → S-3.
4. **The feeling read further from the card changes how Hermione writes.** → Read her next turns in S-3,
   and compare her tone with the turns before. → S-3.
5. **Memory gets tight** while ComfyUI also holds models. → `free -g` in S-2. With under 50 GB
   available, use 8 slots. → S-2.

## Not doing

- Moving the narrator's scene and lore (D-5).
- Avoiding the full read after a memory fold: the story so far changes then. That's one turn in 24.
- `--quantkv 2` or f16: they change memory, not speed.
- Making the side calls share a prefix with the turn's prompt.

## Decided while building

- **D-6: The feeling line leads the NOW block,** as `With {user} just now: …`, above the ties to others in view.
  Why: it's the tie the reply most depends on. Cost if wrong: none to reuse, since the whole block is after the turns. (Claude)
