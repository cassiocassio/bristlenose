#!/usr/bin/env python3
"""Self-test for check-migrations-frozen.py: drive every refusal red, and the passes green.

Each case builds a scratch repository root (register, one archived fixture, migration
files) and asserts the exit code AND the line that explains it, so a case cannot pass
on the wrong refusal. Artefacts are checked as an .app-shaped directory, a wheel and
an sdist. Then it pins the callers: the checker is only a gate while every route a
build can leave by runs it.

Run by tests/test_gate_selftests.py with the rest of the suite.
Exit: 0 every case behaved · 1 at least one did not.
"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CHECKER = HERE / "check-migrations-frozen.py"
SUFFIX = "bristlenose/server/alembic/versions/"

#: Every route by which a build can leave the machine (R14), and the invocation it must
#: carry on a line that is not a comment. Text, so a call moved under a guard that never
#: runs still passes here: the pkg and dmg self-tests prove those two by behaviour.
CALLERS = {
    "desktop/scripts/build-all.sh": 'python3 "$ROOT/scripts/check-migrations-frozen.py"',
    "desktop/scripts/build-dmg.sh": 'python3 "$ROOT/scripts/check-migrations-frozen.py"',
    "desktop/scripts/check-pkg-shippable.sh":
        'python3 "$ROOT/scripts/check-migrations-frozen.py" "$APP"',
    "desktop/scripts/check-dmg-shippable.sh":
        'python3 "$SCRIPT_DIR/../../scripts/check-migrations-frozen.py" "$INNER_APP"',
    "desktop/Bristlenose/Bristlenose.xcodeproj/project.pbxproj":
        r'/usr/bin/python3 \"${SRCROOT}/../../scripts/check-migrations-frozen.py\" '
        r'\"${PROJECT_DIR}/Resources/bristlenose-sidecar\" || exit 1',
    ".github/workflows/release.yml":
        "run: python scripts/check-migrations-frozen.py dist/*.whl dist/*.tar.gz",
    ".github/workflows/snap.yml": "run: python3 scripts/check-migrations-frozen.py",
    # Before the tag: release.yml checks the wheel only after the tag is pushed.
    "scripts/release.sh": 'TAG_CMD="python3 scripts/check-migrations-frozen.py ||',
}

#: The tree's file formats (sessions.json, study.json, people.yaml) run the tree's own
#: writers, which needs the project's venv, so they are a second command beside the
#: checker on the routes that check a tree. A built app's stamp is checked by the checker.
FORMAT_CALLERS = {
    "desktop/scripts/build-all.sh":
        '"$ROOT/.venv/bin/python" "$ROOT/scripts/build-file-corpus.py" --check-tree',
    "desktop/scripts/build-dmg.sh":
        '"$ROOT/.venv/bin/python" "$ROOT/scripts/build-file-corpus.py" --check-tree',
    "scripts/release.sh": ".venv/bin/python scripts/build-file-corpus.py --check-ref HEAD ||",
    "desktop/scripts/build-sidecar.sh":
        '"$PYTHON" "$ROOT/scripts/build-file-corpus.py" --stamp "$BUNDLE/.file-formats.json"',
}


def calls(path: str, needle: str) -> bool:
    text = (ROOT / path).read_text(encoding="utf-8")
    if path.endswith(".pbxproj"):  # one shellScript string; comments are "\n# ..." in it
        return any(needle in part and not part.lstrip().startswith("#")
                   for part in text.split("\\n"))
    return any(needle in line and not line.lstrip().startswith("#")
               for line in text.splitlines())

results: list[tuple[str, bool, str]] = []


def mig(rev: str, down: str | None, body: str = "") -> bytes:
    return (f'"""m {rev}"""\nrevision = "{rev}"\ndown_revision = {down!r}\n'
            f"def upgrade():\n    pass{body}\n").encode()


def blob(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324


FILES = {"001_a.py": mig("001", None), "002_b.py": mig("002", "001")}


def make_root(tmp: Path, *, files: dict[str, bytes] | None = None,
              registered: dict[str, bytes] | None = None, archived_rev: str = "002",
              with_revisions: bool = True) -> Path:
    root = tmp / "root"
    shutil.rmtree(root, ignore_errors=True)
    versions = root / SUFFIX
    versions.mkdir(parents=True)
    (versions / "__init__.py").write_bytes(b"")
    for name, data in (FILES if files is None else files).items():
        (versions / name).write_bytes(data)
    entries = {}
    for name, data in (FILES if registered is None else registered).items():
        e: dict[str, str | None] = {
            "first_released": "v1.0.0", "latest_release": "v1.0.0", "blob": blob(data)}
        if with_revisions:
            text = data.decode()
            e["revision"] = text.split('revision = "')[1].split('"')[0]
            down = text.split("down_revision = ")[1].split("\n")[0]
            e["down_revision"] = None if down == "None" else down.strip("'\"")
        entries[name] = e
    fx = root / "tests" / "fixtures"
    (fx / "study-corpus" / "v1.0.0").mkdir(parents=True)
    (fx / "study-corpus" / "v1.0.0" / "bristlenose.db").write_bytes(b"")
    (fx / "study-corpus" / "v1.0.0" / "fixture.json").write_text(
        json.dumps({"tags": ["v1.0.0"], "alembic_revision": archived_rev}), encoding="utf-8")
    (fx / "released-migrations.json").write_text(json.dumps({"migrations": entries}),
                                                 encoding="utf-8")
    for kind, digest in FORMATS.items():
        (fx / "file-corpus" / kind / "v1.0.0").mkdir(parents=True)
        (fx / "file-corpus" / kind / "v1.0.0" / "fixture.json").write_text(
            json.dumps({"tags": ["v1.0.0"], "digest": digest}), encoding="utf-8")
    return root


#: The archived formats in every scratch root, and the stamp a good bundle carries.
FORMATS = {"sessions": "s1", "people": "p1"}


def run(root: Path, *artefacts: Path) -> tuple[int, str]:
    r = subprocess.run([sys.executable, str(CHECKER), "--root", str(root), *map(str, artefacts)],
                       capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def case(name: str, root: Path, want_code: int, want_line: str, *artefacts: Path) -> None:
    code, out = run(root, *artefacts)
    ok = code == want_code and want_line in out
    results.append((name, ok, f"exit {code}, wanted {want_code} with {want_line!r}\n{out}"))


def app_dir(tmp: Path, files: dict[str, bytes], stamp: dict | str | None = None) -> Path:
    app = tmp / "Fake.app"
    shutil.rmtree(app, ignore_errors=True)
    d = app / "Contents/Resources/bristlenose-sidecar/_internal" / SUFFIX
    d.mkdir(parents=True)
    stamp = {"digests": FORMATS} if stamp is None else stamp
    if stamp != "none":
        (app / "Contents/Resources/bristlenose-sidecar/.file-formats.json").write_text(
            stamp if isinstance(stamp, str) else json.dumps(stamp), encoding="utf-8")
    for name, data in files.items():
        (d / name).write_bytes(data)
        (d / "__pycache__").mkdir(exist_ok=True)
        (d / "__pycache__" / (name + "c")).write_bytes(b"\0")
    return app


def wheel(tmp: Path, files: dict[str, bytes]) -> Path:
    path = tmp / "bristlenose-9.9.9-py3-none-any.whl"
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(SUFFIX + name, data)
        z.writestr("bristlenose/__init__.py", b"")
    return path


def sdist(tmp: Path, files: dict[str, bytes], link: str | None = None) -> Path:
    path = tmp / "bristlenose-9.9.9.tar.gz"
    with tarfile.open(path, "w:gz") as t:
        for name, data in files.items():
            info = tarfile.TarInfo("bristlenose-9.9.9/" + SUFFIX + name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
        if link:  # a hard-link member pip would extract as one more migration
            info = tarfile.TarInfo("bristlenose-9.9.9/" + SUFFIX + link)
            info.type = tarfile.LNKTYPE
            info.linkname = "bristlenose-9.9.9/" + SUFFIX + "001_a.py"
            t.addfile(info)
    return path


def git_root(tmp: Path) -> Path:
    root = make_root(tmp)
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "x"]):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
    return root


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="bn-frozen-") as t:
        tmp = Path(t)
        new = {**FILES, "003_c.py": mig("003", "002")}
        edited = {**FILES, "002_b.py": mig("002", "001", "\n    # changed")}

        case("intact tree", make_root(tmp), 0, "all registered; head archived")
        case("a new migration is not frozen", make_root(tmp, files=new), 1, "003_c.py: not frozen")
        case("an edited migration", make_root(tmp, files=edited), 1, "002_b.py: edited since v1.0.0")
        case("a registered migration is missing", make_root(tmp, files={"001_a.py": FILES["001_a.py"]}),
             1, "002_b.py: missing, but v1.0.0 shipped it")
        case("the head is not archived", make_root(tmp, archived_rev="001"), 1,
             "no study at revision 002 is archived")
        forked = {**FILES, "003_c.py": mig("003", "001")}
        case("two heads", make_root(tmp, files=forked, registered=forked), 1, "heads are ['002', '003']")
        # Shapes that add no head, so a heads-only check passed them (Codex, 12 Dec 2026).
        orphan = {**FILES, "003_c.py": mig("003", "999")}
        case("a parent that isn't there", make_root(tmp, files=orphan, registered=orphan), 1,
             "parent is not among the migrations: ['003 -> 999']")
        loop = {**FILES, "003_c.py": mig("003", "004"), "004_d.py": mig("004", "003")}
        case("a loop hanging off nothing", make_root(tmp, files=loop, registered=loop), 1,
             "not reached from the first one: ['003', '004']")
        twice = {**FILES, "003_c.py": mig("002", "001")}
        case("one revision in two files", make_root(tmp, files=twice, registered=twice), 1,
             "revision 002 is used by another migration too")
        two_roots = {**FILES, "003_c.py": mig("003", None), "004_d.py": mig("004", "003")}
        case("two first migrations", make_root(tmp, files=two_roots, registered=two_roots), 1,
             "needs one first migration, found ['001', '003']")
        sneaky = {**FILES, "002_b.py": mig("002", "001", "\nif True:\n    revision = '999'")}
        case("a revision set again below the top level", make_root(tmp, files=sneaky,
             registered=sneaky), 2, "must be set once, at the top level")
        case("a register without revision ids", make_root(tmp, with_revisions=False), 2,
             "without revision ids")
        bad = make_root(tmp)
        (bad / "tests/fixtures/released-migrations.json").write_text("{not json", encoding="utf-8")
        case("an unreadable register", bad, 2, "cannot check")

        root = make_root(tmp)
        case("an intact app", root, 0, "all registered; head archived", app_dir(tmp, FILES))
        case("an app with an edited migration", root, 1, "002_b.py: edited since",
             app_dir(tmp, edited))
        case("an app with no migrations", root, 1, "no migrations found", app_dir(tmp, {}))
        # The file formats the bundle writes, by the stamp build-sidecar.sh leaves (R14).
        case("an intact app says its formats are archived", root, 0,
             "file formats archived in 1 bundle", app_dir(tmp, FILES))
        case("an app with no stamp", root, 1, "no .file-formats.json",
             app_dir(tmp, FILES, stamp="none"))
        case("an app writing a format nothing archives", root, 1,
             "it writes a people format no fixture archives",
             app_dir(tmp, FILES, stamp={"digests": {**FORMATS, "people": "p2"}}))
        case("an app whose stamp leaves a kind out", root, 1,
             "does not say what it writes as sessions",
             app_dir(tmp, FILES, stamp={"digests": {"people": "p1"}}))
        case("an unreadable stamp", root, 2, "cannot check", app_dir(tmp, FILES, stamp="{no"))
        case("a stamp whose digest is not text", root, 2, "not a mapping of names to digests",
             app_dir(tmp, FILES, stamp={"digests": {"sessions": ["s1"], "people": "p1"}}))
        two = app_dir(tmp, FILES, stamp={"digests": {**FORMATS, "people": "p2"}})
        (two / ".file-formats.json").write_text(json.dumps({"digests": FORMATS}), encoding="utf-8")
        case("a second stamp that would hide the true one", root, 1, "two .file-formats.json", two)
        sidecar = app_dir(tmp, FILES) / "Contents/Resources/bristlenose-sidecar"
        case("a sidecar folder, as Xcode's copy phase checks it", root, 0,
             "file formats archived in 1 bundle", sidecar)
        case("an intact wheel", root, 0, "all registered; head archived", wheel(tmp, FILES))
        case("a wheel with a new migration", root, 1, "003_c.py: not frozen", wheel(tmp, new))
        case("an intact sdist", root, 0, "all registered; head archived", sdist(tmp, FILES))
        case("an sdist missing a migration", root, 1, "002_b.py: missing",
             sdist(tmp, {"001_a.py": FILES["001_a.py"]}))
        case("an sdist with a link member among the migrations", root, 2,
             "not a regular file", sdist(tmp, FILES, link="003_c.py"))
        committed = git_root(tmp)
        case("a committed freeze in a git checkout", committed, 0, "all registered; head archived")
        register = committed / "tests/fixtures/released-migrations.json"
        register.write_text(register.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        case("a freeze not yet committed", committed, 1, "the freeze is not committed")
        subprocess.run(["git", "-C", str(committed), "restore", "--", "."], check=True)
        fx = committed / "tests/fixtures/file-corpus/people/v1.0.0/fixture.json"
        fx.write_text(fx.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        case("a file-format freeze not yet committed", committed, 1, "the freeze is not committed")
        not_an_artefact = tmp / "notes.txt"
        not_an_artefact.write_text("x", encoding="utf-8")
        case("something that is not an artefact", root, 2, "not a directory, wheel or sdist",
             not_an_artefact)

    # Not "this repository's tree passes": a migration is frozen when a build leaves, not
    # when its file lands, so a tree with one not yet frozen is a normal day's work.
    for path, needle in CALLERS.items():
        results.append((f"caller {path}", calls(path, needle),
                        f"{path} no longer runs the checker: {needle}"))
    for path, needle in FORMAT_CALLERS.items():
        results.append((f"file-format caller {path}", calls(path, needle),
                        f"{path} no longer runs the file-format check: {needle}"))

    failed = [r for r in results if not r[1]]
    for name, ok, detail in results:
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
        if not ok:
            print("     " + detail.replace("\n", "\n     "))
    print(f"{len(results) - len(failed)}/{len(results)} cases behaved")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
