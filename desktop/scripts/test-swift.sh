#!/usr/bin/env bash
# Run the Swift unit suite (BristlenoseTests) and report an honest verdict.
#
# This exists because pytest and ruff never look at the Swift target, so a
# Swift regression could sit red on `main` while every close-out truthfully
# recorded `tests: passed`. It is the one entry point for all three callers:
# `/end-session` Phase 1, `build-all.sh` step 1c, and CI's `mac-build.yml`
# (which runs it on `desktop/**` pushes to main — this header said CI did not
# build the Swift target until 29 Sep 2026, four weeks after it began to).
#
# It already did: `TabLeftPanelTests/everyCaseIsDecided()` asserted
# `Tab.allCases.count == 6` after baa1aa0e folded `codebookV2` into `codebook`
# and left the enum at five. Red for 10 commits; the sentinel written at
# 8fee4ead said tests passed (31 Aug 2026).
#
# Two traps are the reason this is a script rather than a paragraph telling you
# to run xcodebuild — a warning you have to remember is a warning you skip:
#
#   1. THE EXIT CODE OF A PIPED OR BACKGROUNDED RUN IS NOT XCODEBUILD'S. In a
#      shell without `pipefail` it is the LAST stage's status, so
#      `xcodebuild test … | tail` reports 0 on a red suite because `tail`
#      succeeded. The 31 Aug session was handed "exit code 0" by its own task
#      notification on a run that exited 65.
#   2. `grep "Test case.*failed"` MATCHES TEST NAMES. With xcodebuild's default
#      reporter a Swift Testing failure carries no `✘` and no "recorded an
#      issue" — but `failedDeclines()`, `failedRowsAreNotAnnounced()` and
#      `failedWithDiagnosticMapsToHeaderCase()` all contain the word and all go
#      on to say `passed`. A clean suite then reports six failures.
#
# The only anchor that means what it says is the verdict token `' failed on`
# — quote, space, word, trailing ` on`. This script counts those AND checks
# xcodebuild's own status, and fails if either says failure or if the two
# disagree (a disagreement means the reporter changed; do not paper over it).
#
# The sidecar ensure + freshness gate are bypassed deliberately: a unit-test
# run needs the Swift module to compile, not a current bundle, and without the
# bypass any session that touched frontend/ pays a multi-minute PyInstaller
# rebuild to run tests that never load the bundle. The two env vars are passed
# TWICE on build-for-testing — as environment AND as xcodebuild settings —
# because the Ensure phase's own shell does not see plain env (desktop/CLAUDE.md).
#
# Usage:
#   desktop/scripts/test-swift.sh [--quiet]
#   BN_DERIVED_DATA=<dir> desktop/scripts/test-swift.sh   # private DerivedData
#   desktop/scripts/test-swift.sh --green-here            # exit 0 iff this exact tree was green in this release run
#
# The green receipt (8 Oct 2026). Inside a release run (BN_RELEASE_RUN set), a
# green verdict writes desktop/build/swift-green.stamp: the run, the commit, and
# a fingerprint of the WHOLE working tree (HEAD + `git diff HEAD` + every
# untracked, unignored file's content) taken before the suite AND after it — a
# tree that moved while the suite ran gets no receipt. Every run deletes the
# receipt first, so a red run can never leave an older green behind. build-dmg.sh
# asks `--green-here` and skips its own run of this suite only on an exact match:
# build-all.sh has just passed it on the same tree, and the second run could only
# fail on the environment — a locked screen (incident 36), a host that exits
# mid-suite (41). Only this script writes or reads the receipt, so there is one
# format, and nothing but a real green can produce one: SKIP_SWIFT_TESTS in
# build-all never reaches here, so it cannot mint a receipt either.
#
# Exit codes:
#   0  Suite green.
#   1  One or more tests failed (names printed).
#   2  Usage / environment error.
#   3  Build failed (compile break — no tests ran).

set -euo pipefail

QUIET=0
GREEN_HERE=0
case "${1:-}" in
  --quiet) QUIET=1 ;;
  --green-here) GREEN_HERE=1 ;;
  "") ;;
  *) echo "usage: $(basename "$0") [--quiet | --green-here]" >&2; exit 2 ;;
esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
STAMP="$SCRIPT_DIR/../build/swift-green.stamp"

# macOS has `shasum` (Perl) and no `sha256sum`; Git Bash on Windows, where the
# runner's own test runs, has `sha256sum` (coreutils) and no `shasum`. Under
# `pipefail` a missing hasher failed tree_fingerprint and `set -e` ended the
# script before xcodebuild ran (0.44.0 strict CI). Both print `<hex>  <name>`.
if command -v shasum >/dev/null 2>&1; then SHA256=(shasum -a 256); else SHA256=(sha256sum); fi

# The working tree's identity: what the suite compiled and read (the test bundle
# also copies bristlenose/locales in, so desktop/ alone is too narrow). Empty when
# git cannot answer, and an empty fingerprint never matches and is never written.
tree_fingerprint() {
  local head
  head=$(git -C "$REPO_ROOT" rev-parse --verify HEAD 2>/dev/null) || return 0
  { printf '%s\n' "$head"
    git -C "$REPO_ROOT" diff HEAD --binary 2>/dev/null
    ( cd "$REPO_ROOT" && git ls-files -o --exclude-standard -z | xargs -0 "${SHA256[@]}" -- 2>/dev/null ) || true
  } | "${SHA256[@]}" | cut -c1-64
}

# test-storekit.sh unregisters the App Store/TestFlight copy of the app for its run
# and lists it here until it has put it back. A run killed outright (SIGKILL) leaves
# it out until the lane runs again, so say so wherever the Swift suite runs.
SK_MARKER="${BN_STOREKIT_MARKER:-$HOME/.cache/bristlenose/storekit-lane-unregistered.txt}"
if [ -s "$SK_MARKER" ]; then
  echo "warning: a test-storekit.sh run left these unregistered from LaunchServices:" >&2
  sed 's/^/  /' "$SK_MARKER" >&2
  echo "  run desktop/scripts/test-storekit.sh (it puts them back first), or lsregister -f -R <path>" >&2
fi

if [ "$GREEN_HERE" -eq 1 ]; then
  [ -n "${BN_RELEASE_RUN:-}" ] || exit 1
  [ -f "$STAMP" ] || exit 1
  want="run=$BN_RELEASE_RUN sha=$(git -C "$REPO_ROOT" rev-parse --verify HEAD 2>/dev/null) tree=$(tree_fingerprint)"
  case "$want" in *"sha= "*|*"tree=") exit 1 ;; esac
  [ "$(cat "$STAMP")" = "$want" ] || exit 1
  sha=$(git -C "$REPO_ROOT" rev-parse --short=8 HEAD)
  echo "green at $sha on this exact tree, earlier in run $BN_RELEASE_RUN"
  exit 0
fi

rm -f "$STAMP"
FP_BEFORE=""
[ -n "${BN_RELEASE_RUN:-}" ] && FP_BEFORE="$(tree_fingerprint)"
PROJECT_DIR="$SCRIPT_DIR/../Bristlenose"
[ -d "$PROJECT_DIR" ] || { echo "not found: $PROJECT_DIR" >&2; exit 2; }
command -v xcodebuild >/dev/null 2>&1 || { echo "xcodebuild not on PATH" >&2; exit 2; }

# Concurrent runs on the same scheme wedge in teardown — the tests pass and
# xcodebuild never returns (desktop/CLAUDE.md). Warn; don't refuse, since the
# match may be an unrelated build.
if pgrep -x xcodebuild >/dev/null 2>&1; then
  echo "warning: another xcodebuild is running — concurrent runs on this scheme can hang in teardown" >&2
fi

# BN_LOG_DIR lets a caller (CI) put the logs somewhere it can upload from.
# Unset, we use a temp dir and bin it on success.
if [ -n "${BN_LOG_DIR:-}" ]; then
  LOG_DIR="$BN_LOG_DIR"; mkdir -p "$LOG_DIR"
  trap 'rc=$?; [ "$rc" -eq 0 ] || echo "logs kept: $LOG_DIR" >&2' EXIT
else
  LOG_DIR="$(mktemp -d)"
  # Keep the logs when something went wrong — the failure branches print the
  # actionable lines, but a crash-before-report needs the whole file.
  trap 'rc=$?; if [ "$rc" -eq 0 ]; then rm -rf "$LOG_DIR"; else echo "logs kept: $LOG_DIR" >&2; fi' EXIT
fi
BUILD_LOG="$LOG_DIR/build.log"
TEST_LOG="$LOG_DIR/test.log"
# The result bundle is where a failure's MESSAGE lives. xcodebuild's default
# reporter prints `Test case '…' failed on …` and nothing else for a Swift
# Testing issue, so without this a CI failure arrives with no evidence at all
# (the SidebarFit harness went red on every Mac Build run for three days with
# its own trace sitting unread in an .xcresult nobody uploaded).
RESULT_BUNDLE="$LOG_DIR/BristlenoseTests.xcresult"
POOL_RESULT_BUNDLE="$LOG_DIR/PoolStarvationTests.xcresult"
POOL_TEST_LOG="$LOG_DIR/pool-test.log"
rm -rf "$RESULT_BUNDLE" "$POOL_RESULT_BUNDLE"

DEST='platform=macOS,arch=arm64'
BYPASS_A=BRISTLENOSE_SKIP_SIDECAR_ENSURE=1
BYPASS_B=BRISTLENOSE_ALLOW_STALE_SIDECAR=1

# A GitHub runner has no signing identity. Scoped to CI deliberately rather than
# applied always: locally the app is dev-signed, and the data-protection
# Keychain reads that some future test may want are entitlement-gated.
SIGNING=()
[ -n "${CI:-}" ] && SIGNING=(CODE_SIGNING_ALLOWED=NO)
# Always expand it with the `+` guard, never as a bare quoted [@]. Under macOS's
# stock /bin/bash (3.2) an EMPTY array is "unbound" to `set -u`, and the abort that
# follows exits 0: the script stops before building anything and reports green.
# Bash 5 does not do this, so it bites only where `env bash` finds /bin/bash, i.e.
# a clean Mac or VM with no Homebrew bash (measured in a macOS 15 guest, 25 Sep 2026).

# BN_DERIVED_DATA runs against a private DerivedData instead of the shared one.
# The shared one is locked while Xcode builds ("unable to attach DB … database
# is locked"), and a same-tree build there also fails signing on stale residue;
# a fresh path sidesteps both (desktop/CLAUDE.md). Costs a full compile.
DD=()
[ -n "${BN_DERIVED_DATA:-}" ] && DD=(-derivedDataPath "$BN_DERIVED_DATA")

# On macOS 15, Xcode 26.3's asset compiler crashes on the Icon Composer icon
# (AssetCatalogAgent, IBPlatformToolFailureException; CI and the macOS 15 guest
# since the v1 icon landed, 5 Dec 2026). The test build leaves it out and takes
# the AppIcon.appiconset beside it. Only the test build: a shipped build is made
# on a newer macOS, and its flattened AppIcon.icns is what macOS 15 shows.
ICON=()
[ "$(sw_vers -productVersion | cut -d. -f1)" -lt 26 ] && ICON=('EXCLUDED_SOURCE_FILE_NAMES=$(inherited) AppIcon.icon')

[ "$QUIET" -eq 1 ] || echo "==> building test bundle"
build_rc=0
env "$BYPASS_A" "$BYPASS_B" xcodebuild build-for-testing \
    -scheme Bristlenose -configuration Debug -destination "$DEST" \
    -project "$PROJECT_DIR/Bristlenose.xcodeproj" \
    ${SIGNING[@]+"${SIGNING[@]}"} ${DD[@]+"${DD[@]}"} ${ICON[@]+"${ICON[@]}"} \
    "$BYPASS_A" "$BYPASS_B" > "$BUILD_LOG" 2>&1 || build_rc=$?
if [ "$build_rc" -ne 0 ]; then
  echo "BUILD FAILED (xcodebuild exit $build_rc)" >&2
  grep -E "error:" "$BUILD_LOG" | sort -u | head -20 >&2 || true
  # The codesign failure carries no "error:" line, so the grep above prints
  # nothing and the gate reads as a compile break. It is not one. It is a
  # stale, UNSIGNED BristlenoseTests.xctest sitting inside Bristlenose.app's
  # PlugIns when the app's own signing step runs — the residue of a build that
  # died between linking the test bundle and signing it. Bit the 0.30.0 and
  # 0.31.0 releases (21 and 22 Sep 2026). The race that produced it is closed
  # by building the test bundle BESIDE the app (TARGET_BUILD_DIR on the test
  # target, project.pbxproj), so the app's signature never has to cover it —
  # but a residue already on disk from before that change still needs
  # removing once, and this message is how a session finds out.
  if grep -q "is not signed at all" "$BUILD_LOG" && grep -q "In subcomponent: .*BristlenoseTests.xctest" "$BUILD_LOG"; then
    _plug=$(grep -oE "In subcomponent: \S+BristlenoseTests\.xctest" "$BUILD_LOG" | head -1 | sed 's/^In subcomponent: //')
    echo "not a compile break: an unsigned BristlenoseTests.xctest is embedded in the app from an earlier build." >&2
    echo "  remove it and re-run:  rm -rf '${_plug}'" >&2
  fi
  exit 3
fi

[ "$QUIET" -eq 1 ] || echo "==> running BristlenoseTests (general)"
test_rc=0
env "$BYPASS_A" xcodebuild test-without-building \
    -scheme Bristlenose -destination "$DEST" \
    -project "$PROJECT_DIR/Bristlenose.xcodeproj" \
    -only-testing:BristlenoseTests -resultBundlePath "$RESULT_BUNDLE" \
    -skip-testing:BristlenoseTests/PoolStarvationTimeoutTests \
    ${SIGNING[@]+"${SIGNING[@]}"} ${DD[@]+"${DD[@]}"} > "$TEST_LOG" 2>&1 || test_rc=$?

# These tests deliberately block the cooperative executor. Swift Testing's
# .serialized orders their two cases, not unrelated suites sharing that pool.
# Keep their control/deadlines/known issue unchanged, but give the measurement
# its own process. BOTH invocations must pass before any green receipt exists.
[ "$QUIET" -eq 1 ] || echo "==> running executor-saturation tests (separate process)"
env "$BYPASS_A" xcodebuild test-without-building \
    -scheme Bristlenose -destination "$DEST" \
    -project "$PROJECT_DIR/Bristlenose.xcodeproj" \
    -only-testing:BristlenoseTests/PoolStarvationTimeoutTests \
    -resultBundlePath "$POOL_RESULT_BUNDLE" \
    ${SIGNING[@]+"${SIGNING[@]}"} ${DD[@]+"${DD[@]}"} > "$POOL_TEST_LOG" 2>&1 || test_rc=$?

# Preserve a combined human-readable log while independently checking that
# each invocation actually ran tests (a stale filter must not look green).
set +e
general_passed=$(grep -oE "' passed on" "$TEST_LOG" | wc -l | tr -d ' ')
pool_passed=$(grep -oE "' passed on" "$POOL_TEST_LOG" | wc -l | tr -d ' ')
set -e
cat "$POOL_TEST_LOG" >> "$TEST_LOG"

# `grep` exits 1 when it matches nothing, so under `set -e` + `pipefail` a suite
# with ZERO failures kills the script — exit 1, no output, indistinguishable from
# a red suite. This script's whole job is not to do that, and it did it anyway on
# its first green run (2 Sep 2026). `wc -l` prints 0 on empty input, so the
# counts are correct once errexit is out of the way.
set +e
passed=$(grep -oE "' passed on" "$TEST_LOG" | wc -l | tr -d ' ')
failed=$(grep -oE "' failed on" "$TEST_LOG" | wc -l | tr -d ' ')
set -e

# Skipped tests, by suite, on every run, green or red, quiet or not. "N passed"
# alone hid a whole suite switched off with `.disabled` (EarlyAdopterStoreKitTests,
# 29 Nov 2026) and one switched off by a condition that read false. One line per
# suite (nested suites keep their full path; a test with no suite is "(no suite)"):
# how many of its cases were skipped, and the first reason Swift Testing recorded.
# Best effort for the reason: the names come from the log, which is enough alone.
set +e
skipped_total=$(grep -oE "Test case '[^']+' skipped on" "$TEST_LOG" | wc -l | tr -d ' ')
skipped_suites=$(grep -oE "Test case '[^']+' skipped on" "$TEST_LOG" \
  | sed -E "s/^Test case '(.*)' skipped on$/\1/" \
  | awk '{ i = match($0, /\/[^\/]*$/); print (i ? substr($0, 1, i - 1) : "(no suite)") }' \
  | sort | uniq -c)
set -e
if [ -n "$skipped_suites" ]; then
  reasons=""
  if [ -d "$RESULT_BUNDLE" ] && command -v python3 >/dev/null 2>&1; then
    reasons=$(xcrun xcresulttool get test-results tests --path "$RESULT_BUNDLE" --compact 2>/dev/null \
      | python3 -c 'import json,sys
seen = {}
def walk(n):
    if n.get("nodeType") == "Test Case" and n.get("result") == "Skipped":
        ident = n.get("nodeIdentifier", "")
        suite = ident.rsplit("/", 1)[0] if "/" in ident else "(no suite)"
        for c in n.get("children", []):
            if c.get("nodeType") == "Skip Message" and suite not in seen:
                reason = c.get("name", "").replace("Test skipped: ", "", 1)
                seen[suite] = "no reason recorded" if reason == "Test skipped" else reason
    for c in n.get("children", []): walk(c)
for t in json.load(sys.stdin).get("testNodes", []): walk(t)
for s, r in seen.items(): print("%s\t%s" % (s, r))' 2>/dev/null) || reasons=""
  fi
  echo "skipped, not run ($skipped_total in all):"
  while read -r n suite; do
    reason=$(awk -F'\t' -v s="$suite" '$1 == s { print $2; exit }' <<< "$reasons")
    cases="cases"; [ "$n" -eq 1 ] && cases="case"
    echo "  $suite ($n $cases)${reason:+: $reason}"
  done <<< "$skipped_suites"
fi

if [ "$failed" -gt 0 ]; then
  echo "SWIFT SUITE RED — $failed failed, $passed passed" >&2
  grep -E "' failed on" "$TEST_LOG" >&2 || true
  # Each failure's own message, from the result bundle. Best effort: the verdict
  # above is already decided, so a missing tool or bundle only costs the detail.
  if [ -d "$RESULT_BUNDLE" ] && command -v python3 >/dev/null 2>&1; then
    for bundle in "$RESULT_BUNDLE" "$POOL_RESULT_BUNDLE"; do
      echo "--- failure messages (from $(basename "$bundle")):" >&2
      xcrun xcresulttool get test-results summary --path "$bundle" 2>/dev/null \
      | python3 -c 'import json,sys
for f in json.load(sys.stdin).get("testFailures", []):
    name = f.get("testIdentifierString") or f.get("testName")
    print("  %s: %s" % (name, f.get("failureText", "")))' >&2 \
        || echo "  (could not read the result bundle)" >&2
    done
  fi
  exit 1
fi

if [ "$test_rc" -ne 0 ]; then
  # No failing verdict token, yet xcodebuild is unhappy: a crash before the
  # suite reported, or the reporter changed shape. Either way the count above
  # is not evidence of green.
  echo "xcodebuild exited $test_rc with no failing test — suite did not report cleanly" >&2
  tail -30 "$TEST_LOG" >&2
  exit 1
fi

if [ "$general_passed" -eq 0 ] || [ "$pool_passed" -eq 0 ]; then
  echo "no test verdicts in output — nothing ran, or the reporter changed" >&2
  tail -30 "$TEST_LOG" >&2
  exit 1
fi

[ "$QUIET" -eq 1 ] || echo "Swift suite green — $passed passed, 0 failed"

# The green receipt (see the header): only in a release run, only if the tree the
# suite started on is the tree it finished on.
if [ -n "${BN_RELEASE_RUN:-}" ] && [ -n "$FP_BEFORE" ]; then
  FP_AFTER="$(tree_fingerprint)"
  if [ "$FP_AFTER" = "$FP_BEFORE" ]; then
    mkdir -p "$(dirname "$STAMP")"
    printf 'run=%s sha=%s tree=%s' "$BN_RELEASE_RUN" "$(git -C "$REPO_ROOT" rev-parse --verify HEAD)" "$FP_AFTER" > "$STAMP.tmp" \
      && mv "$STAMP.tmp" "$STAMP"
  else
    echo "note: the working tree changed while the suite ran — no green receipt written" >&2
  fi
fi
