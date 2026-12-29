"""The content ratings a card or a campaign can have, as the page words them. narrative_engine keeps to them
(its campaign/ratings.py). They are for adults only: nothing here changes what is never written about under-18s."""
from __future__ import annotations

RATINGS = [("", "Unrestricted"), ("g", "G: hugs and holding hands"), ("pg", "PG: a kiss"),
           ("pg13", "PG-13: passionate kissing, then the scene cuts away"), ("r", "R: sex implied, never explicit")]
HINT = ("The most that happens between adults, however close they get. With several, the strictest counts. "
        "For anyone under 18, nothing romantic or sexual is written, whatever this says.")
