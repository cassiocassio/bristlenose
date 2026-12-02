"""A report is named after its project, in whatever script the project is named.

Before 2 Dec 2026 the report's slug kept only ASCII, so every study named in
Japanese, Russian, Hebrew or emoji wrote ``bristlenose--report.html`` (one name
for all of them in Downloads), and Danish names lost their letters
(``Ærø/Øresund`` → ``rresund``). ``project_slug`` keeps letters in any script.
"""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest

from bristlenose.models import (
    EmotionalTone,
    ExtractedQuote,
    QuoteIntent,
    QuoteType,
    ScreenCluster,
)
from bristlenose.output_paths import OutputPaths
from bristlenose.pipeline import remove_superseded_reports
from bristlenose.stages.s12_render import render_html
from bristlenose.utils.text import project_slug, slugify

# One row per behaviour, not per script.
_CASES = [
    # Names that slugged before slug the same: no existing report is renamed.
    ("Rock Climbing", "rock-climbing"),
    ("My Project (2026)", "my-project-2026"),
    ("café", "cafe"),
    ("Client: Acme / Phase 1", "client-acme-phase-1"),
    # Compatibility characters decompose to capitals, lowered as slugify() does.
    ("Acme™ Study", "acmetm-study"),
    # A script with no ASCII form keeps its letters.
    ("日本語の調査", "日本語の調査"),
    # Vowel signs are combining marks, and the word is wrong without them.
    ("हिन्दी अध्ययन", "हिन्दी-अध्ययन"),
    # NFKD splits a Hangul syllable into jamo; the slug keeps the syllable.
    ("한국어 조사", "한국어-조사"),
    # Letters slugify() threw away are kept, not folded.
    ("Ærø/Øresund: fase 1", "ærøøresund-fase-1"),
    # Lowered as a word, so the last sigma is final.
    ("ΟΔΟΣ", "οδος"),
    ("Москва café", "москва-cafe"),
    # Emoji and the joiners between them go; the words stay.
    ("👩‍👩‍👧 family", "family"),
    # The variation selector after a dropped emoji does not stick to a letter.
    ("日本🏳\ufe0f", "日本"),
    # Nor does an accent: a mark belongs to the character just before it.
    ("日本🏠\u0301", "日本"),
    # Characters drawn as nothing (a variation selector after a kept letter, the
    # Hangul filler) would make a name that looks like another and is not.
    ("日\ufe0e本\u3164조사", "日本조사"),
]


@pytest.mark.parametrize(("name", "expected"), _CASES)
def test_project_slug(name: str, expected: str) -> None:
    assert project_slug(name) == expected


def test_a_name_that_slugged_before_slugs_the_same() -> None:
    for name, _ in _CASES[:5]:
        assert project_slug(name) == slugify(name)


def test_a_name_with_no_letters_gets_a_name_of_its_own() -> None:
    house, sofa = project_slug("🏠"), project_slug("🛋️")
    assert house.startswith("project-") and sofa.startswith("project-")
    assert house != sofa  # two emoji-only studies, two files


def test_one_name_in_either_normal_form_gives_one_slug() -> None:
    # Finder and an HFS+ volume hand back decomposed names; the slug must not care.
    for name in ("Ærø café", "データ調査", "🏠"):
        nfd = unicodedata.normalize("NFD", name)
        assert nfd != name or name == "🏠"
        assert project_slug(nfd) == project_slug(name)


def test_a_long_name_fits_every_platform_s_filename_limit() -> None:
    for letter in ("日", "𠀋", "a"):  # 3-byte, 4-byte (2 UTF-16 units), ASCII
        name = OutputPaths(Path("/x"), letter * 200).html_report.name
        assert len(name.encode("utf-8")) <= 143, name  # eCryptfs, the tightest
        assert len(name.encode("utf-16-le")) // 2 <= 255, name  # Windows


def test_the_report_is_named_in_the_project_s_own_script() -> None:
    paths = OutputPaths(Path("/x"), "日本語の調査")
    assert paths.html_report.name == "bristlenose-日本語の調査-report.html"
    assert paths.md_report.name == "bristlenose-日本語の調査-report.md"


# --- Superseded reports --------------------------------------------------------


def _touch(path: Path, text: str = "x") -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_the_empty_slug_report_of_an_old_run_is_removed(tmp_path: Path) -> None:
    stale = _touch(tmp_path / "bristlenose--report.html")
    stale_md = _touch(tmp_path / "bristlenose--report.md")
    report = _touch(tmp_path / "bristlenose-日本語の調査-report.html")
    removed = remove_superseded_reports(tmp_path, report)
    assert set(removed) == {stale, stale_md}
    assert report.exists()


def test_the_pair_just_written_and_other_files_stay(tmp_path: Path) -> None:
    report = _touch(tmp_path / "bristlenose-study-report.html")
    md = _touch(tmp_path / "bristlenose-study-report.md")
    notes = _touch(tmp_path / "bristlenose-notes.html")
    assert remove_superseded_reports(tmp_path, report) == []
    assert report.exists() and md.exists() and notes.exists()


def test_a_report_reached_by_another_name_is_not_removed(tmp_path: Path) -> None:
    # The report just written can sit under a name that is not the one asked
    # for: a case-insensitive volume keeps an old file's spelling, HFS+ returns
    # names decomposed. A symlink gives the same shape on any POSIX volume: the
    # name asked for points at a file whose own name is another.
    real = _touch(tmp_path / "bristlenose-an-older-name-report.html", "new")
    report = tmp_path / "bristlenose-οδος-report.html"
    try:
        report.symlink_to(real.name)
    except OSError:
        pytest.skip("this volume or account cannot make symlinks (Windows)")
    remove_superseded_reports(tmp_path, report)
    assert real.exists() and report.read_text(encoding="utf-8") == "new"


def test_a_stat_error_keeps_the_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A transient error (an SMB share) must fail toward keeping the file.
    stale = _touch(tmp_path / "bristlenose-old-report.html")
    report = _touch(tmp_path / "bristlenose-new-report.html")

    def _flaky(self: Path, other: object) -> bool:
        raise PermissionError("stat refused")

    monkeypatch.setattr(Path, "samefile", _flaky)
    assert remove_superseded_reports(tmp_path, report) == []
    assert stale.exists() and report.exists()


def test_a_rename_by_case_alone_keeps_the_new_report(tmp_path: Path) -> None:
    old = _touch(tmp_path / "bristlenose-οδοσ-report.html", "old")
    case_insensitive = (tmp_path / "bristlenose-ΟΔΟΣ-report.html").exists()
    report = _touch(tmp_path / "bristlenose-οδος-report.html", "new")
    remove_superseded_reports(tmp_path, report)
    assert report.read_text(encoding="utf-8") == "new"
    if not case_insensitive:
        assert not old.exists()


def _quote() -> ExtractedQuote:
    return ExtractedQuote(
        participant_id="p1",
        session_id="s1",
        start_timecode=10.0,
        end_timecode=20.0,
        text="Test quote text",
        topic_label="Topic",
        quote_type=QuoteType.SCREEN_SPECIFIC,
        intent=QuoteIntent.NARRATION,
        emotion=EmotionalTone.NEUTRAL,
    )


def test_a_render_after_the_fix_leaves_one_report(tmp_path: Path) -> None:
    _touch(tmp_path / "bristlenose--report.html", "from before the fix")
    report = render_html(
        screen_clusters=[
            ScreenCluster(
                screen_label="Homepage", description="Landing page",
                display_order=1, quotes=[_quote()],
            ),
        ],
        theme_groups=[],
        sessions=[],
        project_name="日本語の調査",
        output_dir=tmp_path,
    )
    remove_superseded_reports(tmp_path, report)
    reports = sorted(p.name for p in tmp_path.glob("bristlenose-*-report.html"))
    assert reports == ["bristlenose-日本語の調査-report.html"]
