#!/usr/bin/env python3
"""Build the file corpus: each researcher-work or identity file, written by every release
that changed its writer, using that release's own code.

Plan step 4c of ``docs/design-schema-evolution.md``. The database corpus
(``build-study-corpus.py``) runs each tag's own ``init_db``; this does the same for the
files a study keeps beside its database. For each kind, the tags where its writer's
source changed are found from git, the tag's ``bristlenose/`` tree is extracted, and a
small driver calls that release's own writer on a synthetic study:

- ``sessions``: three recordings (two transcripts, one audio file) are ingested by the
  release's own ``discover_files``/``group_into_sessions``, numbered by its
  ``SessionRegistry.apply``, given speaker codes, a pinned role and a settled start where
  the release has them, and saved. ``fixture.json`` records each recording's session id.
- ``study-marker``: the release's ``study_marker.write`` with a fixed id and a
  ``copied_from``.
- ``people``: a ``PeopleFile`` whose every field the release's model declares is filled
  with a value named after the field, written by its ``write_people_file``.

Releases whose output is byte-identical share one fixture (``fixture.json`` lists the
tags). Nothing comes from a real study. ``tests/test_file_corpus.py`` then reads each
fixture with today's code and checks that every value survives.

Fixtures are built once and committed; like the database corpus, an old release's code
may stop importing under today's dependencies one day, and the fixtures are the evidence.

A build that leaves without a tag (TestFlight, a .dmg) is a release too (R14), so its
formats are frozen before it goes: ``--ref`` archives a commit's (run by
``build-study-corpus.py --ref``), ``--check-tree`` refuses a tree that writes a format no
fixture archives (the build pre-flights and the tag step), and ``--stamp`` records what
the tree writes into a built sidecar, where ``check-migrations-frozen.py`` reads it.
Archive by output, not by source: most source changes leave the output identical.

Usage:
    .venv/bin/python scripts/build-file-corpus.py              # build missing fixtures
    .venv/bin/python scripts/build-file-corpus.py --check      # exit 1 if a writer change
                                                               # has no fixture
    .venv/bin/python scripts/build-file-corpus.py --check-tree # exit 1 if the tree writes
                                                               # an unarchived format
    .venv/bin/python scripts/build-file-corpus.py --ref HEAD   # archive HEAD's formats
    .venv-sidecar/bin/python scripts/build-file-corpus.py --stamp PATH
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "tests" / "fixtures" / "file-corpus"
BUILDER_VERSION = 1
_TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")

#: Each kind: the sources whose change can change the file, the file(s) the driver
#: leaves (relative to the study folder the driver makes), and the driver's entry point.
KINDS: dict[str, dict[str, Any]] = {
    "sessions": {
        # The registry, and what makes its keys and starts: ingest's grouping and
        # names (v0.42.0 changed Zoom keys without touching the registry), the start
        # rules and the content fingerprint (review, 11 Dec 2026).
        "sources": ["bristlenose/session_registry.py", "bristlenose/stages/s01_ingest.py",
                    "bristlenose/utils/session_start.py", "bristlenose/utils/fingerprint.py"],
        "outputs": ["bristlenose-output/.bristlenose/sessions.json"],
        "keep_input": True,
    },
    "study-marker": {
        "sources": ["bristlenose/study_marker.py"],
        "outputs": ["bristlenose-output/.bristlenose/study.json"],
        "keep_input": False,
    },
    "people": {
        "sources": ["bristlenose/people.py", "bristlenose/models.py"],
        "outputs": ["bristlenose-output/people.yaml"],
        "keep_input": False,
    },
}

_DRIVER = r'''
import sys, json, os, inspect, typing, dataclasses, datetime as dt
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from typing import Any
kind, work = sys.argv[2], Path(sys.argv[3])
inp, out = work / "input", work / "bristlenose-output"
inp.mkdir(parents=True); out.mkdir()
result = {}

if kind == "sessions":
    # Shapes a real study has: a plain transcript, a Zoom web-portal download (a video
    # and its transcript, a stated start), an audio file, the same name in two
    # subfolders. Two runs, the second with a role flip and a session that heard no
    # participant, so retired labels and placeholders are written where a release has them.
    names = {
        "Interview Alice.vtt": "WEBVTT\n\n00:00:01.000 --> 00:00:04.000\n<v Alice>Hello there.\n",
        "GMT20250417-062516_Recording_1920x1200.mp4": None,
        "GMT20250417-062516_Recording.transcript.vtt":
            "WEBVTT\n\n00:00:02.000 --> 00:00:05.000\n<v Bob>Good morning.\n",
        "Session Carol.m4a": None,
        "north/Interview Dana.vtt": "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\n<v Dana>North.\n",
        "south/Interview Dana.vtt": "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\n<v Dana>South.\n",
    }
    for i, (name, text) in enumerate(names.items()):
        p = inp / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            p.write_bytes(b"\x00" * 4096 + name.encode())
        else:
            p.write_text(text, encoding="utf-8")
        t = 1767225600 + i * 86400  # fixed, distinct: ingest orders by date
        os.utime(p, (t, t))
        if os.name == "nt":
            # Ingest reads the creation time there (st_ctime), which utime cannot set, so
            # each run saw its own clock and the two runs differed (CI windows-latest,
            # 15 Dec 2026). SetFileTime pins it to the same value.
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateFileW.restype = wintypes.HANDLE
            k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                        wintypes.HANDLE]
            k32.SetFileTime.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                        ctypes.c_void_p]
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            # FILE_WRITE_ATTRIBUTES, share all, OPEN_EXISTING
            h = k32.CreateFileW(str(p), 0x100, 7, None, 3, 0, None)
            if h in (None, ctypes.c_void_p(-1).value):
                raise OSError(ctypes.get_last_error(), "CreateFileW", str(p))
            ticks = int(t) * 10_000_000 + 116_444_736_000_000_000  # 100 ns since 1601
            ft = wintypes.FILETIME(ticks & 0xFFFFFFFF, ticks >> 32)
            ok = k32.SetFileTime(h, ctypes.byref(ft), None, None)
            k32.CloseHandle(h)
            if not ok:
                raise OSError(ctypes.get_last_error(), "SetFileTime", str(p))
    import bristlenose.stages.s01_ingest as ing
    import bristlenose.session_registry as sr

    def one_run(second):
        found = ing.discover_files(inp)
        files = found[0] if isinstance(found, tuple) else found
        sessions = ing.group_into_sessions(files)
        if isinstance(sessions, tuple):
            sessions = sessions[0]
        reg = sr.SessionRegistry.load(out)
        if "input_dir" in inspect.signature(reg.apply).parameters:
            sessions = reg.apply(sessions, inp)
        else:
            sessions = reg.apply(sessions)
        for s in sessions:
            first = s.files[0].path.name
            if second and first == "Interview Alice.vtt":
                # A role flip: the researcher's label now speaks as a participant.
                reg.record_speakers(s.session_id, {"Speaker A": f"p{s.session_number}"})
            elif second and first == "Session Carol.m4a" and hasattr(reg, "placeholder_participant"):
                reg.placeholder_participant(s.session_id)
            elif not second and first == "Session Carol.m4a":
                reg.record_speakers(s.session_id, {"Speaker A": "m1"})  # heard no participant
            elif not second:
                reg.record_speakers(s.session_id, {"Speaker A": "m1", "Speaker B": f"p{s.session_number}"})
        if not second and hasattr(reg, "pin") and hasattr(sr, "RolePin"):
            fields = {f.name for f in dataclasses.fields(sr.RolePin)}
            kw = {"role": sr.PIN_ROLES[0], "starts": [1.0, 12.5]}  # a role the release knows
            if "from_code" in fields: kw["from_code"] = "m1"
            if "person" in fields: kw["person"] = "8a0f1c2e-0000-4000-8000-000000000001"
            reg.pin(sessions[0].session_id, "Speaker A", sr.RolePin(**kw))
        if hasattr(reg, "settle_starts"):
            if "input_dir" in inspect.signature(reg.settle_starts).parameters:
                reg.settle_starts(sessions, inp)
            else:
                reg.settle_starts(sessions)
        reg.save()
        return sessions, reg

    one_run(False)
    sessions, reg = one_run(True)
    result["sid_by_file"] = {
        str(f.path.relative_to(inp)): s.session_id for s in sessions for f in s.files}
    result["speakers"] = {s.session_id: reg.speakers_for(s.session_id) for s in sessions}

elif kind == "study-marker":
    import bristlenose.study_marker as sm
    sm.write(out, "5d2b7c1a-0000-4000-8000-00000000c0de", minted_by="run",
             copied_from="5d2b7c1a-0000-4000-8000-0000000000aa")

elif kind == "people":
    import bristlenose.models as m
    from bristlenose.people import write_people_file
    from pydantic import BaseModel
    when = dt.datetime(2026, 1, 2, 3, 4, 5)

    def value(name, ann, default):
        origin, args = typing.get_origin(ann), typing.get_args(ann)
        if origin is typing.Union or str(origin) == "types.UnionType":
            real = [a for a in args if a is not type(None)]
            return value(name, real[0], default) if real else None
        if origin is typing.Literal:
            return args[0]
        if isinstance(ann, type) and issubclass(ann, BaseModel):
            return fill(ann)
        if ann is str: return f"{name} value"
        if ann is bool: return True
        if ann is int: return 3
        if ann is float: return 1.5
        if ann is dt.datetime: return when
        if ann is dt.date: return when.date()
        if origin in (list, dict, set, tuple):
            return default() if callable(default) else default
        return default

    def fill(model):
        kw = {}
        for name, f in model.model_fields.items():
            if name == "participants":
                continue
            default = f.default_factory if f.default_factory is not None else f.default
            kw[name] = value(name, f.annotation, default)
        return model(**kw)

    entry_cls = m.PersonEntry
    people = m.PeopleFile(last_updated=when, participants={"p1": fill(entry_cls), "m1": fill(entry_cls)})
    write_people_file(people, out)

print("RESULT " + json.dumps(result))
'''


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True,
                          capture_output=True, text=True).stdout


def _key(tag: str) -> tuple[int, ...]:
    return tuple(int(x) for x in _TAG_RE.match(tag).groups())  # type: ignore[union-attr]


def released_tags() -> list[str]:
    return sorted((t for t in _git("tag").split() if _TAG_RE.match(t)), key=_key)


def writer_changes(kind: str, tags: list[str]) -> list[str]:
    """The tags at which any of the kind's sources differ from the tag before."""
    changed, last = [], None
    for tag in tags:
        blobs = []
        for src in KINDS[kind]["sources"]:
            parts = _git("ls-tree", tag, src).split()
            blobs.append(parts[2] if len(parts) >= 3 else None)
        if blobs[0] is None:  # the writer doesn't exist yet
            continue
        if blobs != last:
            changed.append(tag)
        last = blobs
    return changed


def build(kind: str, tag: str | Path, dest: Path) -> dict:
    """Run ``tag``'s own writer for ``kind``; copy its output to ``dest``.

    ``tag`` is a git ref (its ``bristlenose/`` tree is extracted) or a folder holding a
    ``bristlenose/`` package to run as it is (the working tree, for ``--check-tree`` and
    ``--stamp``). The writer runs under this interpreter, so ``--stamp`` run by the
    sidecar's venv sees the sidecar's dependencies.
    """
    with tempfile.TemporaryDirectory(prefix="bn-file-corpus-") as tmp:
        work = Path(tmp) / "work"
        if isinstance(tag, Path):
            tree = tag
        else:
            tree = Path(tmp) / "tree"
            tree.mkdir()
            archive = subprocess.run(["git", "-C", str(ROOT), "archive", tag, "bristlenose"],
                                     check=True, capture_output=True).stdout
            subprocess.run(["tar", "-x", "-C", str(tree)], input=archive, check=True)
        env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "PYTHONDONTWRITEBYTECODE": "1"}
        if os.name == "nt":  # Path.home() reads USERPROFILE there, never HOME
            env["USERPROFILE"] = tmp
            env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", r"C:\Windows")
        r = subprocess.run([sys.executable, "-I", "-c", _DRIVER, str(tree), kind, str(work)],
                           capture_output=True, text=True, env=env, cwd=tmp, timeout=300)
        if r.returncode != 0:
            raise RuntimeError(f"{tag}: its {kind} writer failed:\n{r.stderr[-1500:]}")
        line = next(ln for ln in r.stdout.splitlines() if ln.startswith("RESULT "))
        result = json.loads(line[len("RESULT "):])
        dest.mkdir(parents=True)
        for rel in KINDS[kind]["outputs"]:
            src = work / rel
            if not src.is_file():
                raise RuntimeError(f"{tag}: its {kind} writer left no {rel}")
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest / rel)
        if KINDS[kind]["keep_input"]:
            shutil.copytree(work / "input", dest / "input")
        return result


#: Wall-clock values a writer stamps. Their value is left out of the digest, so two
#: releases that write the same format share a fixture (review, 11 Dec 2026); the key
#: stays in, so a writer that stops writing one changes the digest (Codex, 12 Dec 2026).
_CLOCK_FIELDS = ("minted_at",)


def _digest(folder: Path) -> str:
    h = hashlib.sha256()
    # Ordered by the path's parts as plain strings: sorting Path objects ignores case on
    # Windows, so "north/" came before "Session Carol" there and the digest differed
    # (CI windows-latest, 15 Dec 2026). Parts order is what a Mac sort of Paths gives.
    for p in sorted(folder.rglob("*"), key=lambda q: q.relative_to(folder).parts):
        if p.is_file() and p.name != "fixture.json":
            data = p.read_bytes()
            if p.suffix == ".json":
                obj = json.loads(data)
                if isinstance(obj, dict):
                    data = json.dumps({k: ("<clock>" if k in _CLOCK_FIELDS else v)
                                       for k, v in obj.items()}, sort_keys=True).encode()
            h.update(p.relative_to(folder).as_posix().encode() + b"\0" + data)
    return h.hexdigest()


def existing(kind: str) -> dict[str, dict]:
    base = CORPUS / kind
    if not base.is_dir():
        return {}
    return {d.name: json.loads((d / "fixture.json").read_text(encoding="utf-8"))
            for d in sorted(base.iterdir()) if (d / "fixture.json").is_file()}


# --- a build that leaves without a tag (R14: a beta is a release) ----------------------

#: What to run when a build writes a format nothing archives. One command freezes both
#: the migrations and these files; it archives the commit, so commit the change first.
FIX = ("Commit the change, then freeze it before building: `.venv/bin/python "
       "scripts/build-study-corpus.py --ref HEAD` (it archives these files too), commit "
       "tests/fixtures/, then build again (docs/design-schema-evolution.md R14).")
STAMP_NAME = ".file-formats.json"


def tree_digests(tree: Path | str) -> dict[str, str]:
    """What ``tree``'s own writers write, per kind, as the digests fixtures record.

    ``tree`` is a folder holding ``bristlenose/`` or a git ref (see ``build``).
    """
    out = {}
    for kind in sorted(KINDS):
        with tempfile.TemporaryDirectory(prefix="bn-file-corpus-out-") as tmp:
            staged = Path(tmp) / "out"
            build(kind, tree, staged)
            out[kind] = _digest(staged)
    return out


def stable_digests(tree: Path | str) -> dict[str, str]:
    """``tree_digests`` twice, refusing writers whose output differs between runs.

    A writer that writes a random or clock value outside ``_CLOCK_FIELDS`` can never be
    frozen: ``--ref`` would archive a digest the next check doesn't reproduce, and every
    build would be refused with advice that can't help (synthetic attack, 12 Dec 2026).
    """
    first, second = tree_digests(tree), tree_digests(tree)
    varying = sorted(k for k in first if first[k] != second.get(k))
    if varying:
        raise RuntimeError(
            f"{', '.join(varying)}: the writer's output differs between two runs, so no "
            "fixture can hold it. A clock value goes in _CLOCK_FIELDS; anything random "
            "is a bug in the writer.")
    return first


def unarchived(digests: dict[str, str]) -> list[str]:
    """The kinds whose digest no fixture records."""
    return [k for k, d in sorted(digests.items())
            if d not in {f["digest"] for f in existing(k).values()}]


def check_tree(tree: Path | str) -> int:
    """Exit 0 when every format ``tree`` (a folder or a git ref) writes is archived, 1 when one is not, 2 when
    a writer can't run (which a gate must treat as a refusal)."""
    try:
        digests = stable_digests(tree)
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f"file formats: cannot check: {exc}", file=sys.stderr)
        return 2
    missing = unarchived(digests)
    what = "this tree" if isinstance(tree, Path) else f"commit {tree[:12]}"
    if missing:
        print("file formats: REFUSED", file=sys.stderr)
        for kind in missing:
            print(f"  {kind}: {what} writes a format no fixture archives. {FIX}",
                  file=sys.stderr)
        return 1
    print(f"file formats: {len(digests)} kinds, each written as an archived fixture holds it")
    return 0


def write_stamp(path: Path) -> int:
    """Record what this tree's writers write, under this interpreter, for a bundle.

    ``build-sidecar.sh`` runs it with the sidecar's venv, so the digests are what the
    shipped code and its shipped dependencies write; ``check-migrations-frozen.py``
    reads them from the built app, which carries no Python source to run.
    """
    try:
        digests = stable_digests(ROOT)
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f"file formats: could not record them, no stamp written: {exc}", file=sys.stderr)
        return 2
    path.write_text(json.dumps({"builder": BUILDER_VERSION, "digests": digests}, indent=1)
                    + "\n", encoding="utf-8")
    print(f"file formats: recorded in {path}")
    return 0


def _upload_name(commit: str) -> str:
    date = _git("show", "-s", "--format=%cd", "--date=format:%Y%m%d", commit).strip()
    return f"upload-{date}-{commit[:10]}"


def archive_ref(commit: str, label: str | None) -> int:
    """Archive what ``commit``'s writers write, before a build of it leaves untagged.

    Usually no new fixture: the output matches one already archived, and the commit is
    recorded there under ``uploads``. Idempotent. Any writer that fails is a failure,
    never a skip: an upload must not leave with a format nobody archived.
    """
    record = {"commit": commit, **({"label": label} if label else {})}
    for kind in sorted(KINDS):
        have = existing(kind)
        if any(u.get("commit") == commit for f in have.values() for u in f.get("uploads", [])):
            print(f"{kind} {commit[:12]}: already archived")
            continue
        with tempfile.TemporaryDirectory(prefix="bn-file-corpus-out-") as tmp:
            staged = Path(tmp) / "out"
            try:
                result = build(kind, commit, staged)
                build(kind, commit, Path(tmp) / "again")
            except (RuntimeError, subprocess.SubprocessError) as exc:
                print(f"{kind} {commit[:12]}: nothing archived: {exc}", file=sys.stderr)
                return 1
            digest = _digest(staged)
            if _digest(Path(tmp) / "again") != digest:
                print(f"{kind} {commit[:12]}: nothing archived: the writer's output differs "
                      "between two runs, so no fixture can hold it", file=sys.stderr)
                return 1
            match = next((name for name, f in have.items() if f["digest"] == digest), None)
            if match:
                meta_path = CORPUS / kind / match / "fixture.json"
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                meta.setdefault("uploads", []).append(record)
                meta_path.write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
                print(f"{kind} {commit[:12]}: same output as {match}, recorded there")
                continue
            name = _upload_name(commit)
            dest = CORPUS / kind / name
            shutil.copytree(staged, dest)
            meta = {
                "built_by": f"scripts/build-file-corpus.py v{BUILDER_VERSION}",
                "how": f"the uploaded commit's own bristlenose/ tree; its {kind} writer on a "
                       "synthetic study (see the script's docstring)",
                "tags": [],
                "uploads": [record],
                "python": sys.version.split()[0],
                "digest": digest,
                "result": result,
            }
            (dest / "fixture.json").write_text(json.dumps(meta, indent=1) + "\n",
                                               encoding="utf-8")
            print(f"{kind} {commit[:12]}: NEW fixture {name}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true",
                    help="list writer changes no fixture covers; exit 1 if any")
    ap.add_argument("--kind", action="append", choices=sorted(KINDS))
    ap.add_argument("--check-tree", action="store_true",
                    help="refuse (exit 1) if the working tree writes a format no fixture "
                         "archives; a build's pre-flight")
    ap.add_argument("--check-ref", metavar="REF",
                    help="the same, on a commit's own tree rather than the working tree: the "
                         "release tag step, which publishes the commit, not the checkout")
    ap.add_argument("--stamp", type=Path, metavar="PATH",
                    help="write the digests of what the working tree writes, under this "
                         "interpreter, to PATH (build-sidecar.sh, into the bundle)")
    ap.add_argument("--ref", metavar="COMMIT",
                    help="archive what COMMIT writes, before a build of it is uploaded "
                         "(build-study-corpus.py --ref runs this)")
    ap.add_argument("--label", help="with --ref: the version and build, e.g. '0.50.0 (7400)'")
    args = ap.parse_args()
    if args.check_tree:
        return check_tree(ROOT)
    if args.check_ref:
        return check_tree(_git("rev-parse", f"{args.check_ref}^{{commit}}").strip())
    if args.stamp:
        return write_stamp(args.stamp)
    if args.ref:
        return archive_ref(_git("rev-parse", f"{args.ref}^{{commit}}").strip(), args.label)
    tags = released_tags()
    missing_any = False
    for kind in args.kind or sorted(KINDS):
        have = existing(kind)
        covered = {t for f in have.values() for t in f["tags"]}
        missing = [t for t in writer_changes(kind, tags) if t not in covered]
        if args.check:
            for t in missing:
                print(f"{kind}: no fixture covers {t}, where its writer changed")
            missing_any |= bool(missing)
            continue
        by_digest = {f["digest"]: name for name, f in have.items()}
        for tag in missing:
            with tempfile.TemporaryDirectory(prefix="bn-file-corpus-out-") as tmp:
                staged = Path(tmp) / tag
                try:
                    result = build(kind, tag, staged)
                except RuntimeError as exc:
                    print(f"SKIP {kind} {tag}: {str(exc).splitlines()[-1]}", file=sys.stderr)
                    continue
                digest = _digest(staged)
                if digest in by_digest:
                    name = by_digest[digest]
                    meta_path = CORPUS / kind / name / "fixture.json"
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    meta["tags"] = sorted(set(meta["tags"]) | {tag}, key=_key)
                    meta_path.write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
                    print(f"{kind} {tag}: same output as {name}")
                    continue
                dest = CORPUS / kind / tag
                shutil.copytree(staged, dest)
                meta = {
                    "built_by": f"scripts/build-file-corpus.py v{BUILDER_VERSION}",
                    "how": f"the tag's own bristlenose/ tree; its {kind} writer on a "
                           "synthetic study (see the script's docstring)",
                    "tags": [tag],
                    "python": sys.version.split()[0],
                    "digest": digest,
                    "result": result,
                }
                (dest / "fixture.json").write_text(json.dumps(meta, indent=1) + "\n",
                                                   encoding="utf-8")
                by_digest[digest] = tag
                print(f"{kind} {tag}: built")
    return 1 if missing_any else 0


if __name__ == "__main__":
    sys.exit(main())
