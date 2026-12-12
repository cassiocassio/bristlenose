#!/usr/bin/env bash
# Build the bristlenose desktop sidecar via PyInstaller (Track C), PER-LAYER
# INCREMENTAL: each layer (Frontend / Venv / PyInstaller) rebuilds only when its
# own inputs changed, so a Swift-only or one-line-Python iteration doesn't pay the
# from-scratch venv-recreate cost. `--force` reproduces the original always-full
# behaviour (and is what build-all.sh / release uses).
#
# Produces a --onedir bundle at desktop/Bristlenose/Resources/bristlenose-sidecar/.
# Signing is a separate step (sign-sidecar.sh / sign-ffmpeg.sh); the orchestrator
# is ensure-sidecar.sh. See docs/design-desktop-build-orchestration.md.
#
# CORE PRINCIPLE (from review): stamps attest INPUTS; every skip path also makes
# an OUTPUT-side check the stamp can't fake (built artefact present + non-empty).
# A frontend rebuild forces a PyInstaller rebuild (the bundle's baked static/ is a
# copy, not a live reference) — closing the "static/ wiped, stamp still green" hole.
#
# Layers + their stamps:
#   F  frontend   → bristlenose/server/static/.frontend-stamp   (frontend_source_hash)
#   V  venv       → .venv-sidecar/.deps-stamp + .deps-ok         (pyproject + pip freeze)
#   P  pyinstaller→ <bundle>/.source-stamp                       (sidecar_source_hash)
#
# Usage: build-sidecar.sh [--force] [--deps-only] [--dry-run]
#   --force      rebuild every layer from scratch (original behaviour; release uses this)
#   --deps-only  re-resolve layer V ONLY — recreate .venv-sidecar against live
#                PyPI exactly as --force does, and skip F and P entirely. For
#                preflight: the release lanes force a live re-resolve at build
#                time, so a preflight that reads the venv as it stands is blind
#                to the drift the release itself causes (four occurrences:
#                release-log 0.27.0 #5, 0.30.0 #2, 0.31.0 #3, 0.31.1). This
#                makes the closure preflight measures the closure the lane will
#                build from, without paying for the frontend, the freeze or the
#                signing that --force also does.
#   --dry-run    report what WOULD rebuild and why; do no work; exit 0
#
# Prerequisites: the .tool-versions python + Node 24 on PATH; frontend deps installed.
# The dedicated .venv-sidecar carries only .[serve,apple,desktop,mcp,voice] so
# contributor packages never reach PyInstaller's analysis.

set -euo pipefail

FORCE=0
DEPS_ONLY=0
DRY_RUN=0
KEEP_VENV=0
for arg in "$@"; do
    case "$arg" in
        --force)     FORCE=1 ;;
        --deps-only) DEPS_ONLY=1 ;;
        --keep-venv) KEEP_VENV=1 ;;
        --dry-run)   DRY_RUN=1 ;;
        *) echo "error: unknown argument: $arg (expected --force / --deps-only / --keep-venv / --dry-run)" >&2; exit 2 ;;
    esac
done
[ "$FORCE" = 1 ] && [ "$DEPS_ONLY" = 1 ] && {
    echo "error: --force and --deps-only are contradictory (one rebuilds every layer, the other only V)" >&2
    exit 2
}

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
DESKTOP_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
ROOT="$(cd "$DESKTOP_DIR/.." && pwd)"

# One sidecar build per checkout (sidecar-lock.sh). Under ensure-sidecar.sh this
# passes straight through (the parent holds it); run by hand, or as --deps-only
# from check-release-ready.sh (it recreates .venv-sidecar, which a running build
# reads), it waits for any other build. A dry run writes nothing.
. "$SCRIPT_DIR/sidecar-lock.sh"
if [ "$DRY_RUN" = 0 ]; then
    sidecar_lock_acquire "build-sidecar.sh $*" || exit 1
    trap 'sidecar_lock_release' EXIT
fi

# The interpreter is DERIVED from .tool-versions, not spelled here. It used to
# be a literal `python3.12` in three places, which is a pin that cannot fail
# loudly: move .tool-versions to 3.13 and this script goes on building a 3.12
# sidecar, silently, because the only check was "does python3.12 exist". The
# bundle is what ships, so that drift reaches users while every local venv check
# stays green. Matters on 1 Nov 2026, when the floor moves.
PY_PIN="$(sed -n 's/^python *//p' "$ROOT/.tool-versions" | cut -d. -f1,2)"
if [ -z "$PY_PIN" ]; then
    echo "error: could not read the python pin from $ROOT/.tool-versions" >&2
    exit 1
fi
PY_PIN_BIN="python${PY_PIN}"
SIDECAR_VENV="$ROOT/.venv-sidecar"
PYTHON="$SIDECAR_VENV/bin/python"
SPEC="$DESKTOP_DIR/bristlenose-sidecar.spec"
DIST="$DESKTOP_DIR/Bristlenose/Resources"
WORK="$DESKTOP_DIR/build/pyinstaller"
BUNDLE="$DIST/bristlenose-sidecar"
FRONTEND_DIR="$ROOT/frontend"
STATIC_DIR="$ROOT/bristlenose/server/static"

FRONTEND_STAMP="$STATIC_DIR/.frontend-stamp"
DEPS_STAMP="$SIDECAR_VENV/.deps-stamp"
DEPS_OK="$SIDECAR_VENV/.deps-ok"
# Which release run last resolved this venv against the live index. Written
# beside the deps stamp, inside the venv, so it cannot outlive the closure it
# describes. See the --keep-venv block below for why a RUN rather than a clock.
RESOLVED_FOR="$SIDECAR_VENV/.resolved-for"

_say() { echo "==> $*"; }
_layer() { echo "    [$1] $2"; }   # e.g. _layer F "REBUILD — frontend source moved"

# Robust recursive delete for large trees on a Spotlight-indexed volume (rm races
# mdworker/fseventsd → ENOTEMPTY). Rename out of the way (atomic), then rm with
# retries; sweep orphans a prior failed run left.
robust_rmrf() {
    local target="$1"
    rm -rf "${target}".delete-* 2>/dev/null || true
    [ -e "$target" ] || return 0
    local trash="${target}.delete-$$"
    mv "$target" "$trash" 2>/dev/null || trash="$target"
    local n
    for n in 1 2 3 4 5; do
        rm -rf "$trash" 2>/dev/null && return 0
        sleep 1
    done
    rm -rf "$trash" || echo "warning: could not fully remove $trash (left for next run)" >&2
}

# ---------------------------------------------------------------------------
# Preconditions — run UNCONDITIONALLY, before any skip decision (a missing tool
# must be a loud error, never a quiet skip). Per review finding 6.
# ---------------------------------------------------------------------------
# Xcode build phases run with a stripped PATH (/usr/bin:/bin:/usr/sbin:/sbin +
# the developer dir) that omits whatever toolchain installs the pinned python / node —
# so these resolve in a login shell but not when ensure-sidecar.sh calls us from
# the "Ensure Sidecar Fresh" build phase. We RESPECT an already-resolvable tool
# (a correctly-configured PATH wins untouched) and only fall back to this
# project's documented Mac toolchain — the Homebrew prefix (.tool-versions /
# desktop/CLAUDE.md) — when the tool is missing. A contributor on a different
# toolchain (mise/asdf/pyenv/python.org) just needs that python + node on
# the build's PATH; we never override it. Not a universal resolver by design —
# the loud errors below tell a non-Homebrew setup exactly what to do.
if ! command -v "$PY_PIN_BIN" >/dev/null 2>&1; then
    for _brew_bin in /opt/homebrew/bin /usr/local/bin; do
        [ -d "$_brew_bin" ] && PATH="$_brew_bin:$PATH"
    done
fi
# node@24 is keg-only on Homebrew (never in the prefix bin above), so it needs
# its own keg prepend — again only when npm isn't already resolvable.
if ! command -v npm >/dev/null 2>&1 && [ -d /opt/homebrew/opt/node@24/bin ]; then
    PATH="/opt/homebrew/opt/node@24/bin:$PATH"
fi
if ! command -v npm >/dev/null 2>&1; then
    echo "error: npm/node not found on PATH. This project pins node 24 (.tool-versions)." >&2
    echo "       Install it (brew install node@24) or put your node 24 bin on the build's PATH." >&2
    exit 1
fi
if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
    echo "error: frontend/node_modules missing — (cd frontend && npm ci --legacy-peer-deps)" >&2
    exit 1
fi
if ! command -v "$PY_PIN_BIN" >/dev/null; then
    echo "error: $PY_PIN_BIN not found on PATH. This project pins python $PY_PIN (.tool-versions)." >&2
    echo "       Install it (brew install python@$PY_PIN) or put your $PY_PIN_BIN on the build's PATH." >&2
    echo "       (Xcode build phases use a stripped PATH; this script falls back to the Homebrew prefix.)" >&2
    exit 1
fi

# shellcheck source=sidecar-source-hash.sh
. "$SCRIPT_DIR/sidecar-source-hash.sh"

FRONTEND_HASH="$(frontend_source_hash "$ROOT")"
SOURCE_HASH="$(sidecar_source_hash "$ROOT")"
# When the snapshot above was taken — the race gate at the tail re-reads the tree
# and reports this window's width if the source moved underneath the build.
SOURCE_HASH_EPOCH="$(date +%s)"
# An empty/malformed hash must NEVER resolve to "skip" — fail loud (finding 6).
for h in "$FRONTEND_HASH" "$SOURCE_HASH"; do
    case "$h" in
        [0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]*) : ;;
        *) echo "error: empty/malformed source fingerprint ('$h') — aborting rather than skipping" >&2; exit 1 ;;
    esac
done

# Deps fingerprint for the V gate: pyproject content + the ACTUALLY-installed
# package set. Catches a half-installed venv and a manual change; a transitive
# republish within the same >= floor is the documented residual that release
# --force covers. Only called when the venv exists.
#
# `--exclude-editable` is load-bearing, not tidying. In a git checkout pip renders
# the editable self-install as
#     -e git+https://github.com/…/bristlenose.git@<HEAD-sha>#egg=bristlenose
# — i.e. the fingerprint embedded the CURRENT COMMIT. Every commit, including a
# docs-only one, therefore invalidated V and recreated the venv (~2 min, and V
# cascades a P rebuild): 130 rebuilds vs 131 skips across the run log, for a gate
# meant to fire only when deps move. Since commit-then-build is the normal rhythm,
# the incremental design only paid off when you built twice without committing.
# Excluding it costs nothing the gate doesn't already hold: bristlenose's own code
# is covered by sidecar_source_hash, its declared deps + extras by the pyproject
# hash on the line below, a hand-installed package still shows among the other
# ~129 entries, and an editable→wheel switch still appears (a non-editable install
# isn't excluded). The whole gate retires at docs/design-dev-environment.md
# Phase 3, where `uv sync --check` subsumes both this fingerprint and .deps-ok.
# Fixed 5 Aug 2026.
# The extras the sidecar venv installs. Named once, and hashed into the deps
# fingerprint: as a bare literal on the pip line, adding an extra here and
# nowhere else changed nothing the fingerprint saw, so an incremental build
# kept the old venv and silently shipped without it (found in review, 4 Oct 2026).
SIDECAR_EXTRAS="serve,apple,desktop,mcp,voice"

# MLX is built per macOS. pip takes the newest tag the BUILD HOST accepts, so a macOS 27
# build machine shipped the macosx_26_0 wheels (minos 26.2) in an app whose floor is 15.0,
# and on a clean macOS 15.7.7 guest the first `import mlx_whisper` aborted in
# mlx::core::metal::Device::Device() (30 Oct 2026): the launch probe, every Retry and `run`
# died with it. Both packages are therefore re-fetched at the app's floor, at the version
# the resolver chose. Same floor as check-deployment-floors.sh's EXPECT_APP.
MLX_FLOOR_PLATFORM="macosx_15_0_arm64"

# The wheel Tags the venv holds for mlx and mlx-metal. `pip freeze` carries versions only,
# so without this an existing venv holding the 26 wheels fingerprints as unchanged and the
# floor build would never apply on a warm machine.
_mlx_wheel_tags() {
    "$PYTHON" - <<'PYEOF'
from importlib.metadata import PackageNotFoundError, distribution
for name in ("mlx", "mlx-metal"):
    try:
        text = distribution(name).read_text("WHEEL") or ""
    except PackageNotFoundError:
        print(f"{name}=absent")
        continue
    print(name, *sorted(ln for ln in text.splitlines() if ln.startswith("Tag:")))
PYEOF
}

_deps_fingerprint() {
    { echo "extras=$SIDECAR_EXTRAS"; echo "mlx_floor=$MLX_FLOOR_PLATFORM"; _mlx_wheel_tags
      shasum -a 256 "$ROOT/pyproject.toml"; "$PYTHON" -m pip freeze --exclude-editable; } \
        | shasum -a 256 | cut -d ' ' -f1
}

# Replace mlx + mlx-metal with their MLX_FLOOR_PLATFORM wheels (same version). Fails the
# build when either is missing from the index: a version with no floor wheel must stop the
# release, not quietly ship the host's.
_pin_mlx_to_floor() {
    local ver tmp pyver abi
    ver="$("$PYTHON" -c 'from importlib.metadata import version; print(version("mlx"))' 2>/dev/null)" \
        || { echo "error: mlx is not installed in the sidecar venv (the 'apple' extra)." >&2; exit 1; }
    tmp="$(mktemp -d)"
    pyver="$("$PYTHON" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
    abi="cp${pyver/./}"
    _say "MLX $ver -> $MLX_FLOOR_PLATFORM wheels"
    if ! "$PYTHON" -m pip download $cache_bypass --quiet --no-deps --only-binary=:all: \
            --platform "$MLX_FLOOR_PLATFORM" --python-version "$pyver" \
            --implementation cp --abi "$abi" "mlx==$ver" "mlx-metal==$ver" -d "$tmp"; then
        echo "error: no $MLX_FLOOR_PLATFORM wheels for mlx==$ver / mlx-metal==$ver on the index." >&2
        echo "       pip matches that exact tag. A release that publishes only an older (macosx_14_0)" >&2
        echo "       and a newer (macosx_26_0) wheel needs MLX_FLOOR_PLATFORM lowered to that older tag," >&2
        echo "       never the host's newer wheels: the app's floor is macOS 15." >&2
        rm -rf "$tmp"; exit 1
    fi
    "$PYTHON" -m pip install $cache_bypass --quiet --force-reinstall --no-deps "$tmp"/*.whl \
        || { rm -rf "$tmp"; exit 1; }
    rm -rf "$tmp"
}

# ---------------------------------------------------------------------------
# Layer F — frontend (npm run build → bristlenose/server/static/)
# ---------------------------------------------------------------------------
frontend_rebuilt=0
need_f=0; f_reason=""
if [ "$DEPS_ONLY" = 1 ]; then need_f=0; f_reason="skipped (--deps-only)"
elif [ "$FORCE" = 1 ]; then need_f=1; f_reason="forced"
elif [ ! -s "$STATIC_DIR/index.html" ]; then need_f=1; f_reason="output missing (static/index.html absent)"
elif [ "$FRONTEND_HASH" != "$(cat "$FRONTEND_STAMP" 2>/dev/null || true)" ]; then need_f=1; f_reason="frontend source moved"
fi

if [ "$need_f" = 1 ]; then
    _layer F "REBUILD — $f_reason"
    frontend_rebuilt=1          # intent — drives the P cascade even under --dry-run
    if [ "$DRY_RUN" = 0 ]; then
        ( cd "$FRONTEND_DIR" && npm run build )
        mkdir -p "$STATIC_DIR"
        printf '%s\n' "$FRONTEND_HASH" > "$FRONTEND_STAMP"
    fi
else
    _layer F "skip (${FRONTEND_HASH:0:12} matches; output present)"
fi

# ---------------------------------------------------------------------------
# Layer V — sidecar venv (.venv-sidecar, .[serve,apple,desktop,mcp,voice])
# ---------------------------------------------------------------------------
venv_rebuilt=0
need_v=0; v_reason=""
# --keep-venv: ONE LIVE RESOLVE PER RELEASE, instead of two.
#
#   A release used to resolve the sidecar closure twice against live PyPI —
#   once at preflight (check-release-ready --resolve → --deps-only) and again
#   at build-all (ensure-sidecar --force) — both with --no-cache-dir, minutes
#   apart, with nothing requiring the two answers to agree. Anything published
#   in that window failed the build on an inventory generated from the first
#   resolve and checked against the second. Measured 23 Sep 2026: 5 of the 25
#   recorded step failures across 0.28.0-0.31.2, in four consecutive releases.
#   The gap was self-inflicted; this closes it.
#
#   Keyed on the RUN, not a clock. "Resolved recently" needs a threshold nobody
#   can justify and drifts with how long a release takes; "resolved for THIS
#   release" is exact, and release.sh exports BN_RELEASE_RUN for the whole run
#   so preflight and build-all agree on what it is.
#
#   It suppresses --force ALONE, and only that arm. Every other reason to
#   rebuild still applies below — a missing venv, a half-install, an
#   interpreter minor that moved, a changed closure fingerprint — so the worst
#   case of a stamp that does not match is exactly today's behaviour: resolve
#   again. --deps-only is never suppressed: resolving IS its job.
_keep_ok=0
if [ "$KEEP_VENV" = 1 ] && [ -n "${BN_RELEASE_RUN:-}" ] \
   && [ "$(cat "$RESOLVED_FOR" 2>/dev/null || true)" = "$BN_RELEASE_RUN" ]; then
    _keep_ok=1
fi
if [ "$DEPS_ONLY" = 1 ]; then need_v=1; v_reason="forced (--deps-only)"
elif [ "$FORCE" = 1 ] && [ "$_keep_ok" = 0 ]; then need_v=1; v_reason="forced"
elif [ ! -x "$PYTHON" ]; then need_v=1; v_reason="venv missing"
elif [ ! -f "$DEPS_OK" ]; then need_v=1; v_reason="no .deps-ok sentinel (half-install?)"
elif [ "$("$PYTHON" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)" != "$PY_PIN" ]; then
    # Not covered by the deps fingerprint: that hashes pyproject + `pip freeze`,
    # both of which are identical across interpreter minors. So a venv built on
    # the old minor survives a .tool-versions bump untouched and ships.
    need_v=1; v_reason="venv python is not $PY_PIN (.tool-versions moved)"
elif [ "$(_deps_fingerprint)" != "$(cat "$DEPS_STAMP" 2>/dev/null || true)" ]; then need_v=1; v_reason="deps changed (pyproject or installed set)"
fi

if [ "$need_v" = 1 ]; then
    _layer V "REBUILD — $v_reason"
    venv_rebuilt=1              # intent — drives the P cascade even under --dry-run
    if [ "$DRY_RUN" = 0 ]; then
        rm -f "$DEPS_OK"                 # clear sentinel BEFORE mutating — a crash mid-install leaves no false-OK
        _say "Recreating sidecar venv at $SIDECAR_VENV"
        robust_rmrf "$SIDECAR_VENV"
        "$PY_PIN_BIN" -m venv "$SIDECAR_VENV"
        # Incremental (Xcode/dev) recreates reuse pip's local wheel cache — every
        # wheel is already on disk, so no network. --force (release) keeps
        # --no-cache-dir so the closure re-resolves against live PyPI and picks up
        # a transitive republish within a >= floor (the documented release audit).
        # --no-cache-dir is what makes the closure re-resolve against live PyPI
        # rather than the local wheel cache. --deps-only exists to reproduce the
        # lane's resolve, so it must take this path too — without it preflight
        # would measure the cache and still miss a republish.
        cache_bypass=""
        { [ "$FORCE" = 1 ] || [ "$DEPS_ONLY" = 1 ]; } && cache_bypass="--no-cache-dir"
        "$SIDECAR_VENV/bin/pip" install $cache_bypass --quiet --upgrade pip
        "$SIDECAR_VENV/bin/pip" install $cache_bypass -e "$ROOT[$SIDECAR_EXTRAS]"
        _pin_mlx_to_floor
        if ! "$PYTHON" -m PyInstaller --version >/dev/null 2>&1; then
            echo "error: PyInstaller not installed in fresh sidecar venv (check the 'desktop' extra)." >&2
            exit 1
        fi
        # Stamp + sentinel LAST, only after a fully successful install + tool check.
        _deps_fingerprint > "$DEPS_STAMP"
        # Whose resolve this closure is. "adhoc" outside a release, which can
        # never equal a version string, so a dev venv is never reused by one.
        printf '%s\n' "${BN_RELEASE_RUN:-adhoc}" > "$RESOLVED_FOR"
        date -u +%Y-%m-%dT%H:%M:%SZ > "$DEPS_OK"
        # --deps-only moved the venv and deliberately did NOT rebuild P, so the
        # bundle on disk was frozen from the PREVIOUS closure. Writing the deps
        # stamp above would otherwise tell the next non-forced build "deps
        # unchanged" and it would skip P too — shipping a bundle built from a
        # venv that no longer exists, with every stamp claiming it was current.
        # Invalidate the freeze explicitly: the venv IS current, the bundle is
        # not, and that is exactly what the next build must be told. A release
        # lane forces P anyway; this is for the Xcode inner loop, whose
        # freshness gate should now fail LOUDLY rather than pass on a lie.
        if [ "$DEPS_ONLY" = 1 ]; then
            rm -f "$BUNDLE/.source-stamp"
            _say "deps-only: invalidated the bundle's freeze stamp — next build rebuilds P"
        fi
    fi
else
    _layer V "skip (deps unchanged; .deps-ok present)"
fi

# ---------------------------------------------------------------------------
# Layer P — PyInstaller bundle. ALWAYS --clean on rebuild (warm workpath
# reintroduces the stale-Mach-O class). A frontend rebuild forces P (the bundle's
# baked static/ is a copy). Source move / venv rebuild / missing bundle also force.
# ---------------------------------------------------------------------------
SOURCE_STAMP="$BUNDLE/.source-stamp"
need_p=0; p_reason=""
if [ "$DEPS_ONLY" = 1 ]; then need_p=0; p_reason="skipped (--deps-only)"
elif [ "$FORCE" = 1 ]; then need_p=1; p_reason="forced"
elif [ ! -x "$BUNDLE/bristlenose-sidecar" ]; then need_p=1; p_reason="bundle missing"
elif [ "$venv_rebuilt" = 1 ]; then need_p=1; p_reason="venv rebuilt"
elif [ "$frontend_rebuilt" = 1 ]; then need_p=1; p_reason="frontend rebuilt (rebundle static/)"
elif [ "$SOURCE_HASH" != "$(head -1 "$SOURCE_STAMP" 2>/dev/null || true)" ]; then need_p=1; p_reason="bundled source moved"
fi

if [ "$need_p" = 1 ]; then
    _layer P "REBUILD — $p_reason"
    if [ "$DRY_RUN" = 0 ]; then
        mkdir -p "$DIST"

        # Bake build provenance (git SHA + UTC date) into the package source so a
        # run/failure log self-identifies. git runs here in whatever env invoked us
        # (Xcode's build phase is stripped — warn if the SHA can't resolve).
        BUILD_INFO="$ROOT/bristlenose/_build_info.py"
        GIT_SHA="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"
        [ "$GIT_SHA" = "unknown" ] && echo "warning: git SHA unresolved (stripped build-phase env?) — provenance will read 'unknown'" >&2
        BUILD_DATE="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
        # Keep the lock's release in this trap: it replaces the one at the top.
        trap 'rm -f "$BUILD_INFO"; sidecar_lock_release' EXIT
        cat > "$BUILD_INFO" <<EOF
# Generated by desktop/scripts/build-sidecar.sh — do not edit, do not commit.
GIT_SHA = "$GIT_SHA"
BUILD_DATE = "$BUILD_DATE"
EOF
        _say "Baked build provenance: $GIT_SHA ($BUILD_DATE)"

        # Fresh-slate the bundle (repeated runs appended stale Mach-Os otherwise).
        robust_rmrf "$BUNDLE"
        _say "Building sidecar with PyInstaller (--clean)..."
        "$PYTHON" -m PyInstaller --distpath "$DIST" --workpath "$WORK" --clean --noconfirm "$SPEC"
        _say "Bundle size: $(du -sh "$BUNDLE" | cut -f1)"

        # Privacy manifest (Apple required-reason API coverage) — under the seal.
        PRIVACY_SRC="$DESKTOP_DIR/bristlenose-sidecar.PrivacyInfo.xcprivacy"
        if [ ! -f "$PRIVACY_SRC" ]; then
            echo "error: privacy manifest source missing at $PRIVACY_SRC" >&2; exit 1
        fi
        cp "$PRIVACY_SRC" "$BUNDLE/PrivacyInfo.xcprivacy"

        # Stamp the bundle with the full source fingerprint (the freshness gate
        # recomputes + compares; the gate ALSO checks output presence the stamp
        # can't fake). Written before signing so it's sealed.
        {
            echo "$SOURCE_HASH"
            echo "version=$("$PYTHON" -c 'import bristlenose; print(bristlenose.__version__)' 2>/dev/null || echo unknown)"
            echo "note=fingerprint per sidecar-source-hash.sh (the shared recipe; do not re-enumerate its inputs here)"
        } > "$SOURCE_STAMP"
        _say "Stamped .source-stamp: ${SOURCE_HASH:0:12}…"

        # The file formats this bundle writes (sessions.json, study.json, people.yaml),
        # run under the sidecar's venv so its dependencies count. check-migrations-frozen.py
        # refuses a Release bundle whose stamp is missing or names a format
        # tests/fixtures/file-corpus/ doesn't archive (docs/design-schema-evolution.md
        # R14). A Debug build carries on without one; that gate is where it stops.
        if ! "$PYTHON" "$ROOT/scripts/build-file-corpus.py" --stamp "$BUNDLE/.file-formats.json"; then
            rm -f "$BUNDLE/.file-formats.json"
            echo "warning: no .file-formats.json written; a Release build of this sidecar will be refused" >&2
        fi
    fi
else
    _layer P "skip (${SOURCE_HASH:0:12} matches; bundle present)"
fi

# ---------------------------------------------------------------------------
# Output-side assertion (real runs only) — the bundle binary must exist. The
# in-bundle static/ assertion lives in the freshness gate (it knows the bundle
# layout); here we guard the thing this script directly produces.
# ---------------------------------------------------------------------------
if [ "$DRY_RUN" = 0 ] && [ ! -x "$BUNDLE/bristlenose-sidecar" ]; then
    echo "error: post-build output check failed — $BUNDLE/bristlenose-sidecar absent/not executable" >&2
    exit 1
fi

# ---------------------------------------------------------------------------
# Integrity gate (real runs only) — is the executable code we are about to ship
# actually intact? Present exists; intact is a different question, and on
# 30 Aug 2026 the difference was a shipped sidecar that SIGILL'd seconds into
# every transcription. PyInstaller does not check `strip`'s exit status; strip
# died of SIGBUS mid-writeout and left libllvmlite.dylib the right size with a
# 16 KB hole of zeros inside __TEXT,__text. codesign passed, the size looked
# right, otool -L was unchanged, and nothing in the build was red.
#
# Runs on EVERY real invocation, not just when layer P rebuilt: a bundle that
# was already corrupt when cached would otherwise be skipped forever.
# ~4s over ~224 Mach-Os. Full reasoning in check-bundle-integrity.py.
# ---------------------------------------------------------------------------
if [ "$DRY_RUN" = 0 ]; then
    if ! "$PYTHON" "$DESKTOP_DIR/scripts/check-bundle-integrity.py" "$BUNDLE"; then
        echo "error: bundle integrity gate failed — see above. The bundle is NOT shippable." >&2
        exit 1
    fi
    if ! "$DESKTOP_DIR/scripts/check-sidecar-mlx-floor.sh" "$BUNDLE"; then
        echo "error: the bundle's MLX is newer than the app's floor — see above. NOT shippable." >&2
        exit 1
    fi
fi

# ---------------------------------------------------------------------------
# Race gate (real runs only) — did the tree move UNDER the build?
#
# SOURCE_HASH is snapshotted at entry and stamped into the bundle at the end, but
# Vite and PyInstaller read the tree somewhere in between. A hashed file saved
# during that window produces a bundle that genuinely lacks the edit while the
# stamp attests a tree that no longer exists — so the Xcode "Copy Sidecar
# Resources" gate immediately fails with a STALE that points at the bundle
# instead of at the save. Correct verdict, unreadable message. Fail here and name
# the cause. Observed 4 Aug 2026: a frontend save landed inside a 58 s rebuild;
# ensure-sidecar stamped 8c89d089 and the freshness gate read 1d2897c4 one second
# later. The bundle is left stamped with the entry hash on purpose — that
# mismatch is what makes the NEXT run rebuild instead of skipping.
#
# Sound only because sidecar-source-hash.sh excludes the generated
# bristlenose/_build_info.py, which is still on disk here (its EXIT trap has not
# run yet) — otherwise this would fire on every build. Pinned by
# test-ensure-sidecar.sh case 8.
# ---------------------------------------------------------------------------
if [ "$DRY_RUN" = 0 ]; then
    FINAL_HASH="$(sidecar_source_hash "$ROOT")"
    if [ "$FINAL_HASH" != "$SOURCE_HASH" ]; then
        _elapsed=$(( $(date +%s) - SOURCE_HASH_EPOCH ))
        {
            echo "error: source changed while the sidecar was building (${_elapsed}s window)."
            echo "       entry ${SOURCE_HASH:0:12} → now ${FINAL_HASH:0:12}"
            echo "       A file under bristlenose/ or frontend/src was saved after the build"
            echo "       read the tree, so this bundle does NOT contain that edit."
            echo "       Nothing is broken — re-run once your edits have settled."
            echo "       (Iterating on frontend/Python? The 'Bristlenose (Dev Sidecar)' scheme"
            echo "        serves live source and skips this rebuild entirely.)"
        } >&2
        exit 1
    fi
fi

if [ "$DRY_RUN" = 1 ]; then
    _say "dry-run: no work performed."
else
    _say "Done. Bundle: $BUNDLE   (next: sign via ensure-sidecar.sh / sign-sidecar.sh)"
fi
