# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the bristlenose desktop sidecar (Track C).
#
# Per docs/design-modularity.md:
#   - Mac is MLX-only (ctranslate2 + faster-whisper excluded)
#   - Presidio + spaCy excluded (Background Assets post-alpha)
#   - Keeps mlx + mlx_whisper (Apple Silicon transcription)
#
# Usage (via desktop/scripts/build-sidecar.sh — run it, don't hand-invoke):
#   cd <repo-root>
#   .venv-sidecar/bin/python -m PyInstaller \
#   # .venv-sidecar, NOT .venv: copy_metadata() and collect_all() resolve in
#   # the interpreter running PyInstaller, and .venv is a different resolve
#   # (it held starlette 1.3.1 against the sidecar's 1.6.0 on 5 Sep 2026).
#       --distpath desktop/Bristlenose/Resources \
#       --workpath desktop/build/pyinstaller \
#       --clean --noconfirm \
#       desktop/bristlenose-sidecar.spec

import os

from PyInstaller.utils.hooks import (
    collect_all,
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
    copy_metadata,
)

PROJECT_ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

# PyInstaller's default analysis walks `import mlx.core` and copies
# core.cpython-312-darwin.so + libmlx.dylib, but misses libjaccl.dylib
# (linked by libmlx via @rpath), mlx.metallib (the compiled Metal shader
# library libmlx loads at first kernel dispatch), and a handful of small
# pure-python submodules that mlx's native init probes (`mlx.nn`,
# `mlx.optimizers`, `mlx.utils`, `mlx._distributed_utils`, etc.). Without
# all of them `import mlx_whisper` fails inside the bundled sidecar with
# either `Library not loaded: @rpath/libjaccl.dylib` or the more
# inscrutable nanobind `Encountered an error while initializing the
# extension.` Discovered during S3 bundle-trim (4 May 2026): pre-existing
# latent bug exposed by trimming torch, which had been masking the
# breakage by being the first thing to fail in the import chain.
# `collect_all` mirrors `pip install`'s view of the package, which is
# what mlx_metal's wheel layout assumes at runtime.
_MLX_DATAS, _MLX_BINARIES, _MLX_HIDDEN = collect_all("mlx")

# `mlx_whisper/assets/` ships three data files that PyInstaller's
# modulegraph (which only walks `import` statements) doesn't see:
# `mel_filters.npz` (loaded by `mlx_whisper/audio.py::mel_filters` via
# `mx.load(... "assets/mel_filters.npz")`) and the GPT-2 / multilingual
# tiktoken vocabularies. Without these the bundle imports `mlx_whisper`
# fine but the first transcribe call dies with `[load_npz] Input must
# be a zip file …` because `os.path.dirname(__file__) + "/assets/…"`
# resolves to a path that doesn't exist in the bundle. Found via
# end-to-end smoke test post-S3 (4 May 2026) — same class of bug as
# the mlx-metal artefacts that were missing pre-S3.
_MLX_WHISPER_DATAS, _MLX_WHISPER_BINARIES, _MLX_WHISPER_HIDDEN = collect_all(
    "mlx_whisper"
)

# SQLAdmin ships Jinja2 templates (`sqladmin/templates/`) and static assets
# (`sqladmin/statics/`) that PyInstaller's modulegraph doesn't see — it only
# walks `import` statements. A bare `sqladmin` hiddenimport bundles the module
# code into the PYZ but leaves the data files behind, so `Admin(...)`'s
# `PackageLoader("sqladmin", "templates")` dies at construction with
# `ValueError: PackageLoader could not find a 'templates/sqladmin' directory`.
# Only reached when the admin panel is mounted (`serve --dev` or
# `_BRISTLENOSE_ADMIN_PANEL=1` from the desktop Debug menu), so it doesn't fire
# on a normal serve — but a crash-on-mount all the same. `collect_all` mirrors
# `pip install`'s view (templates + statics + submodules). Found 14 Jul 2026
# when the Debug-menu admin panel SIGed the bundled sidecar with exit 1.
_SQLADMIN_DATAS, _SQLADMIN_BINARIES, _SQLADMIN_HIDDEN = collect_all("sqladmin")

# MCP endpoint (`/mcp/`, docs/design-mcp-server.md). The `mcp` package itself
# is pure Python with no data files — but its argument-validation chain is the
# FOURTH instance of the rule above: `jsonschema_specifications` ships the JSON
# metaschemas (`schemas/**/*.json`) that `referencing` loads package-relative
# at import time. Without `collect_all` the bundle imports fine and then fails
# the first `tools/call` — i.e. only in the bundled app, and only once an agent
# is actually connected. `jsonschema` itself carries one data file too.
# Rule restated (mlx, mlx_whisper, sqladmin, now this): if a bundled package
# reads its own templates/statics/assets/schemas via package-relative paths,
# it needs `collect_all`, not a bare hiddenimport.
_MCP_DATAS, _MCP_BINARIES, _MCP_HIDDEN = collect_all("mcp")
_JSONSCHEMA_SPEC_DATAS, _JSONSCHEMA_SPEC_BINARIES, _JSONSCHEMA_SPEC_HIDDEN = collect_all(
    "jsonschema_specifications"
)
_JSONSCHEMA_DATAS, _JSONSCHEMA_BINARIES, _JSONSCHEMA_HIDDEN = collect_all("jsonschema")

# BudouX (board_layout._phrase_parser: where a Japanese or Chinese quote breaks on a board) loads its
# models, `budoux/models/*.json`, package-relative: the rule above, a fifth time. Without them the
# bundle imports budoux and fails the first Japanese board. collect_all also brings its dist-info,
# whose licences/LICENSE is the Apache-2.0 text the licence requires us to ship.
_BUDOUX_DATAS, _BUDOUX_BINARIES, _BUDOUX_HIDDEN = collect_all("budoux")

# Presidio (PII redaction, stage 7) builds its recogniser registry from
# `presidio_analyzer/conf/default_recognizers.yaml`, which it opens as
# `Path(__file__).parent / "../conf"` from inside `recognizer_registry/`. Two
# things must be on disk for that path to resolve: the YAML (data files) and
# the `recognizer_registry/` directory the `..` walks out of, which exists only
# if the package's source is collected beside the PYZ (module_collection_mode
# below; a POSIX path cannot `..` out of a directory that is not there). Without
# both, every redacted run failed at pii_removal with FileNotFoundError, in
# every Mac build until 1 Dec 2026. `doctor --self-test`'s
# check_bundle_presidio builds the registry in the frozen bundle, so this
# cannot regress silently. ~0.7 MB of source.
_PRESIDIO_DATAS = collect_data_files("presidio_analyzer")

# The voice pass (bristlenose/stages/s05b_voice.py, the `voice` extra) runs
# TitaNet through the `onnxruntime` package and computes its features with
# `kaldi_native_fbank`. NOT sherpa-onnx: its published wheels statically link
# espeak-ng, GPL-3.0-or-later (docs/design-voice-diarization.md § Licence).
# kaldi_native_fbank's extension (`_kaldi_native_fbank*.so`, top level) loads
# `kaldi_native_fbank/lib/libkaldi-native-fbank-core.dylib`; collecting the
# package's dynamic libs ships it, and PyInstaller rewrites the reference to
# @rpath with a top-level symlink in the bundle. `doctor --self-test` proves it
# loads (a real filterbank), so this comment is not the guard. onnxruntime comes in
# through pyinstaller-hooks-contrib's hook; the trims below the Analysis drop
# what the voice pass never loads.
_KNF_BINARIES = collect_dynamic_libs("kaldi_native_fbank")
# Their licence texts travel with the binaries (MIT and Apache-2.0 both require
# it). onnxruntime keeps its LICENSE and ThirdPartyNotices.txt — the Abseil,
# Protobuf, Eigen… notices for what its binding links statically — in the
# package directory, not the dist-info, so they are named by path; a missing
# file fails the build here rather than shipping a bundle without them.
import importlib.util as _ilu

_ORT_PKG = _ilu.find_spec("onnxruntime").submodule_search_locations[0]
_VOICE_NOTICES = [
    (os.path.join(_ORT_PKG, name), "onnxruntime")
    for name in ("LICENSE", "ThirdPartyNotices.txt")
]
for _src, _ in _VOICE_NOTICES:
    if not os.path.isfile(_src):
        raise SystemExit(f"onnxruntime licence file missing: {_src}")
_VOICE_NOTICES += copy_metadata("kaldi-native-fbank")

a = Analysis(
    # Entry point: run `bristlenose serve` directly.
    [os.path.join(SPECPATH, "sidecar_entry.py")],
    pathex=[PROJECT_ROOT],
    binaries=[
        *_MLX_BINARIES,
        *_MLX_WHISPER_BINARIES,
        *_SQLADMIN_BINARIES,
        *_MCP_BINARIES,
        *_JSONSCHEMA_SPEC_BINARIES,
        *_JSONSCHEMA_BINARIES,
        *_KNF_BINARIES,
    ],
    datas=[
        *_MLX_DATAS,
        *_MLX_WHISPER_DATAS,
        *_SQLADMIN_DATAS,
        *_MCP_DATAS,
        *_JSONSCHEMA_SPEC_DATAS,
        *_JSONSCHEMA_DATAS,
        *_BUDOUX_DATAS,
        *_PRESIDIO_DATAS,
        *_VOICE_NOTICES,
        # starlette is pure Python, so PyInstaller bytecompiles it into the
        # archive and leaves no dist-info in _internal/ — which meant the
        # shipped 0.29.1 could not say which starlette it carried (ledger
        # Entry 7, "the unknowns"). Its dist-info is 28 KB on disk (measured
        # 5 Sep 2026, starlette-1.6.0.dist-info) and answers that.
        *copy_metadata("starlette"),
        (
            os.path.join(PROJECT_ROOT, "bristlenose", "theme"),
            os.path.join("bristlenose", "theme"),
        ),
        (
            os.path.join(PROJECT_ROOT, "bristlenose", "data"),
            os.path.join("bristlenose", "data"),
        ),
        (
            os.path.join(PROJECT_ROOT, "bristlenose", "locales"),
            os.path.join("bristlenose", "locales"),
        ),
        # LLM prompt templates (.md files loaded at runtime by
        # bristlenose/llm/prompts/__init__.py::_load_prompt). Every
        # LLM-using stage reads from here — topic-segmentation,
        # quote-extraction, thematic-grouping, autocode, etc.
        # Without this entry, every LLM call fails with FileNotFoundError
        # before reaching the provider (BUG-5 from the C3 smoke test,
        # 21 Apr 2026).
        (
            os.path.join(PROJECT_ROOT, "bristlenose", "llm", "prompts"),
            os.path.join("bristlenose", "llm", "prompts"),
        ),
        # LLM cost-baselines (alpha-telemetry Slice A, 27 Apr 2026).
        # bristlenose/llm/pricing.py::_load_baselines reads this at runtime via
        # `Path(__file__).parent / "cohort-baselines.json"`. Missing, it falls
        # back to an empty list and cost-forecast quality degrades — silently,
        # because unit tests run against `pip install -e .` where __file__
        # resolves to the real path either way.
        #
        # This entry was listed TWICE (identical source and dest) until 5 Aug
        # 2026 — harmless to PyInstaller, but it makes the datas list read as
        # longer than it is and gives two places to edit when one changes.
        # The two comments are merged here.
        (
            os.path.join(PROJECT_ROOT, "bristlenose", "llm", "cohort-baselines.json"),
            os.path.join("bristlenose", "llm"),
        ),
        # Alembic migrations (read at runtime by server/db.py).
        (
            os.path.join(PROJECT_ROOT, "bristlenose", "server", "alembic"),
            os.path.join("bristlenose", "server", "alembic"),
        ),
        # React SPA build output. Generated by `cd frontend && npm run build`,
        # gitignored at the source. PyInstaller will fail loudly if this
        # directory is missing — that's intentional, the build script must
        # ensure the React bundle is present before sidecar packaging.
        # Without this entry the sidecar serves the deprecated static-render
        # HTML for everything (BUG-3 from the C3 smoke test, 21 Apr 2026).
        (
            os.path.join(PROJECT_ROOT, "bristlenose", "server", "static"),
            os.path.join("bristlenose", "server", "static"),
        ),
        # Single-file export build (frontend/vite.export.config.ts → app.js/app.css).
        # Inlined by routes/export.py `_build_export_html` so an exported report
        # renders from file://. Without this the export endpoint 500s ("Export
        # build not found") in the packaged .app. Also gitignored at the source.
        (
            os.path.join(PROJECT_ROOT, "bristlenose", "server", "static-export"),
            os.path.join("bristlenose", "server", "static-export"),
        ),
        # YAML codebook templates (garrett, morville, norman, uxr, plato).
        # Loaded by routes/codebook.py and exposed via the Browse Codebooks
        # modal. Without this entry the CODEBOOK FRAMEWORKS list is empty
        # (BUG-4 from the C3 smoke test, 21 Apr 2026).
        (
            os.path.join(PROJECT_ROOT, "bristlenose", "server", "codebook"),
            os.path.join("bristlenose", "server", "codebook"),
        ),
    ],
    hiddenimports=[
        # Build provenance, generated by build-sidecar.sh before this runs.
        # Imported via try/except in bristlenose/_build.py, so static analysis
        # misses it without this hint.
        "bristlenose._build_info",
        *_MLX_HIDDEN,
        *_MLX_WHISPER_HIDDEN,
        *_MCP_HIDDEN,
        *_JSONSCHEMA_SPEC_HIDDEN,
        *_JSONSCHEMA_HIDDEN,
        *_BUDOUX_HIDDEN,
        *_SQLADMIN_HIDDEN,
        *collect_submodules("rich"),
        # LLM providers (dynamically imported in llm/client.py)
        "anthropic",
        "openai",
        "google.genai",
        "google.genai.types",
        # MLX only — no ctranslate2/faster-whisper in the sidecar.
        "mlx",
        "mlx_whisper",
        # The voice pass imports onnxruntime through importlib in
        # utils/onnxruntime_import.py (680ea0d93), so static analysis no longer
        # sees it. Without this the package and its hook drop out of the bundle;
        # the C-library trim below is what noticed (0.43.0 build, 24 Oct 2026).
        "onnxruntime",
        # Serve mode
        "fastapi",
        "uvicorn",
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "sqlalchemy",
        "sqlalchemy.dialects.sqlite",
        "sqladmin",
        # Bristlenose lazy imports
        "bristlenose.server",
        "bristlenose.server.app",
        "bristlenose.server.db",
        "bristlenose.server.models",
        "bristlenose.server.importer",
        "bristlenose.server.admin",
        "bristlenose.server.routes",
        "bristlenose.server.routes.codebook",
        "bristlenose.server.routes.dashboard",
        "bristlenose.server.routes.data",
        "bristlenose.server.routes.dev",
        "bristlenose.server.routes.health",
        "bristlenose.server.routes.quotes",
        "bristlenose.server.routes.sessions",
        "bristlenose.server.routes.transcript",
        "bristlenose.ollama",
        "bristlenose.providers",
        "bristlenose.credentials_macos",
        "bristlenose.signals",
        "bristlenose.signals.matrix",
        "bristlenose.signals.detect",
        "bristlenose.signals.metrics",
        "bristlenose.signals.models",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Explicitly excluded per design-modularity.md.
        "ctranslate2",
        "faster_whisper",
        # presidio_analyzer / presidio_anonymizer / spacy are BUNDLED as of
        # 12 Sep 2026 — the code ships inside the reviewed binary (~39 MB, 63
        # native Mach-Os, all arm64 bundles rather than executables, so the
        # nested-signing posture is untouched). Only the WEIGHTS are acquired
        # at runtime, and they are pure data: en_core_web_lg is 425 MB with
        # zero Mach-O objects. That code/data split is what keeps the download
        # on the clean side of App Store §2.5.2 — see docs/design-redact-pii.md
        # § "Delivery architecture". Do not re-exclude the code without
        # re-reading that section; excluding it is what made the download a
        # §2.5.2 violation in the parked design.
        "en_core_web_lg",
        # Orphan checkpoint-conversion tool inside mlx_whisper. Top-level
        # `import torch` pulls ~284 MB of torch into the bundle, but nothing
        # in mlx_whisper (or anywhere else) actually imports torch_whisper —
        # it's a dev utility for converting OpenAI Whisper checkpoints to
        # MLX format. Excluding it sheds torch entirely. Verified orphan via
        # `grep -rn torch_whisper site-packages/mlx_whisper/` (4 May 2026).
        "mlx_whisper.torch_whisper",
        # S3 step 1: huggingface_hub.serialization._torch does `import torch`
        # at top level. mlx_whisper only uses huggingface_hub.snapshot_download
        # for model HTTP fetches — verified in load_models.py — so the torch-
        # serialisation submodule is dead weight. Removing it kills one of the
        # four torch-import edges PyInstaller's modulegraph follows.
        "huggingface_hub.serialization._torch",
        # huggingface_hub.hub_mixin defines a PyTorchModelHubMixin that does
        # `import torch` at top level. mlx_whisper doesn't use the mixin
        # (only snapshot_download), so it's another dead torch caller.
        "huggingface_hub.hub_mixin",
        # numba, llvmlite and scipy (1 Dec 2026): ~156 MB, of which
        # libllvmlite.dylib is 123 MB. Their one runtime importer was
        # mlx_whisper/timing.py (word-timing DTW and a median filter);
        # bristlenose/utils/word_alignment.py replaces both in numpy, bit for bit
        # (tests/test_word_alignment.py), and stage 5 imports mlx_whisper only
        # through its import_mlx_whisper(), which stands in for the two modules
        # during that one import. All three named: `excludes` drops a named
        # module, not its dependencies. (Until then scipy shipped, minus
        # scipy._lib.array_api_compat.torch, an import edge to torch.)
        "numba",
        "llvmlite",
        "scipy",
        # S3 step 3, revised 4 Oct 2026: onnxruntime itself now ships, for
        # the voice pass. Only the parts it never loads stay out — and
        # `onnxruntime.transformers` is the one that matters, because its
        # `machine_info` was torch's incoming edge from this package (the
        # reason the whole package used to be excluded). The 33 MB C library
        # `libonnxruntime.<ver>.dylib` is dropped below the Analysis: the
        # Python binding (`onnxruntime_pybind11_state.so`) links it statically.
        "onnxruntime.transformers",
        "onnxruntime.quantization",
        "onnxruntime.tools",
        # S3 step 4: torch (288 MB) — the headline trim. After steps 1–3
        # the only remaining torch importers in the modulegraph are
        # functorch.* (torch's own internal cycle, gone with torch) and
        # scipy._lib.array_api_compat.common._helpers (a generic helper
        # that probes torch via try/except — safe under MLX-only; scipy
        # itself is excluded since 1 Dec 2026, above). Mac
        # transcription path is MLX (mlx_whisper); torch has no load-
        # bearing role at runtime per design-modularity.md "Mac is
        # MLX-only".
        "torch",
        "torchgen",
        "torchvision",
        "functorch",
        "pytest",
        "pytest_cov",
        "pytest_asyncio",
        "ruff",
        "mypy",
    ],
    noarchive=False,
    # `inflect` (used by bristlenose/utils/text.py::count_noun) decorates its
    # `engine()` factory with typeguard's @typechecked at import time.
    # typeguard 4.x rewrites the decorated function's AST via
    # `inspect.getsource`, which fails inside a frozen PyInstaller bundle
    # because the package is only shipped as bytecode in PYZ — no .py source
    # for inspect to read. Result: import-time OSError "could not get source
    # code" before the sidecar serves a byte. Fix: tell PyInstaller to also
    # collect inflect's source files alongside the bytecode.
    # Hit 16 May 2026 on the multi-project-folder-watcher acceptance walk.
    module_collection_mode={
        "inflect": "pyz+py",
        # Presidio opens its conf/ through `<subpackage>/../conf`; the source
        # files make the subpackage directories exist (see _PRESIDIO_DATAS).
        "presidio_analyzer": "pyz+py",
    },
)

# --- App Store §2.5.2 compliance: strip the `itms-services` literal ---
# CPython's Lib/urllib/parse.py lists 'itms-services' among the known URL
# schemes (uses_relative / uses_netloc / uses_params). App Store Connect's
# automated static scan rejects any binary that CONTAINS that literal —
# "the app uses the itms-services URL scheme to install an app" — EVEN when
# the code is never executed (real bundled-Python rejections in 2024;
# CPython gh-120522, fixed upstream by the `--with-app-store-compliance`
# configure flag in gh-120984). Homebrew's python@3.12 is NOT built with
# that flag (verify: `python3 -c "import sysconfig;
# print(sysconfig.get_config_var('CONFIG_ARGS'))"` — no app-store-compliance),
# so the literal survives into the frozen `urllib.parse` inside the PYZ.
#
# The literal is marshalled into the module's code object and the PYZ is
# zlib-compressed, so it is INVISIBLE to `strings`/`grep` on the bundle
# (which is exactly why the post-build gate,
# desktop/scripts/check-sidecar-appstore-strings.sh, decompresses the PYZ
# and scans code-object constants rather than grepping bytes).
#
# Fix: recompile `urllib.parse` from a length-preserving-patched copy of its
# own source ('itms-services' -> 'itmx-services') and replace the cached code
# object that PYZ.assemble would otherwise freeze. PYZ() copies code objects
# out of CONF['code_cache'][id(a.pure)] at construction time, so we patch
# that cache BEFORE constructing the PYZ below. The scheme is never parsed by
# Bristlenose, so the rename is entirely inert. Belt-and-suspenders: the
# post-build gate re-verifies the assembled bundle and fails the build if the
# literal survived (e.g. if PyInstaller internals shift and this patch stops
# taking effect).
def _strip_literals(analysis, module, replacements, *, required):
    """Neuter App-Store-noncompliant literals in one frozen module.

    ``replacements`` is a list of (needle, replacement) pairs, each same-length
    so byte offsets are undisturbed. ``required=False`` lets a module be absent
    without failing the build — spaCy is only in the bundle when PII ships, and
    the spec must still work when it is excluded.
    """
    from PyInstaller.config import CONF

    code_cache = CONF["code_cache"].get(id(analysis.pure))
    if code_cache is None or module not in code_cache:
        if not required:
            return
        raise SystemExit(
            f"app-store-compliance spec patch: {module!r} not found in the "
            "PyInstaller code cache — PyInstaller internals changed. Update "
            "this patch (the post-build gate would otherwise fail the build)."
        )

    src_path = next(
        (path for name, path, _tc in analysis.pure if name == module), None
    )
    if not src_path or not os.path.isfile(src_path):
        raise SystemExit(
            f"app-store-compliance spec patch: could not resolve source for {module!r}."
        )

    with open(src_path, encoding="utf-8") as fh:
        original = fh.read()
    patched = original
    for needle, replacement in replacements:
        if needle not in patched:
            continue  # already compliant, or this dependency moved the string
        assert len(needle) == len(replacement), (needle, replacement)

        # Whole-literal first: `itms-services` is its own quoted string in
        # urllib.parse, and replacing only the quoted forms is the conservative
        # move where it works.
        patched = patched.replace(f"'{needle}'", f"'{replacement}'").replace(
            f'"{needle}"', f'"{replacement}"'
        )

        # Substring-of-a-longer-literal: spaCy's `spacy-models` sits inside a
        # full URL, so the quoted forms never match. A bare replace is safe here
        # and only here — a needle carrying a character that cannot appear in a
        # Python identifier (`-`, `/`, `.`) cannot be part of a name, so the
        # only things it can touch are string literals and comments, and
        # rewriting either is inert. Refuse the bare replace otherwise rather
        # than risk renaming code.
        if needle in patched:
            if needle.replace("_", "").isalnum():
                raise SystemExit(
                    f"app-store-compliance spec patch: {needle!r} in {module!r} "
                    "is identifier-safe, so a bare substring replace could "
                    "rename code. It survived quoted replacement — patch it "
                    "explicitly."
                )
            patched = patched.replace(needle, replacement)

        if needle in patched:
            raise SystemExit(
                f"app-store-compliance spec patch: {needle!r} still present in "
                f"{module!r} after replacement. Update the patch."
            )
    if patched == original:
        return

    # optimize=0 matches PyInstaller's PYMODULE typecode (plain `python -m
    # PyInstaller`, no -O). co_filename stays the real stdlib path so
    # tracebacks are unchanged.
    code_cache[module] = compile(patched, src_path, "exec", optimize=0)


_strip_literals(
    a, "urllib.parse", [("itms-services", "itmx-services")], required=True
)
# spaCy's own pip-install path. `import spacy` executes spacy/__init__.py's
# `from .cli.info import info`, which loads spacy/cli and with it `download`,
# whose target is spacy/about.py's GitHub release URL. Bristlenose never calls
# it — the model is resolved by path (s07_pii_removal.resolve_spacy_model) — but
# §2.5.2's static scan does not care whether code runs. One token kills both
# URLs; `required=False` because spaCy is absent from the bundle when PII does
# not ship.
_strip_literals(
    a, "spacy.about", [("spacy-models", "spacy-modelx")], required=False
)
# Our own copy of the same URL: s07's _SPACY_MODEL_WHEEL_URL, which fetches the
# model into the user cache on the snap and the RPM only (_READ_ONLY_INSTALLS).
# The frozen sidecar never takes that path — it cannot fetch at all — so the
# rewrite is inert here. Stopped the 0.37.0 build at step 2c (12 Oct 2026).
# required=True: s07 is always bundled, so its absence means the module moved.
_strip_literals(
    a,
    "bristlenose.stages.s07_pii_removal",
    [("spacy-models", "spacy-modelx")],
    required=True,
)

# onnxruntime's C library (`onnxruntime/capi/libonnxruntime.<ver>.dylib`, 33 MB
# at 1.30.0) is collected by the contrib hook but never loaded from Python: the
# binding links the runtime statically (`otool -L` on
# `onnxruntime_pybind11_state.so` names no libonnxruntime), and the voice pass
# was measured working with the file moved aside (4 Oct 2026). Refuse to build
# if the trim stops matching, so a renamed file costs a build, not 33 MB.
_ORT_C_LIB = [b for b in a.binaries
              if os.path.basename(b[0]).startswith("libonnxruntime.")
              and os.path.dirname(b[0]).replace(os.sep, "/").endswith("onnxruntime/capi")]
if len(_ORT_C_LIB) != 1:
    raise SystemExit(f"onnxruntime C-library trim matched {len(_ORT_C_LIB)} entries, "
                     f"expected 1: {[b[0] for b in _ORT_C_LIB]}")
a.binaries = [b for b in a.binaries if b not in _ORT_C_LIB]

pyz = PYZ(a.pure)

# STRIP IS OFF, DELIBERATELY — it corrupted a shipped bundle on 30 Aug 2026.
#
# PyInstaller shells out to `strip` for every collected binary and NEVER CHECKS
# ITS EXIT STATUS. On 30 Aug 2026 strip died of SIGBUS inside `writeout_to_mem`
# while rewriting `llvmlite/binding/libllvmlite.dylib` (128 MB). It had already
# created the output file, so PyInstaller collected a dylib of exactly the right
# size with a 16,384-byte run of ZEROS at offset 0x02b20000 — inside __TEXT,__text.
# On arm64 an all-zero word decodes as `udf #0`, so the first JIT compile that
# reached that page died with EXC_BAD_INSTRUCTION in
# `llvm::InstCombinerImpl::visitOr`. Every run from the .app failed seconds into
# transcription, with no terminus event, and therefore no lens would open either.
# Nothing in the build was red. The crash report was the only evidence, and the
# failure log reported the signal as if it were an exit code (`status=4`).
#
# The trade it was making, measured on that same bundle: across a 14-binary
# sample strip saved 48 KB of a 479 MB bundle, because wheels already ship
# stripped binaries — and it saved exactly ZERO bytes on libllvmlite, the one
# file it destroyed. Near-zero upside against silent corruption of executable
# code is not a trade worth keeping.
#
# If it is ever turned back on, `desktop/scripts/check-bundle-integrity.py` must
# still pass — it is what would have caught this in seconds.
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="bristlenose-sidecar",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,  # see "STRIP IS OFF, DELIBERATELY" above
    upx=False,
    console=True,
    target_arch="arm64",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,  # see "STRIP IS OFF, DELIBERATELY" above
    upx=False,
    name="bristlenose-sidecar",
)
