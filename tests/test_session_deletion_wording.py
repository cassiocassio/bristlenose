"""Every reason a delete can be refused or fail has its sentence, and no sentence outlives its code.

The codes are declared once, in Python: ``session_deletion.REFUSE_*`` (the preview's ``refusal``
and a 409's ``detail``) and the route's ``files_not_moved`` (a 500's ``detail``). The web dialog
(``deletionFailureWords``) and the Mac sheet (``DeleteSessionWording.failure``) look the sentence
up as ``sessions.deleteSessionWhy.<code>`` and fall back to the one-line failure when it is
missing, so a new code with no sentence would quietly say less. This keeps them in step.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from bristlenose import session_deletion

ROOT = Path(__file__).resolve().parent.parent
ROUTE = ROOT / "bristlenose" / "server" / "routes" / "session_deletion.py"
EN = ROOT / "bristlenose" / "locales" / "en" / "common.json"


def _codes() -> set[str]:
    refusals = {
        v for k, v in vars(session_deletion).items() if k.startswith("REFUSE_") and isinstance(v, str)
    }
    # The route's own failure codes: every literal `detail=` it raises with that is not a refusal.
    route = set(re.findall(r'detail="([a-z_]+)"', ROUTE.read_text(encoding="utf-8")))
    return refusals | route


def test_every_code_has_its_sentence_and_no_sentence_is_stale() -> None:
    why = json.loads(EN.read_text(encoding="utf-8"))["sessions"]["deleteSessionWhy"]
    codes = _codes()
    assert "files_not_moved" in codes and session_deletion.REFUSE_RUNNING in codes
    assert set(why) == codes


def test_the_title_and_fallback_exist() -> None:
    sessions = json.loads(EN.read_text(encoding="utf-8"))["sessions"]
    assert "{{number}}" in sessions["deleteSessionNotDeleted"]
    assert "{{number}}" in sessions["deleteSessionFailed"]
