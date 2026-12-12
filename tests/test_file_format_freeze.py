"""The file formats a build writes are frozen before it leaves, like its migrations (R14).

``scripts/build-file-corpus.py`` archives what each release's writers make of
``sessions.json``, ``study.json`` and ``people.yaml``. A TestFlight beta or a .dmg leaves
with no tag, so these pin the three things that make the freeze hold for one:
``--check-tree`` refuses a tree writing a format nothing archives, ``--ref`` archives a
commit's formats (and ``build-study-corpus.py --ref`` runs it, before its early returns),
and the digest a fixture stores is the one its files give today.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"bn_{name.replace('-', '_')}", SCRIPTS / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def corpus_mod() -> ModuleType:
    return _load("build-file-corpus")


def _fixture_dirs(corpus: Path) -> list[Path]:
    return sorted(p.parent for p in corpus.glob("*/*/fixture.json"))


def test_every_stored_digest_is_what_its_files_give(corpus_mod: ModuleType) -> None:
    """The build gates compare a stamp with the stored digests, never the files, so a
    stored digest that went stale would wave a changed format through (or refuse an
    archived one)."""
    dirs = _fixture_dirs(corpus_mod.CORPUS)
    assert dirs
    for d in dirs:
        stored = json.loads((d / "fixture.json").read_text(encoding="utf-8"))["digest"]
        assert corpus_mod._digest(d) == stored, f"{d.relative_to(ROOT)}: stale digest"


def test_a_writer_that_drops_a_clock_key_changes_the_digest(
        corpus_mod: ModuleType, tmp_path: Path) -> None:
    """A clock value is left out of the digest; the key is not (Codex, 12 Dec 2026)."""
    for name, body in (("a", {"study_id": "x", "minted_at": "2026-01-01"}),
                       ("b", {"study_id": "x", "minted_at": "2027-06-30"}),
                       ("c", {"study_id": "x"})):
        (tmp_path / name).mkdir()
        (tmp_path / name / "study.json").write_text(json.dumps(body), encoding="utf-8")
    a, b, c = (corpus_mod._digest(tmp_path / n) for n in "abc")
    assert a == b
    assert a != c


def test_the_tree_check_refuses_until_the_format_is_archived(
        corpus_mod: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    corpus = tmp_path / "file-corpus"
    corpus.mkdir()
    monkeypatch.setattr(corpus_mod, "CORPUS", corpus)
    assert corpus_mod.check_tree(ROOT) == 1
    err = capsys.readouterr().err
    for kind in corpus_mod.KINDS:
        assert f"{kind}: this tree writes a format no fixture archives" in err
    for kind, digest in corpus_mod.tree_digests(ROOT).items():
        (corpus / kind / "x").mkdir(parents=True)
        (corpus / kind / "x" / "fixture.json").write_text(
            json.dumps({"tags": [], "digest": digest}), encoding="utf-8")
    assert corpus_mod.check_tree(ROOT) == 0


def test_a_writer_that_fails_is_a_refusal_not_a_pass(
        corpus_mod: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_a: object, **_k: object) -> dict:
        raise RuntimeError("its people writer failed")

    monkeypatch.setattr(corpus_mod, "build", broken)
    assert corpus_mod.check_tree(ROOT) == 2
    assert corpus_mod.archive_ref("0" * 40, None) == 1


def test_ref_archives_a_commit_and_a_second_run_changes_nothing(
        corpus_mod: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """From an empty corpus every kind is a new upload fixture; run again, it is a no-op."""
    corpus = tmp_path / "file-corpus"
    corpus.mkdir()
    monkeypatch.setattr(corpus_mod, "CORPUS", corpus)
    head = corpus_mod._git("rev-parse", "HEAD").strip()
    assert corpus_mod.archive_ref(head, "9.9.9 (1)") == 0
    made = _fixture_dirs(corpus)
    assert sorted(d.parent.name for d in made) == sorted(corpus_mod.KINDS)
    for d in made:
        meta = json.loads((d / "fixture.json").read_text(encoding="utf-8"))
        assert d.name.startswith("upload-") and d.name.endswith(head[:10])
        assert meta["tags"] == []
        assert meta["uploads"] == [{"commit": head, "label": "9.9.9 (1)"}]
        assert meta["digest"] == corpus_mod._digest(d)
    before = {p: p.read_bytes() for p in corpus.rglob("*") if p.is_file()}
    assert corpus_mod.archive_ref(head, "9.9.9 (1)") == 0
    assert {p: p.read_bytes() for p in corpus.rglob("*") if p.is_file()} == before


def test_ref_records_an_unchanged_format_on_the_fixture_that_holds_it(
        corpus_mod: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    corpus = tmp_path / "file-corpus"
    shutil.copytree(corpus_mod.CORPUS, corpus)
    monkeypatch.setattr(corpus_mod, "CORPUS", corpus)
    head = corpus_mod._git("rev-parse", "HEAD").strip()
    assert corpus_mod.archive_ref(head, None) == 0
    for kind in corpus_mod.KINDS:
        holding = [p.parent for p in sorted(corpus.glob(f"{kind}/*/fixture.json"))
                   if any(u["commit"] == head for u in json.loads(
                       p.read_text(encoding="utf-8")).get("uploads", []))]
        assert len(holding) == 1, f"{kind}: {head[:10]} recorded {len(holding)} times"


def _study_corpus_main(monkeypatch: pytest.MonkeyPatch, file_freeze_exit: int) -> tuple[int, list]:
    """Run build-study-corpus.py --ref with its register and database work stubbed out."""
    mod = _load("build-study-corpus")
    calls: list = []
    for name, value in {"load_register": dict, "backfill_revisions": lambda e: None,
                        "merge_tags": lambda e, t: [], "released_tags": list,
                        "_existing": dict, "register_upload": lambda e, c: [],
                        "save_register": lambda e: None, "_git": lambda *a: "c0ffee\n",
                        "archive_upload": lambda c, label: calls.append("study") or 0}.items():
        monkeypatch.setattr(mod, name, value)

    def run(argv: list[str], **_k: object) -> subprocess.CompletedProcess:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, file_freeze_exit)

    monkeypatch.setattr(mod.subprocess, "run", run)
    monkeypatch.setattr("sys.argv", ["build-study-corpus.py", "--ref", "HEAD"])
    return mod.main(), calls


def test_the_study_freeze_freezes_the_file_formats_first(monkeypatch: pytest.MonkeyPatch) -> None:
    """archive_upload returns early when the schema is unchanged, so the file freeze
    must run before it: an upload with no new migration still carries its writers."""
    code, calls = _study_corpus_main(monkeypatch, 0)
    assert code == 0
    assert calls[0][1:] == [str(SCRIPTS / "build-file-corpus.py"), "--ref", "c0ffee"]
    assert calls[1] == "study"


def test_the_study_freeze_stops_when_the_file_freeze_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    code, calls = _study_corpus_main(monkeypatch, 1)
    assert code == 1
    assert "study" not in calls


def test_the_tag_step_checks_the_commit_not_the_checkout(
        corpus_mod: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    """A tag publishes the commit, so a concurrent session's uncommitted writer edit must
    not decide the verdict (review, 12 Dec 2026): --check-ref runs the commit's writers."""
    corpus = tmp_path / "file-corpus"
    corpus.mkdir()
    monkeypatch.setattr(corpus_mod, "CORPUS", corpus)
    head = corpus_mod._git("rev-parse", "HEAD").strip()
    monkeypatch.setattr("sys.argv", ["build-file-corpus.py", "--check-ref", "HEAD"])
    assert corpus_mod.main() == 1
    assert f"commit {head[:12]} writes a format no fixture archives" in capsys.readouterr().err


def test_a_writer_whose_output_varies_is_refused_with_a_reason(
        corpus_mod: ModuleType, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    """Otherwise --ref archives a digest the next check never reproduces, and every build
    is refused with advice that can't help (synthetic attack, 12 Dec 2026)."""
    runs = iter([{"people": "a", "sessions": "s"}, {"people": "b", "sessions": "s"}])
    monkeypatch.setattr(corpus_mod, "tree_digests", lambda _tree: next(runs))
    assert corpus_mod.check_tree(ROOT) == 2
    assert "people: the writer's output differs between two runs" in capsys.readouterr().err


def test_ref_refuses_a_writer_whose_output_varies(
        corpus_mod: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    corpus = tmp_path / "file-corpus"
    corpus.mkdir()
    monkeypatch.setattr(corpus_mod, "CORPUS", corpus)
    calls = iter(range(100))
    monkeypatch.setattr(corpus_mod, "_digest", lambda _folder: f"d{next(calls)}")
    head = corpus_mod._git("rev-parse", "HEAD").strip()
    assert corpus_mod.archive_ref(head, None) == 1
    assert not list(corpus.rglob("fixture.json"))
