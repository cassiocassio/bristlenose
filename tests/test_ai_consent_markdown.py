"""The AI disclosure's Agent Access text is parsed as Markdown, so emphasis comes in pairs.

The Mac app parses that one string as Markdown (``AIConsentView.footnote``), so an unmatched
asterisk in a translation would show as a literal "*". The English copy has carried no emphasis
since the shorter footnote of 1 Dec 2026 (244c44442); a language may still add a pair of its own,
but never half of one. Nothing else checks this: ``scripts/check-locales.py`` does not compare
Markdown markers.

``test_english_carries_the_emphasis`` (which pinned ``*are*``) was retired then: it pinned the old
copy, and the owner's copy is the spec.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

LOCALES = Path(__file__).resolve().parents[1] / "bristlenose" / "locales"
LOCALE_FILES = sorted(LOCALES.glob("*/desktop.json"))


def _agent_access(path: Path) -> str | None:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("aiConsent", {}).get("agentAccess")


@pytest.mark.parametrize("path", LOCALE_FILES, ids=lambda p: p.parent.name)
def test_agent_access_emphasis_is_balanced(path: Path) -> None:
    text = _agent_access(path)
    if text is None:  # a thin override fork (zh-Hant-HK) carries only real overrides
        return
    assert "**" not in text, "bold is not used here; one pair of single asterisks at most"
    assert text.count("*") in (0, 2), f"{path.parent.name}: {text.count('*')} asterisks"
