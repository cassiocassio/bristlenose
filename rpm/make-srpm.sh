#!/bin/bash
# Build the Bristlenose source RPM.
#
# This is the half of the build that HAS network. Copr runs it via
# .copr/Makefile in a container where PyPI is reachable; mock, where the
# binary RPM is then built, has no network at all. So everything the build
# needs must be inside the SRPM by the time this script finishes.
#
# Usage: rpm/make-srpm.sh [outdir]        (default: dist/srpm)
#
# Env:
#   BN_LOCAL_DIST=<dir>   build against a locally-built sdist + wheel in <dir>
#                         instead of PyPI. The Copr build needs the version to
#                         exist on PyPI already, so this is how you prove a
#                         release candidate packages correctly BEFORE tagging
#                         it — `python -m build` then point this at dist/.
#   BN_PYTHON=python3.14  the interpreter to build the wheelhouse WITH. This
#                         must match the TARGET chroot's python, not the
#                         builder's — see the note by the wheelhouse below.
#
# Design: docs/design-fedora-packaging.md
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUTDIR="$(mkdir -p "${1:-$REPO/dist/srpm}" && cd "${1:-$REPO/dist/srpm}" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# The version comes from bristlenose/__init__.py and nowhere else — same rule
# the snap follows with adopt-info. Read it without importing the package, so
# this works on a builder with none of the dependencies installed.
VERSION="$(sed -n 's/^__version__ *= *["'"'"']\([^"'"'"']*\)["'"'"'].*/\1/p' \
           "$REPO/bristlenose/__init__.py" | head -1)"
[ -n "$VERSION" ] || { echo "could not read __version__ from bristlenose/__init__.py" >&2; exit 1; }
echo "==> bristlenose $VERSION"

# The vendored wheels are built for ONE Python minor and one arch, and an SRPM
# is a single artefact shared by every chroot it is built for. So a wheelhouse
# made here on 3.13 cannot satisfy a chroot running 3.14. Enable only chroots
# whose Python matches this builder's, or regenerate per release.
# The wheelhouse is built for ONE python minor and one arch, and an SRPM is a
# single artefact shared by every chroot it is built for. A cp313 wheelhouse
# cannot satisfy a chroot running 3.14 — pip fails to resolve every heavy
# dependency at once, inside mock, where it is least convenient to discover.
#
# So the interpreter is chosen deliberately rather than inherited. Fedora 43
# ships python 3.14 and Copr no longer offers a fedora-42 chroot at all, so
# BN_PYTHON must name the target's python and .copr/Makefile installs it.
BN_PYTHON="${BN_PYTHON:-python3}"
command -v "$BN_PYTHON" >/dev/null 2>&1 || {
    echo "ERROR: BN_PYTHON=$BN_PYTHON not found." >&2
    echo "       It must be the TARGET chroot's python (Fedora 43 = python3.14)," >&2
    echo "       not whatever this builder happens to run." >&2
    exit 1
}
PYTAG="$("$BN_PYTHON" -c 'import sys; print("cp%d%d" % sys.version_info[:2])')"
echo "==> wheelhouse for $PYTAG / x86_64, built with $BN_PYTHON"
echo "    ONLY enable chroots whose python matches $PYTAG — fedora-43 is 3.14."

# --- Source0: the PyPI sdist -------------------------------------------------
# Deliberately the sdist and not a git archive: it carries the built React SPA
# (gitignored in the tree, declared as a hatch artifact and built by
# release.yml before `python -m build`), so mock needs no Node.js.
if [ -n "${BN_LOCAL_DIST:-}" ]; then
    # Absolute, because pass B names the local wheel by file:// URL, and a
    # relative one (`file://dist/…`) reads `dist` as a HOSTNAME — pip refuses,
    # inside the retry loop, with a message about x86_64 wheels.
    BN_LOCAL_DIST="$(cd "$BN_LOCAL_DIST" && pwd)"
    echo "==> using local dist: $BN_LOCAL_DIST (NOT PyPI)"
    cp "$BN_LOCAL_DIST/bristlenose-$VERSION.tar.gz" "$WORK/"
else
    # `--retry` covers TRANSIENT errors (timeouts, 5xx) and deliberately not
    # 404 — but here a 404 usually IS transient: PyPI's CDN edges take minutes
    # to learn a fresh release, and Copr's builder asks a different edge than
    # the one verify-pypi just confirmed. Measured 31 Aug 2026 (build
    # 10925833, 0.29.1): verify-pypi green at 18:58, this fetch 404'd at
    # 19:00, and the same URL served 200 an hour later. So: bounded re-asks,
    # one a minute for ten minutes, and only a 404 earns another lap — any
    # other failure is real and exits on the spot.
    echo "==> fetching sdist"
    _sdist_url="https://pypi.io/packages/source/b/bristlenose/bristlenose-$VERSION.tar.gz"
    _fetched=0
    for _try in 1 2 3 4 5 6 7 8 9 10; do
        _code=$(curl -sSL --retry 3 -w '%{http_code}' \
          "$_sdist_url" -o "$WORK/bristlenose-$VERSION.tar.gz") && :
        if [ "$_code" = "200" ]; then _fetched=1; break; fi
        if [ "$_code" != "404" ]; then
            echo "error: sdist fetch failed (HTTP $_code) on attempt $_try" >&2
            exit 22
        fi
        echo "    404 on attempt $_try/10 — CDN edge not caught up yet; retrying in 60s"
        sleep 60
    done
    if [ "$_fetched" != "1" ]; then
        echo "error: sdist still 404 after 10 minutes — is $VERSION actually on PyPI?" >&2
        exit 22
    fi
fi

# Fail loud if the sdist we just pulled is missing the bundle — a Copr build
# that silently ships a serve mode which 500s is worse than no package.
#
# List to a file rather than piping into grep. Under `set -o pipefail`, a
# `tar | grep -q` says FAILED when it succeeds: grep -q exits on the first
# match, tar takes SIGPIPE, and pipefail reports tar's 141 for the whole
# pipeline. That inverted this very check on its first run.
tar tzf "$WORK/bristlenose-$VERSION.tar.gz" > "$WORK/sdist.list"
if ! grep -q "bristlenose/server/static/index.html" "$WORK/sdist.list"; then
    echo "ERROR: sdist $VERSION has no bristlenose/server/static/index.html." >&2
    echo "       The release did not build the frontend before packaging." >&2
    exit 1
fi

# --- Source1: the wheelhouse -------------------------------------------------
#
# THE ARCH IS PINNED TO THE TARGET, NOT INHERITED FROM THE BUILDER.
#
# This was `pip wheel`, which builds for whatever machine happens to run it.
# That held only while Copr scheduled the SRPM job on the same architecture as
# the chroot. On 31 Aug 2026 it did not: the 0.29.0 SRPM stage ran on aarch64
# (159 aarch64 references in its log, 2 x86_64) and produced a wheelhouse of
# `linux_aarch64` wheels, while the RPM stage ran in fedora-43-x86_64. Pure
# Python wheels are arch-agnostic and resolved fine; the first dependency with
# a compiled extension did not:
#
#     ERROR: Could not find a version that satisfies the requirement pyyaml>=6.0
#            (from bristlenose) (from versions: none)
#
# "from versions: none" rather than a version conflict is the signature: the
# package was present and no wheel was COMPATIBLE. Nothing in the tree changed
# — 0.28.0 built three days earlier — Copr simply moved the job. PyYAML was
# only the first of several binary wheels behind it.
#
# `pip download --platform` cannot compile, so it must find a wheel matching the
# target triple or fail. That is the point: a dependency with no manylinux
# x86_64 wheel cannot be vendored for that chroot by any means, and failing here
# — in a two-minute SRPM step with a readable log — beats failing inside mock.
# `--only-binary=:all:` is mandatory with `--platform`; pip refuses otherwise.
#
# Platform tags are listed newest-first; pip takes the best match and pure
# `py3-none-any` wheels satisfy all of them. Widen this list, do not remove the
# pin, if a chroot for another arch is ever enabled — and note the SRPM is ONE
# artefact shared by every chroot, so a second arch needs a second wheelhouse,
# not a longer list.
BN_TARGET_PY="${BN_TARGET_PY:-3.14}"
echo "==> building wheelhouse for cp${BN_TARGET_PY//./} / x86_64 (the slow part, ~2 min)"
mkdir -p "$WORK/vendor"

# PASS A — the sdist-only dependencies, built here.
#
# `--only-binary=:all:` below cannot install what PyPI publishes as an sdist and
# nothing else. A pure-Python sdist built locally yields `py3-none-any`, which
# satisfies every arch — the thing that is NOT true of a compiled extension,
# and the whole reason pass B exists. The list is empty since 25 Nov 2026,
# when pysrt (sdist-only, and GPL-3.0) was replaced by our own SRT reader; the
# pass stays so the next sdist-only dependency has somewhere to go.
#
# This list is deliberately explicit rather than derived. When a new dependency
# is sdist-only, pass B fails naming it, and the choice — add it here if pure
# Python, or reconsider the dependency if it compiles — is one a human should
# make. A compiled sdist added here would silently reintroduce the arch bug.
BN_SDIST_ONLY=()
echo "    pass A: ${#BN_SDIST_ONLY[@]} sdist-only package(s) built locally"
if [ "${#BN_SDIST_ONLY[@]}" -gt 0 ]; then
    "$BN_PYTHON" -m pip wheel --quiet --wheel-dir="$WORK/vendor" --no-cache-dir --no-deps \
        "${BN_SDIST_ONLY[@]}"
    for _w in "${BN_SDIST_ONLY[@]}"; do
        _n="${_w%%[<>=!]*}"
        ls "$WORK/vendor/${_n//-/_}"-*-py3-none-any.whl >/dev/null 2>&1 \
            || ls "$WORK/vendor/${_n}"-*-py3-none-any.whl >/dev/null 2>&1 \
            || { echo "error: $_n did not build to py3-none-any — it is not pure Python," >&2
                 echo "       so vendoring it here would ship the builder's arch." >&2; exit 1; }
    done
fi

# PASS B — everything else, for the TARGET platform, satisfying pass A from
# --find-links so pip does not try to fetch an sdist-only package from an index
# that has no wheel for it.
echo "    pass B: the rest, as x86_64 wheels"
# The extras the RPM ships. `voice` is the speaker voice pass (stage 5b:
# kaldi-native-fbank, plus the onnxruntime faster-whisper already brings); it
# is here for parity with the CLI and the Mac app. `any-llm` is the sixth
# provider (Mistral, OpenRouter, DeepSeek): eight pure-Python wheels, 2.7 MB,
# which are ours to track for CVEs. `mcp` is the read-only /mcp/ endpoint for
# agents (serve prints its connect block); without it serve tells Fedora users
# to pip install into a tree rpm owns. The spec's %install names the same list;
# change both together.
BN_EXTRAS="serve,voice,any-llm,mcp"
# Resolve against the metadata of the wheel that will actually ship. Against
# PyPI's, a release candidate that adds an extra the published version lacks
# resolves WITHOUT it — pip says only "does not provide the extra" and goes on
# — and the wheelhouse is missing that extra's dependencies with exit 0. So a
# local build resolves from its own wheel.
if [ -n "${BN_LOCAL_DIST:-}" ]; then
    _local_whl="$(ls "$BN_LOCAL_DIST/bristlenose-$VERSION-"*.whl | head -1)"
    BN_REQ="bristlenose[$BN_EXTRAS] @ file://$_local_whl"
else
    BN_REQ="bristlenose[$BN_EXTRAS]==$VERSION"
fi

# Bounded retry, same shape as the Source0 fetch above and for the same
# reason: `pip download` resolves the FULL dependency tree against PyPI's
# live index, and a transitive package can hit a momentary index/CDN hiccup
# that has nothing to do with bristlenose's own freshness. Measured 23 Sep
# 2026: 0.31.1's Copr build failed here on `hf-xet` (a faster-whisper ->
# huggingface-hub transitive) with "from versions: none" — and the IDENTICAL
# command, run minutes later against the same live PyPI, vendored it cleanly.
# One retry fixed it by hand (a fresh Copr build); this makes that automatic.
#
# Unlike Source0, there is no status code to gate on — pip's "from versions:
# none" is the same text for "genuinely no compatible wheel" and "index blip".
# Retrying the whole command is safe either way: a genuine incompatibility
# still fails, just a few minutes later, with the same message. `--dest`
# is stable across attempts — wheels pass A/B already fetched are already on
# disk and pip does not re-fetch what is present and valid.
_wheelhouse_ok=0
for _try in 1 2 3; do
    if "$BN_PYTHON" -m pip download --quiet --dest="$WORK/vendor" --no-cache-dir \
        --find-links="$WORK/vendor" \
        --only-binary=:all: \
        --python-version "$BN_TARGET_PY" \
        --implementation cp \
        --platform manylinux_2_28_x86_64 \
        --platform manylinux_2_17_x86_64 \
        --platform manylinux2014_x86_64 \
        "$BN_REQ"; then
        _wheelhouse_ok=1
        break
    fi
    [ "$_try" -lt 3 ] && { echo "    pass B failed on attempt $_try/3 — retrying in 90s (transient index/CDN lag, not necessarily a real incompatibility)" >&2; sleep 90; }
done
[ "$_wheelhouse_ok" = 1 ] || {
        echo "error: could not vendor every dependency as an x86_64 wheel, after 3 attempts." >&2
        echo "       A 'from versions: none' here means the package has no" >&2
        echo "       manylinux x86_64 wheel for cp${BN_TARGET_PY//./} — it cannot be" >&2
        echo "       vendored for that chroot at all. Check the named package on" >&2
        echo "       PyPI before widening the platform list." >&2
        exit 1
    }

# An extra that the resolved bristlenose does not declare is a WARNING to pip,
# not an error, so a dropped extra produces a complete-looking wheelhouse. Ask
# the wheelhouse for each extra's own native wheels rather than trusting exit 0.
for _w in "kaldi_native_fbank-*-cp${BN_TARGET_PY//./}-*.whl" "any_llm_sdk-*-py3-none-any.whl" "mistralai-*-py3-none-any.whl"; do
    ls "$WORK/vendor/"$_w >/dev/null 2>&1 || {
        echo "error: no $_w in the wheelhouse — the extra that brings it did not resolve." >&2
        echo "       Does bristlenose $VERSION declare it? PyPI releases before the voice" >&2
        echo "       pass, or before 0.43.0's any-llm, do not, and this script cannot build them." >&2
        exit 1
    }
done

# Belt and braces: pass B already resolved from the local wheel by URL and
# copied it into vendor/, but if a PyPI build of the same version ever lands
# there instead, %install would silently package the published one.
if [ -n "${BN_LOCAL_DIST:-}" ]; then
    rm -f "$WORK/vendor/bristlenose-$VERSION-"*.whl
    cp "$BN_LOCAL_DIST/bristlenose-$VERSION-"*.whl "$WORK/vendor/"
    echo "    substituted the local bristlenose wheel"
fi

# %install runs `pip install --no-index`, which cannot build an sdist without
# reaching for setuptools over the network. `pip wheel` above should have left
# only wheels; assert it, rather than discovering it inside mock.
# (same pipefail caution as above — no `| grep -q`)
find "$WORK/vendor" -maxdepth 1 -type f ! -name '*.whl' > "$WORK/nonwheels"
if [ -s "$WORK/nonwheels" ]; then
    echo "ERROR: non-wheel artefacts in the wheelhouse — mock cannot build these:" >&2
    cat "$WORK/nonwheels" >&2
    exit 1
fi

# Sibling assertion, and the one 0.29.0 needed. Every wheel must target the
# CHROOT, not the builder: pure Python (`-any`) or glibc x86_64. `musllinux` is
# x86_64 with the wrong libc, so it is named out explicitly rather than trusted
# to the suffix. This runs after the spaCy and BN_LOCAL_DIST additions so it
# covers the whole wheelhouse, and it costs milliseconds — the alternative is
# finding out inside mock, where the message is a resolution error naming one
# arbitrary dependency and nothing about architecture at all.
find "$WORK/vendor" -maxdepth 1 -name '*.whl' \
    \( \( ! -name '*-any.whl' ! -name '*x86_64.whl' \) -o -name '*musllinux*' \) \
    > "$WORK/wrongarch"
if [ -s "$WORK/wrongarch" ]; then
    echo "ERROR: wheels are built for the wrong platform. The SRPM job and the" >&2
    echo "       chroot disagree about architecture; these cannot install in" >&2
    echo "       fedora-43-x86_64:" >&2
    cat "$WORK/wrongarch" >&2
    exit 1
fi
echo "    $(find "$WORK/vendor" -name '*.whl' | wc -l) wheels, $(du -sh "$WORK/vendor" | cut -f1)"

tar -czf "$WORK/bristlenose-vendor-$VERSION.tar.gz" -C "$WORK" vendor

# --- the spec ----------------------------------------------------------------
sed "s/@VERSION@/$VERSION/g" "$REPO/rpm/bristlenose.spec.in" > "$WORK/bristlenose.spec"

echo "==> rpmbuild -bs"
rpmbuild -bs "$WORK/bristlenose.spec" \
    --define "_topdir $WORK/rpmbuild" \
    --define "_sourcedir $WORK" \
    --define "_srcrpmdir $OUTDIR" \
    --define "dist %{nil}" \
  | sed 's/^/    /'

ls -la "$OUTDIR"/*.src.rpm
