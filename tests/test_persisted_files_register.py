"""The register of everything Bristlenose persists holds (plan step 4a).

``bristlenose/data/persisted-files.json`` names every file and store that outlives a
run and that a later build reads back: its scope, writers and readers, kind, version
and what an older build does with a newer one (``docs/design-schema-evolution.md``,
rule R1 and plan step 4a). A register is only worth having if it cannot drift, so
these tests hold it from four sides:

1. **Shape.** Every entry is complete and uses the register's own vocabularies.
2. **Versions.** Each versioned entry's ``current`` equals its code's constant, so a
   version bump is a register edit in the same commit, never a silent change.
3. **Static sweeps.** Every file-name string literal in ``bristlenose/`` resolves to
   an entry or to an exemption tied to the modules that use it; every ``forKey:``
   call and ``AppStorage`` in the Mac app is classified, and every UserDefaults key
   it reaches is registered.
4. **Runtime sweep.** A real analysis (``Pipeline.run`` with the model calls
   stubbed) and a real serve start in a scratch folder leave no file the register
   does not name.

**What these cannot see**, stated so nobody reads more into a green run:

- The static sweep reads literals shaped like a file name with a known extension. A
  name with no extension (``autocode-awaiting-key``), a name built whole in an
  f-string (only a constant tail like ``_extracted.wav`` survives), and a literal
  holding a ``/`` are out of its view. It matches names, not places: a registered
  name written somewhere new passes.
- The runtime sweep drives ``Pipeline.run``, not the CLI, with PII off, no media and
  transcription stubbed. It does not see what the CLI wrapper writes (the run's
  events, ``run.pid``, ``llm-calls.jsonl``), the PII and media stages, failure paths,
  Re-analyse, or the paid stages' real outputs; the register lists those by review.
- Machine-scope files are held by the static sweep only (their paths are fixed at
  import time, so a scratch home would not catch them), and the Mac app has no
  runtime harness yet, so its files and keys are held by reading its source.
- The report's ``localStorage`` keys are not swept (owed: a vitest sweep would
  mirror the Swift one).
"""

from __future__ import annotations

import ast
import fnmatch
import importlib
import json
import re
from pathlib import Path

import pytest

import bristlenose

REPO = Path(__file__).resolve().parent.parent
PACKAGE = Path(bristlenose.__file__).resolve().parent
REGISTER = PACKAGE / "data" / "persisted-files.json"
SWIFT_ROOTS = (
    REPO / "desktop" / "Bristlenose" / "Bristlenose",
    REPO / "desktop" / "mcp-helper",
)

_REQUIRED = (
    "id", "scope", "root", "paths", "kind", "written_by", "read_by", "purpose",
    "version", "older_build_on_newer", "since",
)
# "dev-script": a repository script run on a development machine, never shipped
# (scripts/branch-studies.sh writes the branch-copy marker).
_WRITERS = {"python", "swift", "report", "mcp-helper", "dev-script"}


def _register() -> dict:
    return json.loads(REGISTER.read_text(encoding="utf-8"))


def _entries() -> list[dict]:
    return _register()["entries"]


def _pattern_regex(pattern: str) -> re.Pattern[str]:
    """A register glob as a regex: ``**`` spans folders, ``*`` and ``?`` do not."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def _owner(relpath: str, root: str) -> str | None:
    """The id of the first entry under ``root`` whose paths match ``relpath``."""
    for e in _entries():
        if e["root"] == root and any(_pattern_regex(p).match(relpath) for p in e["paths"]):
            return e["id"]
    return None


# ── 1. Shape ─────────────────────────────────────────────────────────────────


class TestShape:
    def test_every_entry_is_complete_and_in_the_vocabularies(self) -> None:
        reg = _register()
        problems = []
        for e in reg["entries"]:
            missing = [k for k in _REQUIRED if k not in e]
            if missing:
                problems.append(f"{e.get('id')}: missing {missing}")
                continue
            if e["scope"] not in ("study", "machine"):
                problems.append(f"{e['id']}: scope {e['scope']!r}")
            if e["root"] not in reg["roots"]:
                problems.append(f"{e['id']}: root {e['root']!r} is not in roots")
            if e["kind"] not in reg["kinds"]:
                problems.append(f"{e['id']}: kind {e['kind']!r} is not in kinds")
            if not e["written_by"] or set(e["written_by"]) - _WRITERS:
                problems.append(f"{e['id']}: written_by {e['written_by']!r}")
            if set(e["read_by"]) - _WRITERS:
                problems.append(f"{e['id']}: read_by {e['read_by']!r}")
            if not e["purpose"].strip() or not str(e["older_build_on_newer"]).strip():
                problems.append(f"{e['id']}: purpose and older_build_on_newer must say something")
            study_root = e["root"] in ("output", "output-parent")
            if (e["scope"] == "study") != study_root:
                problems.append(f"{e['id']}: scope {e['scope']} with root {e['root']}")
            for label, v in [("version", e["version"]), *(e.get("versions") or {}).items()]:
                if v is None:
                    continue
                # A version the tests can't check against code is a version that drifts.
                if not isinstance(v, dict) or "field" not in v or not (
                    ("constant" in v and isinstance(v.get("current"), int)) or "derived" in v
                ):
                    problems.append(f"{e['id']}: {label} needs field, and current with constant")
        assert not problems, "\n".join(problems)

    def test_ids_are_unique(self) -> None:
        ids = [e["id"] for e in _entries()]
        assert len(ids) == len(set(ids)), sorted(i for i in ids if ids.count(i) > 1)

    def test_every_kind_and_root_is_used(self) -> None:
        """A vocabulary word nothing uses is a stale word, or an entry not written."""
        reg = _register()
        assert set(reg["kinds"]) == {e["kind"] for e in reg["entries"]}
        assert set(reg["roots"]) == {e["root"] for e in reg["entries"]}


# ── 2. Versions ──────────────────────────────────────────────────────────────


def _versions() -> list[tuple[str, dict]]:
    out = []
    for e in _entries():
        if isinstance(e.get("version"), dict) and "constant" in e["version"]:
            out.append((e["id"], e["version"]))
        for name, v in (e.get("versions") or {}).items():
            out.append((f"{e['id']}:{name}", v))
    return out


def _constant(ref: str) -> object:
    """Where a version lives in code.

    ``module:attr[.attr]`` is a Python constant; ``swift:<file>:<name>`` an integer
    constant in a Swift file; ``pattern:<file>:<regex>`` a literal the writer writes,
    whose regex captures the number (for a version not yet named in code).
    """
    if ref.startswith(("swift:", "pattern:")):
        kind, rel, what = ref.split(":", 2)
        text = (REPO / rel).read_text(encoding="utf-8")
        regex = rf"\b{re.escape(what)}\s*(?::\s*Int)?\s*=\s*(\d+)" if kind == "swift" else what
        found = {int(n) for n in re.findall(regex, text)}
        assert len(found) == 1, f"{ref}: expected one value in {rel}, found {sorted(found)}"
        return found.pop()
    if ref.startswith("bristlenose.manifest:PipelineManifest."):
        from bristlenose.manifest import PipelineManifest

        return PipelineManifest.model_fields[ref.rsplit(".", 1)[1]].default
    module, _, attrs = ref.partition(":")
    obj: object = importlib.import_module(module)
    for attr in attrs.split("."):
        obj = getattr(obj, attr)
    return obj


@pytest.mark.parametrize(("entry", "version"), _versions(), ids=[i for i, _ in _versions()])
def test_each_version_equals_its_constant(entry: str, version: dict) -> None:
    actual = _constant(version["constant"])
    assert actual == version["current"], (
        f"{entry}: the register says {version['current']!r}, {version['constant']} is "
        f"{actual!r}. A format version moved: edit the register in the same commit, and "
        "read R7 first."
    )


# ── 3. Static sweep of the Python package ────────────────────────────────────

_EXTENSIONS = (
    "json|jsonl|yaml|yml|txt|db|log|pid|sqlite|wav|jpg|png|html|css|md|vtt|srt|ass|env|"
    "lock|src|csv|docx|zip|tmp|partial|part|mp4|m4a|xlsx|svg"
)
_FILE_NAME = re.compile(rf"^[\w.@-]*\.({_EXTENSIONS})$")
#: A bare suffix (``.json``, ``.json.tmp``) is a fragment of a name, not a name.
_BARE_SUFFIX = re.compile(rf"^(\.({_EXTENSIONS.replace('env|', '')}))+$")


def _python_file_names() -> dict[str, set[str]]:
    """Every string literal in ``bristlenose/`` shaped like a file name, by module."""
    found: dict[str, set[str]] = {}
    for path in PACKAGE.rglob("*.py"):
        rel = path.relative_to(PACKAGE).as_posix()
        if rel.startswith(("server/static", "server/alembic/versions/")):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docstrings = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
        }
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in docstrings
                and _FILE_NAME.match(node.value)
                and not _BARE_SUFFIX.match(node.value)
            ):
                found.setdefault(node.value, set()).add(rel)
    return found


def _package_data_names() -> set[str]:
    """Files the package ships and reads, by name: a literal naming one reads package data.

    Locale files and the built frontend are left out: their names (``settings.json``,
    ``index.html``) are generic enough to hide a new study file, and the frontend is a
    build output that differs between a developer's machine and CI.
    """
    return {
        p.name
        for p in PACKAGE.rglob("*")
        if p.is_file()
        and "__pycache__" not in p.parts
        and not p.relative_to(PACKAGE).as_posix().startswith(("locales/", "server/static"))
    }


def _register_basenames() -> list[str]:
    """Each path's last part that names a file narrowly enough to match a literal.

    ``*.json`` or ``s*.json`` would let ``summary.json`` through, so a pattern whose
    stem keeps fewer than three fixed characters around its wildcards is left out;
    files under it are named whole in f-strings, which the sweep can't see anyway.
    """
    out = []
    for e in _entries():
        for p in e["paths"]:
            base = p.rsplit("/", 1)[-1]
            stem = base.split(".", 1)[0] if not base.startswith(".") else base
            if any(c in stem for c in "*?") and len(re.sub(r"[*?]", "", stem)) < 3:
                continue
            out.append(base)
    return out


def _resolves(literal: str, basenames: list[str]) -> bool:
    if any(fnmatch.fnmatchcase(literal, b) for b in basenames):
        return True
    # A fragment (``-report.html``, ``_extracted.wav``) is the tail of a name.
    if literal[0] in "-_.":
        return any(b.endswith(literal) and len(b) > len(literal) for b in basenames)
    return False


class TestStaticSweep:
    def test_every_file_name_in_the_package_is_registered(self) -> None:
        """A new file name in ``bristlenose/`` must be a register entry or a named exemption.

        If this fails on a name you added: if the file outlives the run and a later
        build reads it, give it an entry (or a path in an existing one); if not, add it
        to ``not_persisted`` with the modules that use it and the reason.
        """
        exempt = _register()["not_persisted"]
        basenames = _register_basenames()
        package_data = _package_data_names()
        unregistered = {}
        for literal, where in _python_file_names().items():
            if literal in package_data or _resolves(literal, basenames):
                continue
            allowed = set(exempt.get(literal, {}).get("where", []))
            if not where <= allowed:
                unregistered[literal] = sorted(where - allowed)
        assert not unregistered, json.dumps(unregistered, indent=1)

    def test_no_exemption_is_stale(self) -> None:
        """An exemption is tied to modules that still use the name, and only those."""
        found = _python_file_names()
        stale = {
            name: sorted(set(ex["where"]) - found.get(name, set()))
            for name, ex in _register()["not_persisted"].items()
            if not ex["reason"].strip() or set(ex["where"]) - found.get(name, set())
        }
        assert not stale, stale

    def test_the_sweep_sees_a_new_file_name(self) -> None:
        """The sweep's own canaries: plausible new names don't resolve; real ones do."""
        basenames = _register_basenames()
        for new in ("brand-new-thing.json", "summary.json", "settings.json", "stats.txt"):
            assert not _resolves(new, basenames), new
        assert _resolves("sessions.json", basenames)
        assert "settings.json" not in _package_data_names()


# ── 3b. Static sweep of the Mac app ──────────────────────────────────────────

#: UserDefaults' accessors that take ``forKey:``. An unknown method fails the sweep,
#: so a new shape of access is classified by hand, never passed by default.
_DEFAULTS_ACCESSORS = frozenset({
    "string", "set", "object", "bool", "removeObject", "data", "integer", "stringArray",
    "dictionary", "array", "double", "float", "url",
})
#: Methods that take ``forKey:`` and are not preferences, with why.
_NOT_DEFAULTS = {
    "decode": "Codable", "decodeIfPresent": "Codable", "encode": "Codable",
    "encodeIfPresent": "Codable", "removeValue": "a Swift dictionary",
    "setValue": "key-value coding on a view", "add": "a layer's animation",
    "setObject": "an NSMapTable",
}
_STATIC_STRING = re.compile(r'static\s+(?:let|var)\s+(\w+)\s*(?::\s*String)?\s*=\s*"([^"\\]+)"')
_TYPE_DECL = re.compile(r"\b(?:enum|struct|class|extension|actor)\s+(\w+)")


def _swift_sources() -> dict[str, str]:
    return {
        p.name: p.read_text(encoding="utf-8") for root in SWIFT_ROOTS for p in root.rglob("*.swift")
    }


def _type_at(text: str, pos: int) -> str | None:
    """The type declared most recently before ``pos``: near enough to scope ``Self.x``."""
    found = None
    for m in _TYPE_DECL.finditer(text, 0, pos):
        found = m.group(1)
    return found


def _enclosing_call(text: str, pos: int) -> tuple[str, int]:
    """The method whose argument list holds ``pos``, and where its ``(`` is."""
    depth, i = 0, pos - 1
    while i >= 0:
        c = text[i]
        if c == ")":
            depth += 1
        elif c == "(":
            if depth == 0:
                j = i - 1
                while j >= 0 and (text[j].isalnum() or text[j] in "_@"):
                    j -= 1
                return text[j + 1:i], i
            depth -= 1
        i -= 1
    return "", -1


def _argument(text: str, start: int) -> str:
    """The argument expression starting at ``start``, up to its top-level ``,`` or ``)``."""
    depth, i = 0, start
    while i < len(text):
        c = text[i]
        if c == '"':
            i = text.index('"', i + 1)
        elif c in "([":
            depth += 1
        elif c in ")]":
            if depth == 0:
                break
            depth -= 1
        elif c == "," and depth == 0:
            break
        i += 1
    return text[start:i].strip()


def _swift_defaults_access() -> tuple[dict[str, set[str]], dict[str, set[str]], list[str]]:
    """Every UserDefaults key the app's source reaches.

    Returns (keys, dynamic, unclassified): ``keys`` resolved to a value; ``dynamic``
    expressions that can't be (each must be listed under ``variable_keys`` for its
    file); ``unclassified`` ``forKey:`` calls on a method neither list names.
    """
    src = _swift_sources()
    consts: dict[str, str] = {}
    by_name: dict[str, set[str]] = {}
    for text in src.values():
        for m in _STATIC_STRING.finditer(text):
            consts[f"{_type_at(text, m.start())}.{m.group(1)}"] = m.group(2)
            by_name.setdefault(m.group(1), set()).add(m.group(2))

    keys: dict[str, set[str]] = {}
    dynamic: dict[str, set[str]] = {}
    unclassified: list[str] = []

    def in_comment(text: str, pos: int) -> bool:
        return "//" in text[text.rfind("\n", 0, pos) + 1:pos]

    def classify(name: str, text: str, pos: int, expr: str) -> None:
        if re.fullmatch(r'"[^"\\]*"', expr):
            keys.setdefault(expr[1:-1], set()).add(name)
            return
        here = _type_at(text, pos)
        scoped = f"{here}.{expr[5:]}" if expr.startswith("Self.") else (
            f"{here}.{expr}" if re.fullmatch(r"\w+", expr) else expr)
        last = expr.rsplit(".", 1)[-1]
        if scoped in consts:
            keys.setdefault(consts[scoped], set()).add(name)
        elif expr in consts:
            keys.setdefault(consts[expr], set()).add(name)
        elif re.fullmatch(r"[\w.]+", expr) and len(by_name.get(last, ())) == 1:
            # A name only one constant in the app carries: no other key it can be.
            keys.setdefault(next(iter(by_name[last])), set()).add(name)
        else:
            dynamic.setdefault(expr, set()).add(name)

    for name, text in src.items():
        for m in re.finditer(r"\bforKey:", text):
            if in_comment(text, m.start()):
                continue
            method, _ = _enclosing_call(text, m.start())
            if method in _NOT_DEFAULTS:
                continue
            if method not in _DEFAULTS_ACCESSORS:
                line = text.count("\n", 0, m.start()) + 1
                unclassified.append(f"{name}:{line} {method}(…forKey:)")
                continue
            classify(name, text, m.start(), _argument(text, m.end()))
        for m in re.finditer(r"@?\bAppStorage\(", text):
            if in_comment(text, m.start()):
                continue
            i = m.end()
            while True:
                arg = _argument(text, i)
                if not arg.startswith(("wrappedValue:", "store:")):
                    break
                i = text.index(arg, i) + len(arg) + 1
            classify(name, text, m.start(), arg)
    return keys, dynamic, unclassified


def _listed(expr: str, entry: str) -> bool:
    """A bare name (``key``) covers itself only; a stem (``k.``, ``hashKey(``) what starts so."""
    return expr == entry if re.fullmatch(r"\w+", entry) else expr.startswith(entry)


class TestMacSweep:
    def _prefs(self) -> dict:
        return next(e for e in _entries() if e["id"] == "mac-preferences")

    def test_every_forkey_call_is_classified(self) -> None:
        _, _, unclassified = _swift_defaults_access()
        assert not unclassified, (
            "a forKey: call on a method the sweep doesn't know: add it to "
            f"_DEFAULTS_ACCESSORS or _NOT_DEFAULTS. {unclassified}"
        )

    def test_every_defaults_key_is_registered(self) -> None:
        prefs = self._prefs()
        keys, _, _ = _swift_defaults_access()
        unregistered = {
            k: sorted(v) for k, v in keys.items()
            if k not in prefs["keys"]
            and not any(fnmatch.fnmatchcase(k, fam) for fam in prefs["key_families"])
        }
        assert not unregistered, json.dumps(unregistered, indent=1)

    def test_every_runtime_built_key_is_listed_for_its_file(self) -> None:
        """A key built at runtime is allowed per file and per expression, with why."""
        variable = self._prefs()["variable_keys"]
        _, dynamic, _ = _swift_defaults_access()
        unknown = {
            expr: sorted(f for f in files if not any(
                _listed(expr, prefix) for prefix in variable.get(f, {})))
            for expr, files in dynamic.items()
        }
        unknown = {k: v for k, v in unknown.items() if v}
        assert not unknown, json.dumps(unknown, indent=1)

    def test_no_listed_key_or_variable_is_stale(self) -> None:
        prefs = self._prefs()
        keys, dynamic, _ = _swift_defaults_access()
        # A key reached through a variable (listed under variable_keys) is still a
        # literal somewhere in the source; one that is nowhere is stale.
        source = "\n".join(_swift_sources().values())
        stale_keys = sorted(k for k in set(prefs["keys"]) - set(keys) if f'"{k}"' not in source)
        stale_vars = [
            f"{f}: {prefix}"
            for f, prefixes in prefs["variable_keys"].items()
            for prefix in prefixes
            if not any(_listed(e, prefix) and f in files for e, files in dynamic.items())
        ]
        assert not stale_keys and not stale_vars, (stale_keys, stale_vars)

    def test_the_mac_sweep_sees_a_new_key(self) -> None:
        """Canary: the shapes the sweep once missed are seen."""
        keys, dynamic, _ = _swift_defaults_access()
        assert 'storageKey + ".id"' in dynamic  # AppStorage(...) built in an init, no @
        assert "analysisUsageDisplay" in keys  # an implicit-self accessor in an extension
        assert "lastCheck" not in keys and "k.lastCheck" in dynamic

    def test_every_support_file_is_registered(self) -> None:
        """File names the app joins onto a path, that look like a record it keeps."""
        names: set[str] = set()
        for text in _swift_sources().values():
            for m in re.finditer(r'appending(?:PathComponent|Component)?\(\s*"([^"\\]+)"', text):
                names.add(m.group(1).rsplit("/", 1)[-1])
        ours = {n for n in names if re.fullmatch(r"[\w.-]+\.(json|lock|pid|log|txt|db|plist)", n)}
        patterns = [p.rsplit("/", 1)[-1] for e in _entries() for p in e["paths"]]
        swift_exempt = _register()["swift_not_persisted"]
        unregistered = sorted(
            n for n in ours
            if not any(fnmatch.fnmatchcase(n, p) for p in patterns) and n not in swift_exempt
        )
        assert not unregistered, unregistered


# ── 4. Runtime sweep ─────────────────────────────────────────────────────────

_CUES = [
    ("Martin Storey", "Shall we start with the kiosk?"),
    ("Priya Nair", "Yes, I used it last week and got stuck at the basket."),
    ("Martin Storey", "Tell me what you were expecting there."),
    ("Priya Nair", "A button, honestly. There was nothing to press."),
] * 3


def test_an_analysis_and_a_serve_leave_only_registered_files(tmp_path: Path) -> None:
    """Run the real pipeline and a real serve start; every file left must be in the register."""
    from bristlenose.server.app import create_app
    from tests.conftest import AuthTestClient
    from tests.test_pipeline_platform_transcripts import pair_session, run_pipeline

    h = run_pipeline(
        tmp_path,
        lambda d, _i: [pair_session(d, 1, "interview-one", _CUES), pair_session(d, 2, "interview-two", _CUES)],
        output_name="bristlenose-output",  # as a real study's: serve tells its output folder by name
    )
    inputs_before = sorted(p.name for p in h.input_dir.iterdir())

    app = create_app(project_dir=h.output_dir)
    with AuthTestClient(app) as client:
        for route in ("sessions", "quotes", "dashboard", "info", "tapestry", "codebook"):
            client.get(f"/api/projects/1/{route}")
        client.get("/api/projects/1/transcripts/s1")
        client.get("/report/")
    app.state.db_factory.kw["bind"].dispose()

    written = sorted(
        p.relative_to(h.output_dir).as_posix() for p in h.output_dir.rglob("*") if p.is_file()
    )
    assert len(written) >= 25 and ".bristlenose/bristlenose.db" in written, written
    unregistered = [w for w in written if _owner(w, "output") is None]
    assert not unregistered, unregistered

    beside = sorted(
        p.relative_to(tmp_path).as_posix()
        for p in tmp_path.rglob("*")
        if p.is_file() and not p.is_relative_to(h.input_dir) and not p.is_relative_to(h.output_dir)
    )
    assert [b for b in beside if _owner(b, "output-parent") is None] == []
    # Bristlenose writes nothing into the folder of recordings.
    assert sorted(p.name for p in h.input_dir.iterdir()) == inputs_before
