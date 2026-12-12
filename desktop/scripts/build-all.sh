#!/usr/bin/env bash
# End-to-end alpha build for Bristlenose.app (Track C C2).
#
# Ported from desktop/v0.1-archive/scripts/build-all.sh — shape only,
# the architecture is now: one signed, notarised .app archive ready for
# C3 / Track B to export as a .pkg and upload to TestFlight.
#
# Chain (bailing on any non-zero exit):
#   1. Pre-flight — identities, profiles, notarytool credentials.
#   1c. test-swift.sh — BristlenoseTests (skipped on ad-hoc).
#   1d. test-storekit.sh — EarlyAdopterStoreKitTests, own lane (skipped on ad-hoc).
#   2. Parallel:   fetch-ffmpeg.sh  &&  build-sidecar.sh
#   3. sign-ffmpeg.sh (bundled static FFmpeg + ffprobe)
#   4. sign-sidecar.sh (PyInstaller bundle; parallel inner loop)
#   5. xcodebuild archive  [added in commit 3, once pbxproj flips manual]
#   6. xcodebuild -exportArchive  [ditto]
#   7. check-release-binary.sh on the exported .app  [commit 4]
#   8. Provisioning profile sanity check  [commit 4]
#   9. Notarisation + stapling  [commit 4]
#  10. Final verification battery  [commit 4]
#
# Usage:
#   desktop/scripts/build-all.sh
#
# Environment (passed through to child scripts):
#   SIGN_IDENTITY_APPSTORE
#                  Apple Distribution codesign identity for the App Store
#                  archive. REQUIRED — there is no default.
#                  Alpha: "Apple Distribution: Martin Storey (Z56GZVA2QB)"
#                  Ad-hoc must be asked for: SIGN_IDENTITY_APPSTORE=-.
#                  Legacy SIGN_IDENTITY is still accepted, with a warning.
#   SIGN_JOBS      parallelism for sign-sidecar.sh; default hw.ncpu.
#   SKIP_SWIFT_TESTS
#                  set to 1 to skip step 1c on a signed build. Default off;
#                  ad-hoc runs skip it automatically.
#   ALLOW_RESIGN   pass-through for sign-sidecar.sh re-sign override.
#   NOTARY_PROFILE notarytool --keychain-profile; default "bristlenose-notary"
#                  (used by commit 4 onwards).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
DESKTOP_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
ROOT="$(cd "$DESKTOP_DIR/.." && pwd)"

# SIGN_IDENTITY has no default, deliberately. It used to default to "-" (ad-hoc),
# and the `if [ "$SIGN_IDENTITY" != "-" ]` guard below then skipped the identity,
# provisioning-profile and notarytool checks — six gates silently off, discovered
# ~35 minutes later at the upload. The skill compensated with a prose warning,
# which is a gate living in the wrong place: build-dmg.sh already refuses ad-hoc
# outright, so this was sibling inconsistency, not a hard problem.
#
# The shape is: the ACCIDENT fails, the INTENT works. Forgetting to set it is now
# a hard stop; a deliberate unsigned dev build says SIGN_IDENTITY=- and gets the
# old behaviour, loudly labelled.
# TWO SCRIPTS, TWO CERTIFICATES, AND THEY ARE NOT INTERCHANGEABLE.
#
# This script signs an App Store archive and wants **Apple Distribution**.
# build-dmg.sh signs a notarised direct download and wants **Developer ID
# Application**. Both used to read the same `SIGN_IDENTITY`, and both export it
# to their child signers — so exporting the value one of them needs silently
# mis-signed the other. On 27 Aug 2026 exactly that happened: SIGN_IDENTITY was
# exported as Apple Distribution for this script, build-dmg.sh inherited it in
# place of its Developer ID default, and the .dmg was rejected by Gatekeeper
# after a full 30-minute build and notarisation round-trip. The inner app was
# perfect; only the wrapper was wrong.
#
# So each entry point now reads its OWN variable and validates the certificate
# TYPE, which turns that 30-minute failure into an immediate one. Children still
# receive `SIGN_IDENTITY` — that contract is fine and unchanged.
# Non-secret publishing constants (cert names/fingerprints, team id, notary
# profile NAME) share one home: .ship-local.conf, which the other Mac-channel
# scripts already source. Env wins — the release driver exports RESOLVED
# values; a standalone run reads the conf itself. The conf must never feed the
# generic SIGN_IDENTITY (that is the 27 Aug 2026 vector), so its pre-source
# value is pinned and restored. 31 Aug 2026: this script was the only consumer
# NOT sourcing the conf, and a release died here on an unset variable.
_env_as="${SIGN_IDENTITY_APPSTORE:-}"; _env_generic="${SIGN_IDENTITY:-}"
_SHIP_CONF="${BRISTLENOSE_SHIP_CONF:-$SCRIPT_DIR/.ship-local.conf}"
# shellcheck disable=SC1090
[ -f "$_SHIP_CONF" ] && . "$_SHIP_CONF"
[ -n "$_env_as" ] && SIGN_IDENTITY_APPSTORE="$_env_as"
SIGN_IDENTITY="$_env_generic"

SIGN_IDENTITY="${SIGN_IDENTITY_APPSTORE:-${SIGN_IDENTITY:-}}"
if [ -z "${SIGN_IDENTITY_APPSTORE:-}" ] && [ -n "${SIGN_IDENTITY:-}" ]; then
    echo "warning: using legacy SIGN_IDENTITY. Prefer SIGN_IDENTITY_APPSTORE —" >&2
    echo "         SIGN_IDENTITY is also read by build-dmg.sh, which needs a" >&2
    echo "         DIFFERENT certificate, and exporting it mis-signs whichever" >&2
    echo "         script you are not thinking about." >&2
fi

if [ -z "${SIGN_IDENTITY:-}" ]; then
    echo "error: SIGN_IDENTITY_APPSTORE is not set." >&2
    echo >&2
    echo "  A release build wants the Apple Distribution identity:" >&2
    echo "    SIGN_IDENTITY_APPSTORE=\"$(security find-identity -v 2>/dev/null \
        | grep -m1 'Apple Distribution' | sed 's/.*"\(.*\)"/\1/')\" \\" >&2
    echo "      desktop/scripts/build-all.sh" >&2
    echo >&2
    echo "  A deliberately unsigned local build must say so:" >&2
    echo "    SIGN_IDENTITY_APPSTORE=- desktop/scripts/build-all.sh" >&2
    echo >&2
    echo "  Unset used to mean ad-hoc, which silently skipped the identity," >&2
    echo "  provisioning-profile and notarytool checks." >&2
    exit 2
fi

# The release driver hands identities over BY FINGERPRINT — renewal twins
# share a common name, and only the hash is deterministic. The type gate below
# needs the NAME, so map hash → CN first; signing keeps whatever form arrived
# (codesign accepts both).
SIGN_CN="$SIGN_IDENTITY"
if printf '%s' "$SIGN_IDENTITY" | grep -qiE '^[0-9a-f]{40}$'; then
    SIGN_CN=$(security find-identity -v -p codesigning 2>/dev/null \
        | grep -iF " $SIGN_IDENTITY " | head -1 | sed 's/^[^"]*"//; s/".*$//')
    [ -n "$SIGN_CN" ] || {
        echo "error: signing fingerprint $SIGN_IDENTITY is not in the keychain." >&2
        exit 2
    }
fi

# Refuse the OTHER script's certificate outright. This is the assertion that
# would have caught 27 Aug at second zero instead of minute thirty.
case "$SIGN_CN" in
    -) : ;;
    *"Apple Distribution"*) : ;;
    *"Developer ID"*)
        echo "error: that is a Developer ID certificate, which belongs to build-dmg.sh." >&2
        echo "  got:  $SIGN_IDENTITY" >&2
        echo "  want: an Apple Distribution identity for the App Store archive." >&2
        echo "  If SIGN_IDENTITY is exported in your shell for the .dmg build," >&2
        echo "  unset it and use SIGN_IDENTITY_APPSTORE here instead." >&2
        exit 2 ;;
    *)
        echo "error: unrecognised signing identity for an App Store archive." >&2
        echo "  got:  $SIGN_IDENTITY" >&2
        echo "  want: \"Apple Distribution: ...\", or - for a deliberate ad-hoc build." >&2
        exit 2 ;;
esac
NOTARY_PROFILE="${NOTARY_PROFILE:-bristlenose-notary}"
TEAM_ID="${TEAM_ID:-Z56GZVA2QB}"
PROFILE_NAME="Bristlenose Mac App Store"
PROFILE_PATH="$HOME/Library/MobileDevice/Provisioning Profiles/Bristlenose_Mac_App_Store.provisionprofile"
# The Background Assets extension is its own App ID with its own profile (and its own expiry).
# Required only once the project embeds it: until then this build has no extension, and
# demanding a profile for one would stop a release that does not need it.
EXT_BUNDLE_ID="app.bristlenose.BAExtension"
EXT_PROFILE_NAME="Bristlenose BAExtension Mac App Store"
EXT_PROFILE_PATH="$HOME/Library/MobileDevice/Provisioning Profiles/Bristlenose_BAExtension_Mac_App_Store.provisionprofile"
project_embeds_extension() {
    # The store lane archives the "Bristlenose Store" scheme (it lists BAExtension before the app)
    # with BN_EMBED_BA=YES: Xcode's own "Embed ExtensionKit Extensions" phase embeds and signs it (no longer
    # excluded), and embed-ba-extension.sh checks it is there and adds the host's Background Assets keys.
    grep -q 'BAExtension' "$DESKTOP_DIR/Bristlenose/Bristlenose.xcodeproj/xcshareddata/xcschemes/Bristlenose Store.xcscheme" 2>/dev/null
}

# ------------------------------------------------------------
# Pretty report (see REPORT-STYLE.md)
# ------------------------------------------------------------
# bn_autowrap re-execs this script with stdout piped through build_report.py
# (exiting with OUR status), then the inner run emits @bn events. BN_REPORT=0 —
# or a missing python / build_report.py — falls back to plain output. Noisy tool
# output still goes to per-step logs.
source "$SCRIPT_DIR/report.sh"
bn_autowrap "$0" "$@"
# Any nonzero exit (set -e or explicit) closes the report with a fail footer.
trap '_bn_ec=$?; [ "$_bn_ec" -ne 0 ] && bn_trap_fail' EXIT

bn_meta \
    title="Bristlenose.app — release build" \
    target="macOS · arm64 · App Store Connect" \
    identity="$SIGN_IDENTITY" \
    bundle="app.bristlenose  ·  team $TEAM_ID" \
    logs="$DESKTOP_DIR/build/  ·  tail -f xcodebuild-archive.log"

# ------------------------------------------------------------
# 1. Pre-flight
# ------------------------------------------------------------
# Cryptic errors otherwise. Ad-hoc identity skips the Apple-signed
# checks because those only matter for a shipping archive.

bn_step_start 1 Pre-flight "Pre-flight" \
    narrative="Fails fast before any expensive work — identities, profiles, hygiene."
_bn_t1=$SECONDS

# 1-pre. Build environment, run FIRST (1b below already needs .venv/bin/python, so a bare clone
# would die there with a worse message). Asks whether the checkout can run this script at all:
# no whitespace in the path and
# pip-licenses present (signed only: step 2b needs both), frontend/node_modules, node/npm, and a
# generated GeneratedBuildInfo.swift. Five signed builds in a row failed minutes in on exactly
# these on 17 Nov 2026 (a /new-branch worktree path has a space; a fresh clone has neither
# gitignored file). Seconds here, instead of after the Swift suite and the sidecar. Each failure
# names its fix. Does NOT check THIRD-PARTY-BINARIES.md freshness (needs the sidecar venv, which
# step 2 rebuilds): see desktop/scripts/check-build-env.sh.
if [ "$SIGN_IDENTITY" != "-" ]; then _bn_env_mode="--signed"; else _bn_env_mode=""; fi
if ! _bn_env_out=$("$SCRIPT_DIR/check-build-env.sh" $_bn_env_mode "$ROOT" 2>&1); then
    echo "error: this checkout cannot run a build:" >&2
    echo "$_bn_env_out" >&2
    exit 1
fi
bn_check 1 ok "build environment" "path, deps and generated files ready${_bn_env_mode:+ (signed: + pip-licenses)}"

# 1a. Source-level logging hygiene — catches credential-shaped interpolations
# in Swift logger calls without a privacy marker. Complements the runtime
# redactor in ServeManager.handleLine (Python-side leakage defence). Cheap;
# runs in <1s; fails fast before expensive archive work.
"$SCRIPT_DIR/check-logging-hygiene.sh" "$ROOT" >/dev/null
bn_check 1 ok "logging hygiene" "no credential-shaped log calls"

# 1a-bis. Appearance seam — asserts light/dark is applied once via
# NSApp.appearance and the preference mapping isn't re-derived per surface.
# Prevents the class this gate was written for: three copies of the mapping,
# applied per-window, leaving every non-window surface on the system theme.
# Invisible whenever the app preference agrees with System Settings. <1s.
"$SCRIPT_DIR/check-appearance-seam.sh" "$ROOT" >/dev/null
bn_check 1 ok "appearance seam" "one mapping, applied app-wide"

# 1a-bis. Window surfaces — asserts each window's serve is ITS OWN, and that
# app-level facts (mcpMounted, the MCP handshake) are read off the fleet rather
# than off one window's serve. Written 19 Aug, repointed 20 Aug for the
# per-project serve — and NEVER WIRED until now, which is why two of its four
# invariants had already regressed by the time anyone ran it. A gate nothing
# invokes is a comment. <1s.
"$SCRIPT_DIR/check-window-surfaces.sh" >/dev/null
bn_check 1 ok "window surfaces" "per-window serve, app-level facts on the fleet"

# 1a-ter. Menu routing — asserts the menu bar sends commands to the front
# window rather than broadcasting them to all of them. The drift is measured:
# the broadcast count grew 16 → 19 between 28 Jul and 15 Aug 2026 because
# nothing failed when a new command took the easy path. <1s.
"$SCRIPT_DIR/check-menu-routing.sh" "$ROOT" >/dev/null
bn_check 1 ok "menu routing" "commands target a window, not every window"

# 1b. Bundle manifest coverage — asserts every runtime-data dir under
# bristlenose/ is covered by a datas entry in the spec. Prevents the
# C3-smoke-test BUG-3/4/5 class (data file in source, missing from bundle).
# ~60ms; fail-closed on parse errors.
"$SCRIPT_DIR/check-bundle-manifest.sh" "$ROOT" >/dev/null
bn_check 1 ok "bundle manifest" "every runtime dir covered by spec"

# 1c. Deployment floors: every app scheme and BristlenoseTests at 15.0, read from
# xcodebuild's resolved settings (docs/design-platform-policy.md §Pillar 3). The script
# existed from 3 Sep 2026 and five docs said the floors were "pinned" by it; nothing
# invoked it until 12 Sep. A few seconds; fails the build on drift.
"$SCRIPT_DIR/check-deployment-floors.sh" >/dev/null
bn_check 1 ok "deployment floors" "app 15.0, tests 15.0 (resolved by xcodebuild)"

# 1c-bis. Release holds (docs/testing/release-holds.json). A signed build exports the
# App Store .pkg, so an open hold on the app-store channel stops it here, in seconds,
# rather than at upload: a .pkg that is never built cannot be dragged into Transporter
# either. Ad-hoc dev builds are not held. Opened 8 Dec 2026 for study upgrade
# compatibility; check-pkg-shippable.sh repeats the check on the artefact itself.
if [ "$SIGN_IDENTITY" != "-" ]; then
    if ! _bn_hold_out=$(python3 "$ROOT/scripts/check-release-holds.py" --channel app-store 2>&1); then
        echo "error: the app-store channel is held — this build cannot ship to Apple:" >&2
        echo "$_bn_hold_out" >&2
        exit 1
    fi
    bn_check 1 ok "release holds" "none open on app-store"
fi

# 1c-ter. Migrations frozen (docs/design-schema-evolution.md R14). A signed build is
# uploaded to TestFlight, where it upgrades testers' studies; a migration it carries must
# already be registered and its study format archived, or the next build may change it
# under them. check-pkg-shippable.sh repeats this on the app inside the .pkg.
if [ "$SIGN_IDENTITY" != "-" ]; then
    if ! _bn_frozen_out=$(python3 "$ROOT/scripts/check-migrations-frozen.py" 2>&1); then
        echo "error: migrations not frozen — this build cannot leave the machine:" >&2
        echo "$_bn_frozen_out" >&2
        exit 1
    fi
    bn_check 1 ok "migrations frozen" "every migration registered, head archived"
    # The files a study keeps, by running this tree's own writers (R14): needs the
    # project's venv, so it is a second command. The .app's stamp is checked again
    # inside the .pkg by check-pkg-shippable.sh.
    if ! _bn_formats_out=$("$ROOT/.venv/bin/python" "$ROOT/scripts/build-file-corpus.py" --check-tree 2>&1); then
        echo "error: file formats not frozen — this build cannot leave the machine:" >&2
        echo "$_bn_formats_out" >&2
        exit 1
    fi
    bn_check 1 ok "file formats frozen" "sessions.json, study.json, people.yaml archived"
fi

if [ "$SIGN_IDENTITY" = "-" ]; then
    bn_check 1 warn "signing identity" \
        "ad-hoc (SIGN_IDENTITY=-) — identity, profile and notarytool checks SKIPPED"
fi

if [ "$SIGN_IDENTITY" != "-" ]; then
    # Capture output before grepping (SIGPIPE + pipefail trap —
    # see sign-sidecar.sh Timestamp= assertion for the full story).
    _identities=$(security find-identity -v -p codesigning)
    if ! grep -qF "$SIGN_IDENTITY" <<< "$_identities"; then
        echo "error: signing identity not found in keychain:" >&2
        echo "  $SIGN_IDENTITY" >&2
        echo "Install the Apple Distribution cert (see" >&2
        echo "docs/design-desktop-python-runtime.md §Signing strategy)." >&2
        exit 1
    fi
    bn_check 1 ok "signing identity" "found in keychain"

    if [ ! -f "$PROFILE_PATH" ]; then
        echo "error: provisioning profile not found at:" >&2
        echo "  $PROFILE_PATH" >&2
        echo "Install the '$PROFILE_NAME' profile from the Apple" >&2
        echo "Developer portal." >&2
        exit 1
    fi
    bn_check 1 ok "provisioning profile" "$PROFILE_NAME"

    if project_embeds_extension; then
        if [ ! -f "$EXT_PROFILE_PATH" ]; then
            echo "error: the project embeds the Background Assets extension, but its provisioning profile is not at:" >&2
            echo "  $EXT_PROFILE_PATH" >&2
            echo "Create the '$EXT_PROFILE_NAME' profile for $EXT_BUNDLE_ID in the Apple" >&2
            echo "Developer portal (Mac App Store, the Apple Distribution cert) and install it." >&2
            exit 1
        fi
        bn_check 1 ok "extension profile" "$EXT_PROFILE_NAME"
    fi

    # Notarytool keychain profile check is gated on commit 4 work.
    # Announce the expectation for now; sign-only runs don't need it.
    if ! xcrun notarytool history --keychain-profile "$NOTARY_PROFILE" \
        >/dev/null 2>&1; then
        echo "note: notarytool keychain profile '$NOTARY_PROFILE' not set up." >&2
        echo "      required for notarisation step (commit 4)." >&2
        echo "      set up: xcrun notarytool store-credentials \"$NOTARY_PROFILE\" ..." >&2
    fi
fi

bn_step_ok 1 elapsed=$((SECONDS-_bn_t1))

# ------------------------------------------------------------
# 1c. Swift unit suite (BristlenoseTests)
# ------------------------------------------------------------
# The only AUTOMATIC gate on the Swift target. CI does not build it at all
# (desktop/CLAUDE.md), pytest and ruff cannot see it, and /end-session's step 4
# is a ritual a session can skip — so without this a red suite reaches an
# archive. It already sat red on main for 10 commits under a close-out sentinel
# reading "tests": "passed" (31 Aug 2026, a stale Tab.allCases.count).
#
# Placed BEFORE the sidecar build, not after: a release run passes --force, so
# step 2 is ~10 minutes every time, and a compile break should not cost that
# first. ~3 min itself.
#
# Skipped on ad-hoc so dev iteration pays nothing — that loop is covered by
# /end-session, and a build that cannot archive cannot ship. SKIP_SWIFT_TESTS=1
# forces the skip on a signed build; it is deliberate and the report says so.
if [ "$SIGN_IDENTITY" = "-" ]; then
    bn_step_skip 1c phase=Verify name="Swift unit suite" \
        detail="ad-hoc build — the dev loop is covered by /end-session step 4"
elif [ "${SKIP_SWIFT_TESTS:-0}" = "1" ]; then
    bn_step_skip 1c phase=Verify name="Swift unit suite" \
        detail="SKIP_SWIFT_TESTS=1 — gate deliberately bypassed"
else
    bn_step_start 1c Verify "Swift unit suite" \
        narrative="BristlenoseTests. The only automatic gate on the Swift target — CI never builds it."
    _bn_t1c=$SECONDS
    if ! "$SCRIPT_DIR/test-swift.sh" --quiet; then
        bn_step_fail 1c detail="Swift suite red, or the test bundle failed to build"
        bn_done fail
        echo "error: Swift suite did not pass — see the failing test names above." >&2
        echo "       reproduce: desktop/scripts/test-swift.sh" >&2
        exit 1
    fi
    bn_step_ok 1c elapsed=$((SECONDS-_bn_t1c)) detail="BristlenoseTests green"
fi

# ------------------------------------------------------------
# 1d. StoreKit suite (EarlyAdopterStoreKitTests), in its own lane
# ------------------------------------------------------------
# The one suite that reads StoreKit's local test store. It cannot run in 1c on a
# Mac with the TestFlight/App Store copy registered: storekitagent then drops the
# test store's updates (30 Nov 2026). test-storekit.sh unregisters that copy for
# the run and registers it again on exit. This build is the one that ships
# StoreKit; build-dmg.sh does not call it, because the .dmg never reaches StoreKit.
# Same skips as 1c: ad-hoc builds, and SKIP_SWIFT_TESTS=1.
if [ "$SIGN_IDENTITY" = "-" ]; then
    bn_step_skip 1d phase=Verify name="StoreKit suite" \
        detail="ad-hoc build — StoreKit's test store needs a team-signed host"
elif [ "${SKIP_SWIFT_TESTS:-0}" = "1" ]; then
    bn_step_skip 1d phase=Verify name="StoreKit suite" \
        detail="SKIP_SWIFT_TESTS=1 — gate deliberately bypassed"
else
    bn_step_start 1d Verify "StoreKit suite" \
        narrative="EarlyAdopterStoreKitTests, with any TestFlight/App Store copy unregistered for the run."
    _bn_t1d=$SECONDS
    _sk_rc=0
    "$SCRIPT_DIR/test-storekit.sh" --quiet || _sk_rc=$?
    if [ "$_sk_rc" -ne 0 ]; then
        case "$_sk_rc" in
            1) _sk_why="StoreKit suite red, skipped, or nothing ran" ;;
            3) _sk_why="the test bundle failed to build" ;;
            4) _sk_why="suite ran, but a TestFlight/App Store copy was NOT registered again (paths above)" ;;
            *) _sk_why="could not set up the run (exit $_sk_rc)" ;;
        esac
        bn_step_fail 1d detail="$_sk_why"
        bn_done fail
        echo "error: StoreKit suite did not pass — see above." >&2
        echo "       reproduce: desktop/scripts/test-storekit.sh" >&2
        exit 1
    fi
    bn_step_ok 1d elapsed=$((SECONDS-_bn_t1d)) detail="EarlyAdopterStoreKitTests green"
fi

# ------------------------------------------------------------
# 2. Ensure the sidecar is fresh + signed (fetch ffmpeg + build + sign)
# ------------------------------------------------------------
# Collapsed onto the single orchestrator (replaces the old steps 2-4):
# ensure-sidecar.sh does fetch-ffmpeg + build-sidecar (--force = full clean
# rebuild for release) + sign BOTH ffmpeg/ffprobe AND the sidecar bundle under
# one identity, then deep-verifies. `_BRISTLENOSE_RELEASE=1` authorises the real
# identity (the IDE inner loop is refused one). Self-test (2a) + inventory (2b)
# run AFTER, against the freshly built+signed tree.
#
# (Trade-off, finding 19: this serialises the old fetch||build concurrency —
# ~10-30s of network fetch that used to hide under PyInstaller. Negligible on a
# ~25-minute release; kept simple. ensure can background the fetch later if it
# ever matters.)

bn_step_start 2 Build "Sidecar — fetch · build · sign" \
    log="$DESKTOP_DIR/build/ensure-sidecar.log" \
    narrative="Freezes the Python engine (PyInstaller), bundles FFmpeg, and signs every Mach-O under your identity."
_bn_t2=$SECONDS
export SIGN_IDENTITY
# --keep-venv: reuse the closure preflight resolved for THIS release rather
# than resolving a second time against a live index that has moved since.
# Degrades to a full resolve whenever the stamp does not match, so a run that
# skipped preflight still gets a fresh closure. See build-sidecar.sh layer V.
_BRISTLENOSE_RELEASE=1 "$SCRIPT_DIR/ensure-sidecar.sh" --force --keep-venv
bn_step_ok 2 elapsed=$((SECONDS-_bn_t2)) detail="built + signed under $SIGN_IDENTITY"

# ------------------------------------------------------------
# 2a. Bundle integrity self-test
# ------------------------------------------------------------
# Verifies that `doctor --self-test` ran against THIS bundle, by checking the
# stamp ensure-sidecar.sh wrote. It does NOT run the test — see the block below
# the step header for why it cannot, and what happened the month it tried.
#
# The test itself asserts every runtime-data file (React SPA, codebook YAMLs,
# LLM prompts, locales, theme, Alembic migrations) is present and non-trivial,
# catching the BUG-3/4/5 class — data file in source, missing from bundle.
# Spec→bundle complement to step 1b's source→spec check (which catches
# "forgot to add to spec"). This step catches "in spec but PyInstaller
# silently dropped it." See docs/walkthroughs/c3-smoke-test results.md
# for the post-mortem.
#
# This header said "Spawns the just-built sidecar binary" and "Runs the binary
# directly (single in-process exec, ~2-3s)" until 22 Sep 2026 — the pre-14-Jul
# behaviour, describing a step that had not worked that way for two months,
# and contradicting the block ten lines below it. It is corrected rather than
# deleted because the invited mistake is specific: read the header, conclude
# the step should exec the binary, "restore" that, and the gate silently skips
# on every build again. That is not hypothetical — it is what the block below
# records happening for a month.

bn_step_start 2a Verify "Bundle self-test" \
    narrative="Asserts doctor --self-test ran against THIS bundle — every runtime-data file present, checked pre-sign in step 2."
_bn_t2a=$SECONDS
SIDECAR_BIN="$DESKTOP_DIR/Bristlenose/Resources/bristlenose-sidecar/bristlenose-sidecar"
if [ ! -x "$SIDECAR_BIN" ]; then
    echo "error: sidecar binary not found or not executable: $SIDECAR_BIN" >&2
    exit 1
fi
# The self-test itself RUNS IN ensure-sidecar.sh (step 2), pre-sign. It cannot run
# here: sign-sidecar.sh applies com.apple.security.app-sandbox unconditionally, and a
# sandbox-signed binary aborts in _libsecinit_appsandbox when exec'd standalone
# (exit 133). This step used to attempt the exec and skip on that entitlement — which
# meant it skipped on EVERY build once the entitlement became unconditional
# (14 Jul 2026), so the only gate on "PyInstaller dropped a datas entry" was dead for
# the whole period it was most needed. Both release lanes call ensure-sidecar --force,
# so a release always rebuilds and always runs it.
#
# What remains here is the assertion that it happened, for THIS bundle: compare the
# stamp ensure-sidecar wrote against the bundle's own source fingerprint. A missing or
# stale stamp means the shipped tree was never checked — fail, don't warn.
SELFTEST_STAMP="$DESKTOP_DIR/Bristlenose/Resources/.bristlenose-sidecar.selftest-stamp"
SOURCE_STAMP="$DESKTOP_DIR/Bristlenose/Resources/bristlenose-sidecar/.source-stamp"
if [ ! -f "$SELFTEST_STAMP" ]; then
    echo "error: no bundle self-test stamp at $SELFTEST_STAMP" >&2
    echo "       This bundle has never been self-tested. Rebuild it:" >&2
    echo "         desktop/scripts/ensure-sidecar.sh --force" >&2
    exit 1
fi
_st_recorded="$(head -1 "$SELFTEST_STAMP" 2>/dev/null || echo "")"
_st_current="$(head -1 "$SOURCE_STAMP" 2>/dev/null || echo "")"
if [ -z "$_st_current" ] || [ "$_st_recorded" != "$_st_current" ]; then
    echo "error: bundle self-test stamp is stale" >&2
    echo "       self-tested: ${_st_recorded:-<none>}" >&2
    echo "       bundle is:   ${_st_current:-<unreadable>}" >&2
    echo "       Rebuild: desktop/scripts/ensure-sidecar.sh --force" >&2
    exit 1
fi
bn_step_ok 2a elapsed=$((SECONDS-_bn_t2a)) \
    detail="all runtime data present · self-tested pre-sign at ${_st_recorded:0:12}"

# ------------------------------------------------------------
# 2b. THIRD-PARTY-BINARIES.md staleness check (C5)
# ------------------------------------------------------------
# Asserts the supply-chain inventory is up to date with the venv that
# produced the bundle. Runs the regen script in --check mode; exits 1
# if the file would change. Avoids the "shipped a release with stale
# licence/version inventory" failure mode.
#
# Skipped when pip-licenses isn't installed (release extra not pulled
# in) — keeps non-release builds friction-free.

PYTHON_BIN="$ROOT/.venv/bin/python"
if [ -x "$PYTHON_BIN" ] && "$PYTHON_BIN" -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('piplicenses') else 1)" 2>/dev/null; then
    bn_step_start 2b Build "Supply-chain inventory"
    _bn_t2b=$SECONDS
    "$PYTHON_BIN" "$ROOT/scripts/generate-third-party-binaries.py" --check >/dev/null
    bn_step_ok 2b elapsed=$((SECONDS-_bn_t2b)) detail="THIRD-PARTY-BINARIES.md fresh"
elif [ "$SIGN_IDENTITY" != "-" ]; then
    # A check that could not run must report that it could not run
    # (docs/design-release-system-audit.md §3, the fail-open cluster).
    #
    # The skip below is correct for an ad-hoc dev build — friction-free is the
    # point. On a REAL signing identity it is a release build, and silently
    # skipping the only gate on "THIRD-PARTY-BINARIES.md is stale" means shipping
    # an unverified supply-chain inventory. That gate fired for real on 0.27.0
    # (build failure 2); losing it to a venv missing the release extra would be
    # invisible, which is the worst property a gate can have.
    echo "error: pip-licenses is not installed, so the supply-chain inventory" >&2
    echo "       cannot be verified — and this is a signed build." >&2
    echo "         .venv/bin/pip install -e '.[release]'" >&2
    echo "       For a deliberately unsigned local build, use SIGN_IDENTITY=-." >&2
    exit 1
else
    bn_step_skip 2b phase=Build name="Supply-chain inventory" detail="pip-licenses not installed (ad-hoc build)"
fi

# ------------------------------------------------------------
# 2c. App Store §2.5.2 static-string scan
# ------------------------------------------------------------
# App Store Connect's automated scan rejects any binary CONTAINING the
# literal `itms-services` (CPython ships it in urllib/parse.py; Homebrew's
# python@3.12 isn't built with --with-app-store-compliance) — even when the
# code never runs. Since 12 Sep 2026 the needles also include spaCy's model-download
# URLs (the NEEDLES tuple in check-sidecar-appstore-strings.py). The spec's
# `_strip_literals` calls rewrite them at freeze time; this gate is the
# independent backstop that the assembled bundle is clean. The literal is
# marshalled inside a zlib-compressed PYZ, so this gate decompresses the PYZ
# and scans code-object constants — a `strings`/`grep` on the bundle is a
# false negative and would NOT catch it. Runs for ad-hoc builds too (the
# string is present regardless of signing identity), so a stale strip is
# caught in the IDE inner loop, not at App Store upload.
bn_step_start 2c Verify "App Store string scan" \
    narrative="Decompresses the sidecar PYZ and scans for App-Store-noncompliant literals: itms-services and spaCy model-download URLs (§2.5.2)."
_bn_t2c=$SECONDS
"$SCRIPT_DIR/check-sidecar-appstore-strings.sh" \
    "$DESKTOP_DIR/Bristlenose/Resources/bristlenose-sidecar" >/dev/null
bn_step_ok 2c elapsed=$((SECONDS-_bn_t2c)) detail="no App-Store-noncompliant literal (NEEDLES) in PYZ or on disk"

# ------------------------------------------------------------
# 2d. Agent extension (.mcpb)
# ------------------------------------------------------------
# Packs desktop/mcpb/ into desktop/build/Bristlenose.mcpb — a plain zip,
# release-stripped of the dev handshake override — then check-mcpb.sh
# gates it (allowlisted members, settled manifest values, no Mach-O, no
# .env, no dev-override string). See docs/design-mcp-extension.md §4.
# Cheap (<1s); fails the build rather than shipping a broken or leaky
# extension. Embedding into Contents/Resources + the install button are
# the surface pass (handoff 2).
bn_step_start 2d Build "Agent extension (.mcpb)" \
    narrative="Packs the Claude Desktop extension and gates its contents."
_bn_t2d=$SECONDS
"$SCRIPT_DIR/build-mcpb.sh" >/dev/null
bn_step_ok 2d elapsed=$((SECONDS-_bn_t2d)) detail="Bristlenose.mcpb packed + gated"

# ------------------------------------------------------------
# 3-4. Signing — now performed inside ensure-sidecar (step 2)
# ------------------------------------------------------------
# Both sign-ffmpeg.sh and sign-sidecar.sh are invoked by ensure-sidecar.sh under
# a single identity, with a post-sign `codesign --verify --deep --strict`. No
# separate sign steps here.

# Ad-hoc runs stop here — xcodebuild with the manual-signing Release
# config requires a real Apple Distribution identity.
if [ "$SIGN_IDENTITY" = "-" ]; then
    bn_meta done_title="✓ Ad-hoc signing stage complete"
    bn_art "note" "skipped archive + export — Release config requires a real Apple Distribution identity"
    bn_art "next" "set SIGN_IDENTITY to the Apple Distribution cert to exercise the full pipeline"
    bn_done ok
    exit 0
fi

# ------------------------------------------------------------
# 5. xcodebuild archive
# ------------------------------------------------------------
# The Release config (pbxproj) is manual-signing against the Apple
# Distribution cert + "Bristlenose Mac App Store" profile. The Copy
# Sidecar Resources build phase picks up the signed tree from
# desktop/Bristlenose/Resources/bristlenose-sidecar/.

ARCHIVE_PATH="$DESKTOP_DIR/build/Bristlenose.xcarchive"
EXPORT_DIR="$DESKTOP_DIR/build/export"
PROJECT_DIR="$DESKTOP_DIR/Bristlenose"
EXPORT_OPTIONS="$PROJECT_DIR/ExportOptions.plist"
ARCHIVE_LOG="$DESKTOP_DIR/build/xcodebuild-archive.log"
EXPORT_LOG="$DESKTOP_DIR/build/xcodebuild-export.log"

rm -rf "$ARCHIVE_PATH" "$EXPORT_DIR"

# The sidecar was already built + signed with the real identity in step 2
# (ensure-sidecar --force). Skip the redundant in-archive "Ensure Sidecar Fresh"
# phase: xcodebuild inherits the exported real SIGN_IDENTITY but NOT the one-shot
# _BRISTLENOSE_RELEASE=1, so the phase's ensure-sidecar.sh would hit its own guard
# ("refusing to sign with a real identity outside build-all.sh") and the archive
# fails. Copy Sidecar Resources' check-sidecar-freshness.sh gate remains the
# independent backstop that the embedded bundle is current.
export BRISTLENOSE_SKIP_SIDECAR_ENSURE=1

bn_step_start 5 Build "Xcode archive" \
    log="$ARCHIVE_LOG" \
    narrative="Compiles + signs the native app shell. Opaque subprocess — tail the log for the live stream."
_bn_t5=$SECONDS
# BA_WHISPER turns the Background Assets adapter on in THIS archive only (the app target and the
# store configuration; never the .dmg lane, whose build-dmg.sh does not read this). Off unless the
# owner asks for an evidence build with BN_BA_WHISPER=1. A hand-run build-all.sh stays dark by
# default; scripts/release.sh's store row sets BN_BA_WHISPER=1 (design-whisper-delivery.md, D2).
BA_FLAG_ARGS=()
if [ "${BN_BA_WHISPER:-0}" = "1" ]; then
    BA_FLAG_ARGS=('SWIFT_ACTIVE_COMPILATION_CONDITIONS=$(inherited) BA_WHISPER')
    echo "note: BN_BA_WHISPER=1, so this archive compiles the Background Assets adapter in"
fi
if ! xcodebuild \
    -project "$PROJECT_DIR/Bristlenose.xcodeproj" \
    -scheme "Bristlenose Store" \
    -configuration Release \
    -destination "generic/platform=macOS" \
    -archivePath "$ARCHIVE_PATH" \
    BN_EMBED_BA=YES \
    ${BA_FLAG_ARGS[@]+"${BA_FLAG_ARGS[@]}"} \
    archive \
    > "$ARCHIVE_LOG" 2>&1; then
    bn_step_fail 5 detail="xcodebuild archive failed"
    bn_done fail
    echo "error: xcodebuild archive failed. tail:" >&2
    tail -50 "$ARCHIVE_LOG" >&2
    exit 1
fi
bn_step_ok 5 elapsed=$((SECONDS-_bn_t5)) detail="Release · manual-signed · Bristlenose.xcarchive"

# ------------------------------------------------------------
# 6. xcodebuild -exportArchive
# ------------------------------------------------------------

bn_step_start 6 Package "Export → .pkg" \
    narrative="Wraps the signed app in an App Store installer (method reads ExportOptions.plist)."
_bn_t6=$SECONDS
if ! xcodebuild \
    -exportArchive \
    -archivePath "$ARCHIVE_PATH" \
    -exportPath "$EXPORT_DIR" \
    -exportOptionsPlist "$EXPORT_OPTIONS" \
    > "$EXPORT_LOG" 2>&1; then
    bn_step_fail 6 detail="xcodebuild -exportArchive failed"
    bn_done fail
    echo "error: xcodebuild -exportArchive failed. tail:" >&2
    tail -50 "$EXPORT_LOG" >&2
    exit 1
fi

# method=app-store-connect produces a .pkg (App Store upload format),
# not a standalone .app. Steps 7–9 (release-binary check, profile sanity,
# notarisation + staple) need a .app, so when the export dir holds only
# a .pkg we fall back to the .app inside the .xcarchive — it's the same
# signed bundle, just unwrapped. Methods that emit .app directly
# (developer-id, mac-application) keep using $EXPORT_DIR as before.
EXPORTED_APP=$(find "$EXPORT_DIR" -maxdepth 2 -name "*.app" -type d | head -1)
EXPORTED_PKG=$(find "$EXPORT_DIR" -maxdepth 2 -name "*.pkg" -type f | head -1)
if [ -z "$EXPORTED_APP" ]; then
    ARCHIVE_APP=$(find "$ARCHIVE_PATH/Products/Applications" -maxdepth 1 -name "*.app" -type d | head -1)
    if [ -n "$ARCHIVE_APP" ] && [ -n "$EXPORTED_PKG" ]; then
        EXPORTED_APP="$ARCHIVE_APP"
        echo "note: app-store export produced .pkg only — using .app from xcarchive for downstream gates" >&2
    else
        bn_step_fail 6 detail="no .app found under export dir or xcarchive"
        bn_done fail
        echo "error: no .app found under $EXPORT_DIR or in $ARCHIVE_PATH/Products/Applications" >&2
        exit 1
    fi
fi
_bn_pkg_detail="$(basename "$EXPORTED_APP")"
[ -n "$EXPORTED_PKG" ] && _bn_pkg_detail="$(basename "$EXPORTED_PKG") · $(du -h "$EXPORTED_PKG" 2>/dev/null | cut -f1)"
bn_step_ok 6 elapsed=$((SECONDS-_bn_t6)) detail="$_bn_pkg_detail"

# ------------------------------------------------------------
# 7. check-release-binary.sh post-export
# ------------------------------------------------------------
# Scans every Mach-O in the exported .app for:
#   - BRISTLENOSE_DEV_* string literals (dev escape-hatch leak)
#   - get-task-allow entitlement (Debug-only; App-Store-rejected)
# Skips Contents/Resources/bristlenose-sidecar/* (Python strings
# expected; no Swift #if DEBUG invariant applies).

bn_step_start 7 Verify "Release-binary scan" \
    narrative="Scans every Mach-O for dev escape-hatch literals + the get-task-allow entitlement."
_bn_t7=$SECONDS
_bn_rb_log="$DESKTOP_DIR/build/check-release-binary.log"
if "$SCRIPT_DIR/check-release-binary.sh" "$EXPORTED_APP" > "$_bn_rb_log" 2>&1; then
    bn_step_ok 7 elapsed=$((SECONDS-_bn_t7)) detail="no BRISTLENOSE_DEV_* literals · no get-task-allow"
else
    bn_step_fail 7 log="$_bn_rb_log" detail="disallowed string or entitlement in a shipping binary"
    bn_done fail
    cat "$_bn_rb_log" >&2
    exit 1
fi

# ------------------------------------------------------------
# 8. Provisioning profile sanity check
# ------------------------------------------------------------
# Assert the embedded profile matches our bundle ID + team ID. Xcode
# sometimes embeds a stale or wrong profile when manual signing is
# misconfigured — easier to catch here than at App Store upload time.

bn_step_start 8 Verify "Provisioning profile" \
    narrative="Asserts the embedded profile matches our bundle ID + team ID."
_bn_t8=$SECONDS
EMBEDDED_PROFILE="$EXPORTED_APP/Contents/embedded.provisionprofile"
if [ ! -f "$EMBEDDED_PROFILE" ]; then
    echo "error: embedded.provisionprofile missing from exported app." >&2
    echo "check ExportOptions.plist and pbxproj signing settings." >&2
    exit 1
fi

# security cms -D decodes the PKCS#7 wrapper into an XML plist.
# PlistBuddy needs a real file (can't read stdin), so stage through
# desktop/build/.
PROFILE_DECODED="$DESKTOP_DIR/build/embedded-profile.plist"
security cms -D -i "$EMBEDDED_PROFILE" -o "$PROFILE_DECODED" 2>/dev/null

# The Mac App Store profile declares the entitlements using the
# com.apple.* reverse-DNS keys (NOT the iOS-style short keys).
PROFILE_APP_ID=$(/usr/libexec/PlistBuddy \
    -c "Print :Entitlements:com.apple.application-identifier" \
    "$PROFILE_DECODED")
PROFILE_TEAM_ID=$(/usr/libexec/PlistBuddy \
    -c "Print :Entitlements:com.apple.developer.team-identifier" \
    "$PROFILE_DECODED")

# application-identifier = "<TEAMID>.<bundle>".
EXPECTED_APP_ID="${TEAM_ID}.app.bristlenose"
if [ "$PROFILE_APP_ID" != "$EXPECTED_APP_ID" ]; then
    echo "error: embedded profile application-identifier mismatch." >&2
    echo "  expected: $EXPECTED_APP_ID" >&2
    echo "  found:    $PROFILE_APP_ID" >&2
    exit 1
fi
if [ "$PROFILE_TEAM_ID" != "$TEAM_ID" ]; then
    echo "error: embedded profile team ID mismatch." >&2
    echo "  expected: $TEAM_ID" >&2
    echo "  found:    $PROFILE_TEAM_ID" >&2
    exit 1
fi

# The extension's own profile, when the project embeds one: present, for ITS bundle id and the
# same team. An extension signed with the host's profile, or none, is rejected at upload.
if project_embeds_extension; then
    # An ExtensionKit extension embeds in Contents/Extensions (the NSExtension form used PlugIns).
    EXT_APPEX="$EXPORTED_APP/Contents/Extensions/BAExtension.appex"
    if [ ! -d "$EXT_APPEX" ]; then
        echo "error: the project embeds the Background Assets extension but $EXT_APPEX is not in the exported app." >&2
        exit 1
    fi
    EXT_EMBEDDED="$EXT_APPEX/Contents/embedded.provisionprofile"
    if [ ! -f "$EXT_EMBEDDED" ]; then
        echo "error: embedded.provisionprofile missing from the extension." >&2
        echo "check ExportOptions.plist maps $EXT_BUNDLE_ID to \"$EXT_PROFILE_NAME\"." >&2
        exit 1
    fi
    EXT_DECODED="$DESKTOP_DIR/build/embedded-ext-profile.plist"
    security cms -D -i "$EXT_EMBEDDED" -o "$EXT_DECODED" 2>/dev/null
    EXT_APP_ID=$(/usr/libexec/PlistBuddy -c "Print :Entitlements:com.apple.application-identifier" "$EXT_DECODED")
    EXT_TEAM_ID=$(/usr/libexec/PlistBuddy -c "Print :Entitlements:com.apple.developer.team-identifier" "$EXT_DECODED")
    if [ "$EXT_APP_ID" != "${TEAM_ID}.${EXT_BUNDLE_ID}" ] || [ "$EXT_TEAM_ID" != "$TEAM_ID" ]; then
        echo "error: the extension's embedded profile is for the wrong identity." >&2
        echo "  expected: ${TEAM_ID}.${EXT_BUNDLE_ID} / $TEAM_ID" >&2
        echo "  found:    $EXT_APP_ID / $EXT_TEAM_ID" >&2
        exit 1
    fi
    PROFILE_APP_ID="$PROFILE_APP_ID + $EXT_APP_ID"
fi
bn_step_ok 8 elapsed=$((SECONDS-_bn_t8)) detail="$PROFILE_APP_ID / $PROFILE_TEAM_ID"

# ------------------------------------------------------------
# 9. Notarisation + stapling
# ------------------------------------------------------------
# `notarytool` only accepts Developer ID-signed binaries — it explicitly
# rejects Apple Distribution-signed builds with "not signed with a valid
# Developer ID certificate". App Store / TestFlight builds are validated
# server-side after upload to App Store Connect, NOT via notarytool. So
# when `method=app-store(-connect)` we skip steps 9 and 10[a] entirely;
# the .pkg in $EXPORT_DIR is the alpha deliverable. Send it with
# `upload-testflight.sh`, which gates it first; Transporter.app remains the
# documented manual fallback, on that script's failure path.
#
# `ditto` is mandatory for zipping a .app for notarisation — plain
# `zip` mangles extended attributes and symlinks, producing a zip
# that notarytool rejects. Staple the .app (not the zip).

EXPORT_METHOD=$(/usr/libexec/PlistBuddy -c "Print :method" "$EXPORT_OPTIONS" 2>/dev/null || echo "")
case "$EXPORT_METHOD" in
    app-store|app-store-connect)
        bn_step_skip 9 phase=Verify name="Notarisation" detail="method=$EXPORT_METHOD (App Store Connect validates server-side)"
        SKIP_NOTARISE=1
        ;;
    *)
        SKIP_NOTARISE=0
        ;;
esac

if [ "$SKIP_NOTARISE" = "0" ]; then
bn_step_start 9 Verify "Notarisation" \
    narrative="Developer-ID path — submit to Apple, wait, then staple. (Skipped for App Store methods.)"
_bn_t9=$SECONDS
NOTARY_ZIP="$DESKTOP_DIR/build/$(basename "$EXPORTED_APP").zip"
rm -f "$NOTARY_ZIP"
ditto -c -k --sequesterRsrc --keepParent "$EXPORTED_APP" "$NOTARY_ZIP"
echo "    zip: $NOTARY_ZIP"

echo "    submitting to Apple notarisation service (this can take"
echo "    1–15 minutes; --wait blocks until Apple's response)..."
SUBMIT_LOG="$DESKTOP_DIR/build/notarytool-submit.log"
if ! xcrun notarytool submit "$NOTARY_ZIP" \
        --keychain-profile "$NOTARY_PROFILE" \
        --wait \
        --output-format plist \
        > "$SUBMIT_LOG" 2>&1; then
    echo "error: notarytool submit failed. tail:" >&2
    tail -50 "$SUBMIT_LOG" >&2
    exit 1
fi

# Extract the submission UUID from the plist-formatted output.
# `notarytool submit --output-format plist` writes a top-level dict
# with :id set to the UUID.
SUBMISSION_ID=$(
    /usr/libexec/PlistBuddy -c "Print :id" "$SUBMIT_LOG" 2>/dev/null || true
)
if [ -z "$SUBMISSION_ID" ]; then
    echo "error: could not extract submission UUID from notarytool output." >&2
    cat "$SUBMIT_LOG" >&2
    exit 1
fi

echo "    submission UUID: $SUBMISSION_ID"

# Don't trust `notarytool history` — it can show a cached prior run.
# Explicitly fetch this submission's log and assert Accepted.
LOG_JSON="$DESKTOP_DIR/build/notarytool-log.json"
xcrun notarytool log "$SUBMISSION_ID" \
    --keychain-profile "$NOTARY_PROFILE" \
    "$LOG_JSON"

STATUS=$(/usr/bin/python3 -c \
    'import json,sys; print(json.load(open(sys.argv[1])).get("status",""))' \
    "$LOG_JSON")

if [ "$STATUS" != "Accepted" ]; then
    echo "error: notarisation status '$STATUS' (expected Accepted)." >&2
    echo "log: $LOG_JSON" >&2
    /usr/bin/python3 -c \
        'import json,sys; d=json.load(open(sys.argv[1])); [print(i) for i in d.get("issues",[])[:10]]' \
        "$LOG_JSON" >&2
    exit 1
fi
echo "    status: Accepted" >&2

xcrun stapler staple "$EXPORTED_APP"
bn_step_ok 9 elapsed=$((SECONDS-_bn_t9)) detail="notarised + stapled"
fi  # end SKIP_NOTARISE guard

# ------------------------------------------------------------
# 10. Final verification battery
# ------------------------------------------------------------

if [ "$SKIP_NOTARISE" = "0" ]; then
xcrun stapler validate "$EXPORTED_APP"
bn_gate a ok "Notarisation staple" "stapler validate passed"
else
bn_gate a skip "Notarisation staple" "App Store validates server-side"
fi

# Local Gatekeeper assessment only makes sense for notarised Developer ID
# builds. Apple Distribution / App Store builds are validated server-side
# by App Store Connect after upload — spctl will always reject them locally
# because they lack the notarised-Developer-ID provenance Gatekeeper expects
# for standalone exec on this machine. For app-store flow we instead verify
# the .pkg installer signature with pkgutil.
if [ "$SKIP_NOTARISE" = "0" ]; then
    SPCTL_OUT=$(spctl -a -t exec -vv "$EXPORTED_APP" 2>&1)
    if ! grep -q "accepted" <<< "$SPCTL_OUT"; then
        echo "error: spctl did not accept the app." >&2
        echo "$SPCTL_OUT" >&2
        exit 1
    fi
    bn_gate b ok "Gatekeeper (spctl)" "accepted"
elif [ -n "$EXPORTED_PKG" ]; then
    PKGUTIL_OUT=$(pkgutil --check-signature "$EXPORTED_PKG" 2>&1)
    if ! grep -q "Status: signed by a developer certificate issued by Apple" <<< "$PKGUTIL_OUT" \
       && ! grep -q "Status: signed by a certificate trusted for current user" <<< "$PKGUTIL_OUT"; then
        echo "error: pkgutil did not accept the .pkg signature." >&2
        echo "$PKGUTIL_OUT" >&2
        exit 1
    fi
    bn_gate b ok "Installer signature" "signed, trusted for current user"
else
    bn_gate b skip "Installer signature" "no .pkg and notarisation skipped"
fi

codesign --verify --deep --strict --verbose=2 "$EXPORTED_APP" \
    2>"$DESKTOP_DIR/build/codesign-verify.log" \
    || { cat "$DESKTOP_DIR/build/codesign-verify.log" >&2; exit 1; }
bn_gate c ok "Code signature" "--deep --strict valid"

OUTER_BIN="$EXPORTED_APP/Contents/MacOS/Bristlenose"
OUTER_ENTS=$(codesign -d --entitlements :- "$OUTER_BIN" 2>/dev/null || true)
# Xcode may record the key with <false/>; only flag <true/>.
if grep -A1 "get-task-allow" <<< "$OUTER_ENTS" | grep -q "<true/>"; then
    echo "error: outer binary has get-task-allow=TRUE" >&2
    echo "$OUTER_ENTS" | sed 's/^/    /' >&2
    exit 1
fi
bn_gate d ok "get-task-allow" "absent (debug entitlement)"

CS_FLAGS=$(codesign -dvvv "$OUTER_BIN" 2>&1 || true)
if ! grep -qE "flags=.*runtime" <<< "$CS_FLAGS"; then
    echo "error: outer binary is NOT signed with Hardened Runtime (--options=runtime)" >&2
    echo "       set ENABLE_HARDENED_RUNTIME = YES in the Release config" >&2
    grep -E "^(Signature|CodeDirectory)" <<< "$CS_FLAGS" | sed 's/^/    /' >&2
    exit 1
fi
bn_gate d2 ok "Hardened Runtime" "flags include runtime"

REQ=$(codesign -d --requirements - "$OUTER_BIN" 2>&1 || true)
if ! grep -q "$TEAM_ID" <<< "$REQ"; then
    echo "error: designated requirement does not reference $TEAM_ID" >&2
    echo "$REQ" | sed 's/^/    /' >&2
    exit 1
fi
bn_gate e ok "Designated requirement" "references Team $TEAM_ID"

HOST_MANIFEST="$EXPORTED_APP/Contents/Resources/PrivacyInfo.xcprivacy"
SIDECAR_MANIFEST="$EXPORTED_APP/Contents/Resources/bristlenose-sidecar/PrivacyInfo.xcprivacy"
for m in "$HOST_MANIFEST" "$SIDECAR_MANIFEST"; do
    if [ ! -f "$m" ]; then
        echo "error: privacy manifest missing at expected path: $m" >&2
        echo "       (check Copy Bundle Resources phase in the xcodeproj.)" >&2
        exit 1
    fi
    if ! plutil -lint "$m" >/dev/null 2>&1; then
        echo "error: privacy manifest fails plutil -lint: $m" >&2
        plutil -lint "$m" >&2 || true
        exit 1
    fi
done
bn_gate f ok "Privacy manifests" "host + sidecar present, lint-clean"

# The bundled ffmpeg/ffprobe must be LGPL-2.1+: the app ships under Apple's EULA,
# which a GPL binary can't go out under. Read from the exported app, not
# Resources/: until 25 Nov 2026 the bundle carried a GPL build (x264, x265) and
# nothing looked. For app-store this is the archive's .app, which the .pkg wraps.
"$SCRIPT_DIR/check-ffmpeg-licence.sh" \
    "$EXPORTED_APP/Contents/Resources/ffmpeg" "$EXPORTED_APP/Contents/Resources/ffprobe" \
    >"$DESKTOP_DIR/build/ffmpeg-licence.log" 2>&1 \
    || { echo "error: the bundled FFmpeg is not an LGPL-2.1+ build:" >&2; cat "$DESKTOP_DIR/build/ffmpeg-licence.log" >&2; exit 1; }
bn_gate g ok "FFmpeg licence" "ffmpeg + ffprobe LGPL-2.1+, no GPL/x264/x265"

SIGN_MANIFEST="$DESKTOP_DIR/build/sign-manifest.json"
if [ "$SKIP_NOTARISE" = "0" ]; then
    bn_meta done_title="✓ Bristlenose.app notarised and stapled"
    bn_art "app" "$EXPORTED_APP"
    bn_art "archive" "$ARCHIVE_PATH"
    bn_art "sign manifest" "$SIGN_MANIFEST"
    bn_art "notary log" "$LOG_JSON"
else
    bn_meta done_title="✓ Ready for App Store Connect"
    _bn_size=$(du -h "$EXPORTED_PKG" 2>/dev/null | cut -f1)
    bn_art "artifact" "$EXPORTED_PKG"
    bn_art "size" "${_bn_size:-?} · ready for App Store Connect"
    bn_art "signed" "$SIGN_IDENTITY"
    bn_art "next" "desktop/scripts/upload-testflight.sh"
fi
bn_done ok
