# Memory system — how it works today

> **History.** The in-repo code this describes was removed in WHIMSY_SERVICES_PLAN.md S-12 (2026-12-15);
> narrative_engine, ported from it, does this now. Kept as the record of what was decided and measured.

What the app actually remembers, where it lives, and why each piece is shaped the way it is.
This describes the **shipped** system; `MEMORY_PLAN.md` is the design/decision log (phases 1-6),
and `PROMPT_BUDGET.md` covers the one gap this system does not close.

Code: `services/memory.py` and the shared parts in Muninn
(`../muninn`: `muninn.fold`, `muninn.recall`, `muninn.facts`, `muninn.embeddings`), assembled in
`services/prompt_builder.build_messages()`, wired in `main.py` (`chat()` + `/api/memories` +
`/api/sessions/{id}/sweep`).

## One pipeline

Until 2026-11-07 there were two, picked by `card.chat_mode`: this one for roleplay, and an
assistant pipeline (`services/assistant_memory.py`, `AssistantMemory`: directives, facts and task
notes). Assistant mode moved to **companion-assistant** with voice, the 3D avatar and the desktop
shell, and its memory went with it, including its eval. Here every card is a roleplay card. Old
`data/u/<uid>/assistant/` files are left on disk, unread.

## Companion memory — the layers

| Layer | Scope | Storage | Injected as |
|---|---|---|---|
| Verbatim turns | session | `session.messages[last_summarized_index:]` | the history itself |
| Pinned facts | session | `MemoryState.pinned` | `Important facts:` |
| Rolling summary | session | `MemoryState.summary` | `Story so far (already happened — never retell it…):` — past-tense notes ending in a `Where things stand:` line |
| Long-term memory | character x persona | `data/u/<uid>/memories/{cid}__{pid}.json` | `What {{char}} remembers about {{user}}…` |
| Semantic recall | character x persona | `data/u/<uid>/memories/{cid}__{pid}.vec.db` (SQLite) | `Things from earlier that may be relevant:` |

Order inside the system block: pinned facts -> `longterm_note` (long-term + recall, joined) ->
`Story so far` -> history -> `post_history_instructions` -> ONE trailing note:
another-take quote + your direction + boundary note + `focus_note` or `roleplay_turn_note` (quotes
the latest user message, or picks up after a narration or Continue; always last).

## Per-session rolling summary — `summarize()`

Once `summarize_after` (24, tunable in the settings modal) un-summarized turns accumulate, everything
older than `keep_recent` (12) is folded into `memory.summary`. `keep_recent` is clamped below
`summarize_after` so a fold always covers at least one turn.

**The summary rolls** (`muninn.rolling`, 2026-11-17, as campaigns have since #96): each pass
appends past-tense notes for its new turns only (the notes so far shown for context) and
replaces the one `Where things stand:` line; past `summary_max_tokens` (400, Settings → Summary
length) one more call condenses the oldest notes, the newest half left alone. It used to be
rewritten whole under that cap, so once the summary filled it each fold spent the cap re-copying
old notes and dropped the new events, and one pass that read as more story replaced everything.
Now a pass that is story-shaped, empty or the prompt echoed is refused: nothing changes and its
turns stay verbatim until the next try. Notes naming someone the chat never named are dropped.
Eval (Cydonia, `eval/companion_memory/RESULTS.md`): two folds clean 3/3 as before; one fold 5/9
at first, every failure a present-tense note ("Mira takes the warning seriously…"), vs 8/9 for
the rewrite's own prompt. Leading muninn's `APPEND_PROMPT` with the tense ("she agreed", not
"she agrees") made it 9/9. Nothing is destroyed — `session.messages` keeps the full history on disk and the
index only marks how much the summary covers. Best-effort: an exception returns without touching the
session, and never blocks the chat.

## Cross-session long-term memory — `CharacterMemory`

Per (character, persona), the same granularity and `{cid}__{pid}` file convention as `Relationship`.
Holds `facts[]` (`MemoryFact{text, origin: user|auto}`), a cumulative `summary`, and
`swept_sessions` (session_id -> message index already folded), which is what makes folding
**idempotent and re-runnable** — a single "last swept session" id could not express "this session
grew, fold the new part".

Two write triggers, both through `fold_into_longterm()`:

- **threshold** — the chat flow folds forward exactly what `summarize()` just folded out of the
  verbatim window (`upto=session.memory.last_summarized_index`), so nothing leaves the live prompt
  without being recorded durably first. **It runs after the reply** (2026-10-29): the turn saves and
  sends `done`, then `main._memory_job` does the summary + fold in the background, one job per
  session at a time. The job writes `summary`/`last_summarized_index` onto a fresh read only if
  neither moved and the folded turns are unchanged (else a later turn redoes it), and
  `_save_turn` never writes back an older summary than the one on disk;
- **idle** — `POST /api/sessions/{id}/sweep`, armed by the frontend `SWEEP_IDLE_MS` (5 min) timer, so
  a *finished* conversation gets captured instead of being cut at an arbitrary turn boundary.

A fold is **one pass per context-sized slice** of the range, not one pass overall
(`muninn.fold.drive`, `fold_budget(context_tokens)` — sized from the effective context window, `muninn.context` via `services/context.py`;
`FOLD_TRANSCRIPT_CHARS` is the 8192 default). A backlog — the first idle sweep of a long finished chat — renders a
transcript that can exceed the whole context window, and KoboldCPP truncates from the front with no
error, so the casualty would be `LONGTERM_PROMPT` itself: the fold running with none of its rules.
Successive passes keep every rule in every pass and lose nothing.

**A turn longer than one pass is folded in pieces, and committed whole (#136, Muninn 0.1.0a3).**
Every fold (the chat summary, the long-term fold, a scenario chat's scene record, the campaign
summary) runs on `muninn.fold.drive`: each turn's passes work on a copy, which is kept only after
the turn's last piece lands. A piece that is refused or fails drops the whole turn: none of it in
the summary, the facts or the story, and the mark (`last_summarized_index`, `swept_sessions`,
`summary_through`) stops before it, so the next fold starts there. The later pieces of a split turn
begin `Name (continued): ` (`label=`, the name capped at 60 characters), so the model knows who is
still talking. Per-turn work runs once a turn, on its last piece: one episode note over the whole
turn (its start and end, if it doesn't fit one prompt), and fact extraction. Index writes (facts,
evicted bullets, turns, story) happen after `drive`, from what it committed. A stopped fold logs
`[memory] … stopped at turn N of M (why)`: `drive` catches every exception, so a bug would otherwise
stop each fold quietly.

**Extraction prompts are budgeted like the fold.** Auto-fact extraction reads a turn in passes that
fit the window, less the Known-facts list it quotes (`_known_block`: up to 40 × 200 characters,
which `FOLD_RESERVE_TOKENS` doesn't cover), and at least `EXTRACT_MIN_CHARS`. The facts a turn
yields are stored after its last pass, so Known stays the size the passes were cut for. A campaign
member's notes call reads one stretch of events as a rule, in pieces only when a single event is
longer than the notes budget.

The fold prompt (`LONGTERM_PROMPT`) is tuned against the 9B fine-tune and every rule in it is a
failure that was observed: terse bullets (`LONGTERM_MAX_BULLETS` = 10) because "a few paragraphs"
produced florid essays; "a four-bullet memory is a good memory" because a bare cap got padded with
invented traits; an explicit carve-out because the model recorded its own replies as memories; and a
REPLACE rule because folding a cancellation kept both "plans to sail next month" and "trip is off".
Retune the prompt rather than lowering the budget — truncating mid-sentence is worse than generating
short.

### Consolidation (setting, on by default)

`AppSettings.longterm_consolidate` (Settings → Memory → "Consolidate long-term memory") swaps
the rewrite for `muninn.consolidate`: a fold asks only for **new** bullets
(`LONGTERM_NEW_PROMPT`) and appends them, deduped in code; existing text is never regenerated.
The idle sweep then runs `review_longterm()` once per state of the memory
(`CharacterMemory.reviewed_summary`): the model names, by number, bullets a later one made untrue
or that repeat another, and code deletes exactly those (never more than half the list in one
pass). Past `LONGTERM_KEEP_BULLETS` (16) the oldest bullets go into the recall index as
`kind="memory"`.

**On by default since 2026-11-05.** The first version missed more than the rewrite (missed 10
vs 6 of 33): asked for "only new bullets" next to the stored memory, the model often answered
NONE for chats full of plain durable facts, and append-only made junk lines permanent (reasoning
written as bullets, a stray `</assinking>`, an invented dialogue). Three changes fixed it:

- The fold no longer sees the stored memory; it lists what the conversation says, and repeats
  are dropped in code (`consolidate.append`).
- `consolidate.notes()` filters lines that aren't notes: tags, dialogue, commentary about the
  list, overlong reasoning.
- The review may reason first but must end with one `DELETE: …` line; only the last such line
  is read, so numbers named in the reasoning (the note to keep) aren't deleted.

Eval (Cydonia-24B, 33 runs), consolidation vs the rewrite's last run: clean 16 vs 9, forbidden
11 vs 20, format 6 vs 13, missed 5 vs 6; erosion 2/3, cancellation 1/3. The rewrite is still
there: the setting off restores it.

Injection (`longterm_block()`) is capped at `LONGTERM_BUDGET_CHARS` (2400, header counted): the
cumulative history is cut to its share (`LONGTERM_SUMMARY_SHARE`, 0.6) by dropping whole lines
**oldest first** (only a single over-long line is truncated), and facts drop
**oldest-first**, so an oversized entry costs only itself instead of silently dropping everything
after it. Facts are hard-capped at `LONGTERM_MAX_FACTS` (40) on write.

**Scenario sessions are excluded** from both injection and sweeping, exactly like `rel` in `chat()` —
a scenario is a deliberate alternate premise, and the main timeline's remembered history would
contradict the state the preset just seeded.

## Semantic recall

`muninn.embeddings` (index and gate: `muninn.recall`): int8 BGE-small-en-v1.5, ONNX, CPU, baked at `/app/models/embed` (33 MB),
running on onnxruntime — **zero VRAM**, so the GPU
stays entirely for KoboldCPP. CLS pooling (not mean — BGE pools CLS), L2-normalized so a
dot product *is* cosine, and BGE's query prefix applied to queries only. int8 was picked over fp32
(127 MB) by measurement: both scored 5/5 top-1 on the same probe, cosines within 0.02. 143 ms cold
load, ~2 ms per warm query — cheap enough to run on every turn, and the search is offloaded with
`asyncio.to_thread` because onnxruntime is sync and would otherwise block the event loop, stalling
every other session's stream for the duration.

The index is written inside `fold_into_longterm()` so the two triggers cannot drift apart on what got
indexed; facts are re-indexed wholesale on `PUT /api/memories` (replace-by-kind, since facts are
editable and deletable). Capped at `RECALL_MAX_VECTORS` (2000), evicting oldest **turns** first —
curated facts are never pushed out by conversation volume.

**Storage (2026-11-19).** Every index is a SQLite file (`.vec.db`, muninn.recall's `.db` store):
a row per entry, so a write adds rows in one transaction instead of rewriting the file, and
writers can't lose each other's entries. Muninn also keeps an FTS5 keyword index of the same
text (`index_keyword_search`), not used by any prompt yet: it is the keyword half of
MEMORY_CORE_PLAN item 9. An index from before is a `.vec.npz`; the first open imports it
and removes it. The search is unchanged: numpy over all vectors, under a millisecond at this
size. **One fold per pairing at a time** (`main._pair_lock`): two chats with the same character
and persona used to fold from the same copy, and the second one's summary was dropped while
its turns were marked folded.

**User turns only.** Her replies restate the user wrapped in personality: indexing them duplicated the
signal and dragged the median similarity up, which is exactly what the gate is measured against. On a
live index, with her turns in, 2 of 6 deliberately irrelevant queries slipped through; with user turns
only, 0 of 6 did, and all 5 relevant queries still retrieved the right turn.

**The relevance gate** is a margin, not a floor. BGE's absolute cosines are not calibrated — "hello"
scored 0.541 while the genuinely relevant "what can't I eat?" scored 0.523, so any fixed floor either
lets greetings through or drops real hits. What separates them is the gap between the best hit and the
median: relevant queries scored >= 0.114 above median, irrelevant ones <= 0.094, hence
`RECALL_MIN_MARGIN` = 0.10, with `RECALL_MIN_SCORE` (0.45) kept only as a loose sanity check plus a
3-word minimum query. Calibrated on 8 documents and 13 queries — a heuristic, not a validated
threshold.

Retrieval **shares** `LONGTERM_BUDGET_CHARS` with the long-term block rather than adding to it, and
drops any snippet whose text already appears in that block. Tunable via `recall_enabled` /
`recall_top_k`.

## Story memory (setting, on by default)

The recall index holds {{user}}'s own turns only, on purpose (above). In a roleplay the
story itself — places, side characters, objects, what happened — is in her replies and
the narrator's beats, so recall never saw it. `AppSettings.story_memory` (Settings →
Memory → "Remember the story") adds a **second index per scope**, `.story.vec.db`, with
its own relevance gate, so story text can't loosen the gate the turn index was
calibrated on. Code: `services/memory.py`, "Story memory".

- **Episodes**: one short past-tense note per fold pass ("what happened in this
  stretch"), from one extra model call (`EPISODE_PROMPT`, ≤160 tokens), stored with a
  date header (`Earlier (Nov 6): …`). Enforced in code because the prompt alone did not
  hold on Rocinante: the instruction is restated after the transcript (before that it
  carried on the scene as her), there is **no NONE escape** (offered one, it answered
  NONE for 3 of 4 real passes), lines that are story rather than a note (speaker
  label, quotes, `*action*`) are dropped, a summary wrapped whole in italics is unwrapped
  when it opens with a name, headings and unfinished sentences are dropped.
- **World lines**: no model call. Every narrator beat, and each sentence of her replies
  that names someone or something other than the two of them (`world_lines`; a
  capitalised word that isn't the sentence's first word, a pronoun — contractions
  included — or one of their names). At most 12 per pass.
- **Where**: pairing scope inside `fold_into_longterm` (`story_path`), so the threshold
  and idle triggers and their swept marks cover it exactly as they cover the turns;
  entries are collected per pass and written once the passes land, so a fold a reply
  interrupts can't index the same pass twice. **Scenario chats** — no pairing memory, by
  design — get the same two indexes scoped to the chat
  (`memories/scene-{session}.vec.db` + `.story.vec.db`), written by
  `record_scene` from the turns the rolling summary just folded, only once that fold is
  stored. Deleting, clearing, or truncating a scenario chat below its summary deletes them.
- **Recall**: up to `STORY_TOP_K` (2) story hits per turn, after the turn hits, in the
  same block and budget (scenario chats: `SCENE_RECALL_CHARS`, 900). A story index is
  not searched below `STORY_MIN_ENTRIES` (8) — the median gate is noise that small — and
  hits must clear `STORY_MIN_SCORE` (0.55) as well as muninn's gate.
- **Capped** at `STORY_MAX_ENTRIES` (800) per scope, oldest world lines first, then
  oldest episodes (muninn's index only evicts `turn`, which a story index has none of).
- **Measured** (2026-11-06, Rocinante-12B + BGE, three Mira/Jonah fixtures replayed as one
  chat, 3 runs): episodes 14/15 passes clean; irrelevant questions (greeting, joke,
  favourite colour) recalled nothing 9/9; relevant ones found the right memory 8/12
  (Corso 3/3, Gull Rock 3/3, the Kestrel 2/3, "remember the fortune teller?" 0/3). One
  probe, not an eval: the 0.55 floor is a starting value.

## Auto-fact extraction

After each fold, durable facts are pulled out of the same transcript and stored with `origin="auto"`,
so the stable atoms survive the summary being rewritten wholesale on every fold.

Deliberately reluctant, because a wrong auto-fact outlives the summary that produced it: at most
`auto_facts_max_new` (default 3, 1-10) per fold, temperature 0.2, "NONE is a good answer" in the
prompt, and it only ever **adds** — user-written facts are never edited or deleted.

Transient-vs-durable was the hard part. The first prompt extracted "Nadia is visiting at the end of
summer" out of a sentence that also carried the durable "Nadia is a paramedic in Leeds"; the sharpened
rule (a date, a season, or words like next/soon/visiting/coming means NOT durable, even in the same
sentence as a durable fact) scored 4/4 on the probe set.

Dedupe is in **code**, not the prompt (`_dedupe_facts`). Told to skip known facts, the model re-emitted
two of them verbatim. Cosine against existing facts (`AUTO_FACT_DEDUPE_SIM` = 0.86) catches that and
the rewordings a string match misses ("owns a dog named Biscuit" vs "has a dog called Biscuit"), and
falls back to normalized string equality when the embedder is unavailable. Over the 40-fact cap, the
oldest **auto** facts are evicted first — a curated fact is never pushed out by one the app invented.

## Failure posture

Every layer degrades to nothing. No baked embedding model, an onnxruntime failure,
a corrupt or torn index, a summarizer exception, an unreadable store — all yield no block and leave
the chat turn untouched. Nothing in the memory path is allowed to raise into the hot path or fail a
reply.

## API and UI

```
GET/PUT /api/memories?character_id=&persona_id=   companion store; facts round-trip BY ID, so editing
                                                  through the modal can't relabel an auto fact as user
POST /api/sessions/{id}/sweep                     idle trigger; idempotent
GET/PUT /api/settings                             summarize_after · keep_recent · summary_max_tokens ·
                                                  recall_enabled · recall_top_k ·
                                                  auto_facts_enabled · auto_facts_max_new
```

The Memory modal has two tabs (This chat / Long-term). Long-term facts carry an `AUTO` badge and are
individually editable and deletable — the review surface auto-extraction was gated on. The long-term
tab is hidden for character-less and scenario sessions.

## Known gaps

- Long-term `facts` never expire; they stay until the user removes them. Whether they should decay is
  still open.
- **The prompt is budgeted by dropping old turns only.** Everything here has to fit the context
  window (Settings → Context window, capped at the backend's real limit) alongside the card, persona
  and relationship blocks. Since 2026-10-30 `build_messages` drops the oldest verbatim turns to fit,
  so history overflow no longer deletes the memory blocks. A *system block* too big on its own still
  overflows and still loses its front — the eviction order for that is in `PROMPT_BUDGET.md`, not built.
- With the fold prompt tightened, a 7-topic conversation still fits inside the 10-bullet summary, so
  recall added nothing at that size. Its value is in pairings that accumulate well past the bullet cap
  (verified by emptying the summary and confirming a fresh session could still answer three specifics
  from the index alone).
