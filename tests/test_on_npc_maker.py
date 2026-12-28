"""Everything that touches characters works on a project moved to npc_maker (NPC_MAKER_PLAN.md S-7).

There narrative_engine refuses a character write without an owner's or editor's token for the project: 401
without one, 403 for another project or role (its plan's D-14). The fake narrative_engine copies that rule with
WHIMSY_TEST_NE_NEEDS_TOKEN=1 (tests/conftest.py, FakeNE.needs_token). This file runs the suites that write
characters under it, in a fresh process each:

- with the rule: they pass, so every write they make carries the player's project token;
- with the rule and no token sent (WHIMSY_TEST_DROP_TOKEN=1): they fail, so the rule is really in force.

The flows (`SUITES`): the Studio's save and delete, card import and export, the library file out and in, adventure
packs (share, import, the Adventure Packs page, delete an import), seed packs, starting a campaign and a chat,
personas, Create with AI's imports, and the cast-by-world membership.

    .venv/bin/python -m pytest -q tests/test_on_npc_maker.py        # ~1 minute: two runs of the suites
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SUITES = [
    "tests/test_library_ne.py",          # Studio save, delete, duplicate; card import and export
    "tests/test_files_ne.py",            # library file, adventure and seed packs, World Info, campaign files
    "tests/test_packs.py",               # the Adventure Packs page and deleting an import
    "tests/test_pack_to_campaign.py",    # an imported pack's campaign
    "tests/test_campaigns_ne.py",        # starting and playing a campaign
    "tests/test_chats_ne.py",            # starting and playing a chat
    "tests/test_people_ne.py",           # personas and scenarios
    "tests/test_creator.py",             # Create with AI's imports
    "tests/test_creator_kinds.py",
    "tests/test_creator_story.py",       # a first story, set up step by step
    "tests/test_cast_membership.py",     # a cast member's worlds and scenarios
    "tests/test_studio_portraits.py",    # S-5
    "tests/test_creator_npc.py",         # S-6
]


def _run(**env) -> subprocess.CompletedProcess:
    full = {**os.environ, "WHIMSY_TEST_NE_NEEDS_TOKEN": "1", "WHIMSY_TEST_INNER": "1", **env}
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:warnings", "-p", "no:cacheprovider",
                           *SUITES], cwd=ROOT, env=full, capture_output=True, text=True, timeout=600)


pytestmark = pytest.mark.skipif(os.environ.get("WHIMSY_TEST_INNER") == "1", reason="already inside a run")


def test_every_character_flow_passes_when_narrative_engine_needs_the_token():
    got = _run()
    assert got.returncode == 0, got.stdout[-3000:]


def test_and_fails_when_the_token_is_dropped():
    got = _run(WHIMSY_TEST_DROP_TOKEN="1")
    assert got.returncode != 0
    assert "sign in to change characters" in got.stdout
    failed = [line for line in got.stdout.splitlines() if line.startswith(("FAILED", "ERROR"))]
    hit = {line.split("::")[0].split(" ", 1)[1] for line in failed}
    # each flow that writes characters through narrative_engine notices (Create with AI's npc_maker interviews
    # write to npc_maker, not narrative_engine, so test_creator_npc.py rightly doesn't)
    for suite in ("tests/test_library_ne.py", "tests/test_files_ne.py", "tests/test_packs.py",
                  "tests/test_pack_to_campaign.py", "tests/test_chats_ne.py", "tests/test_studio_portraits.py"):
        assert suite in hit, (suite, sorted(hit))
