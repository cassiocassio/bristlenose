"""The Mac app tells the notebook whether to capitalise, by one window flag (8 Dec 2026).

Swift writes it (`WebView.reportUserScripts`) and TypeScript reads it (`autoCapitalOn()`
in `frontend/src/islands/notebook/autoCapital.ts`). A name spelt differently on one side
would leave capitals off in the app for good, with both sides' own tests still green.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SWIFT = ROOT / "desktop" / "Bristlenose" / "Bristlenose" / "WebView.swift"
TS = ROOT / "frontend" / "src" / "islands" / "notebook" / "autoCapital.ts"
FLAG = re.compile(r"__BRISTLENOSE_AUTOCAPITALI[SZ]E__")


def test_swift_writes_the_flag_the_page_reads() -> None:
    written = set(FLAG.findall(SWIFT.read_text(encoding="utf-8")))
    read = set(FLAG.findall(TS.read_text(encoding="utf-8")))
    assert written == {"__BRISTLENOSE_AUTOCAPITALISE__"}
    assert read == written


def test_the_flag_is_written_true_or_false_from_the_system_setting() -> None:
    src = SWIFT.read_text(encoding="utf-8")
    assert "capitalises: Bool = NSSpellChecker.isAutomaticCapitalizationEnabled" in src
    assert 'scripts.append("window.__BRISTLENOSE_AUTOCAPITALISE__ = \\(capitalises);")' in src
