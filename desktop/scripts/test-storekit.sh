#!/usr/bin/env bash
# Run EarlyAdopterStoreKitTests, the one suite that reads StoreKit's local test
# store, on a Mac that also has a TestFlight or App Store copy of the app.
#
# Why a lane of its own (30 Nov 2026). With a copy of app.bristlenose that
# carries an App Store receipt registered in LaunchServices, storekitagent
# resolves the bundle to the Sandbox store and drops every update the local test
# store sends ("No client for app.bristlenose in [XcodeTest]. Skipping."), so
# `Transaction.all` never sees the tests' purchases and every case reads an empty
# history. Measured A/B/A: red with /Applications/Bristlenose 2.app registered,
# 8/8 green with it unregistered (`lsregister -u`, app left on disk), red again
# once re-registered. The maintainer keeps that copy installed, so the general
# suite (test-swift.sh) cannot run this one; it skips it, and this script runs it:
#
#   1. Put back anything a crashed earlier run left unregistered.
#   2. Find every registered app.bristlenose with Contents/_MASReceipt/receipt.
#   3. `lsregister -u` each one, and check none is still listed.
#   4. Restart storekitagent (`kill -9`: it ignores SIGTERM, and `launchctl
#      kickstart` is refused under SIP). launchd starts it again on demand.
#   5. Build the test bundle and run only this suite, with BN_STOREKIT_LANE=1
#      passed to the test host (xcodebuild hands TEST_RUNNER_<NAME> to it as <NAME>).
#   6. On exit, however it exits: `lsregister -f -R` each copy (-R brings back its
#      Background Assets extension too), check each is listed again, and print it.
#
# A copy still installed while this runs launches from Finder as normal: opening
# it registers it again. If that happens mid-run, the suite's own probe
# (`requireTheStoreSyncs`) fails every case on one line that names the cause.
#
# Called by build-all.sh step 1d (the App Store path). Not by build-dmg.sh: the
# Developer-ID build never reaches StoreKit (`SubscriptionStore.make` is nil off
# the App Store channel).
#
# Verdict rules are test-swift.sh's (see its header): count `' failed on` and
# `' passed on`, check xcodebuild's own status, and fail if they disagree. Plus
# one of its own: a skipped case is a failure here, because the only reasons
# this suite skips are an unsigned host or the switch not reaching it, and
# either way nothing was tested.
#
# Usage:
#   desktop/scripts/test-storekit.sh [--quiet]
#   BN_DERIVED_DATA=<dir> desktop/scripts/test-storekit.sh   # private DerivedData
#
# Exit codes:
#   0  Suite green.
#   1  A case failed, skipped, or nothing ran.
#   2  Usage / environment error, or a copy could not be unregistered.
#   3  Build failed (compile break; no tests ran).
#   4  The suite ran, but a copy could not be registered again (the paths are printed).

set -euo pipefail
# A write to a closed pipe (`build-all.sh | tee`, then Ctrl-C kills tee) must fail
# the write, not kill the shell: a shell killed by SIGPIPE never runs its EXIT trap,
# and the trap is what puts the copies back.
trap '' PIPE

QUIET=0
case "${1:-}" in
  --quiet) QUIET=1 ;;
  "") ;;
  *) echo "usage: $(basename "$0") [--quiet]" >&2; exit 2 ;;
esac
say() { [ "$QUIET" -eq 1 ] || echo "$@"; }
# For the restore path: a message that cannot be written must not stop the restore.
note() { echo "$@" 2>/dev/null || true; }
warn() { echo "$@" >&2 2>/dev/null || true; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$SCRIPT_DIR/../Bristlenose"
SUITE=EarlyAdopterStoreKitTests
BUNDLE_ID=app.bristlenose
LSREGISTER="${BN_LSREGISTER:-/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister}"
# What a crashed run left unregistered. Outside the repo, so any clone's next run
# finds it, and beside the pytest run log (~/.cache/bristlenose/).
MARKER="${BN_STOREKIT_MARKER:-$HOME/.cache/bristlenose/storekit-lane-unregistered.txt}"

[ -d "$PROJECT_DIR" ] || { echo "not found: $PROJECT_DIR" >&2; exit 2; }
command -v xcodebuild >/dev/null 2>&1 || { echo "xcodebuild not on PATH" >&2; exit 2; }
[ -x "$LSREGISTER" ] || { echo "lsregister not found: $LSREGISTER" >&2; exit 2; }

# Every app.bristlenose LaunchServices knows, one path per line: the same list
# NSWorkspace gives storekitagent's side of the question, and the probe's.
# A failing lister fails the caller: "could not ask" must not read as "none registered".
# </dev/null: nothing here may eat the stdin of a loop that calls it.
registered_copies() {
  if [ -n "${BN_STOREKIT_LIST:-}" ]; then "$BN_STOREKIT_LIST" </dev/null; return; fi
  osascript -l JavaScript </dev/null -e '
    ObjC.import("AppKit");
    const urls = $.NSWorkspace.sharedWorkspace.URLsForApplicationsWithBundleIdentifier("'"$BUNDLE_ID"'");
    const out = [];
    for (let i = 0; i < urls.count; i++) out.push(urls.objectAtIndex(i).path.js);
    out.join("\n");'
}
receipted_copies() {
  local all p
  all=$(registered_copies) || return 2
  while IFS= read -r p; do
    [ -n "$p" ] && [ -f "$p/Contents/_MASReceipt/receipt" ] && printf '%s\n' "$p"
  done <<< "$all"
  return 0
}
# A herestring, not a pipe: under pipefail `grep -q` closing early can fail the
# lister with SIGPIPE and turn a match into "not registered".
is_registered() { local all; all=$(registered_copies) || return 1; grep -qxF -- "$1" <<< "$all"; }

# Register each path in the marker again; drop the marker only when all are back.
restore() {
  [ -s "$MARKER" ] || { rm -f "$MARKER"; return 0; }
  local p missing=0
  while IFS= read -r p; do
    [ -n "$p" ] || continue
    if [ ! -d "$p" ]; then
      warn "  no longer on disk, nothing to register: $p"
      continue
    fi
    "$LSREGISTER" -f -R "$p" </dev/null || true
    if is_registered "$p"; then
      note "  registered again: $p"
    else
      warn "  NOT registered again: $p"
      warn "    put it back by hand: $LSREGISTER -f -R '$p'  (or open the app once)"
      missing=1
    fi
  done < "$MARKER"
  [ "$missing" -eq 0 ] && rm -f "$MARKER"
  return "$missing"
}

if [ -s "$MARKER" ]; then
  echo "an earlier run left copies unregistered; putting them back first:"
  restore || { echo "could not restore them; not starting" >&2; exit 2; }
fi

# xcodebuild runs in the background and the script waits on it, because bash runs a
# trap only once the foreground child has returned: a TERM sent mid-suite would
# otherwise wait minutes, and a killer that escalates to KILL would leave the copies
# out. CHILD is that xcodebuild, stopped here if the script is.
CHILD=""
run_child() { "$@" & CHILD=$!; local rc=0; wait "$CHILD" || rc=$?; CHILD=""; return "$rc"; }

on_exit() {
  local rc=$?
  set +e
  trap '' INT TERM HUP
  [ -n "$CHILD" ] && kill "$CHILD" 2>/dev/null
  if [ -s "$MARKER" ]; then
    note "==> registering the App Store/TestFlight copies again"
    if ! restore; then
      [ "$rc" -eq 0 ] && rc=4
    fi
    # Let the agent resolve the bundle afresh for the installed copy too, rather
    # than keep what it learned while that copy was out.
    pkill -9 -x storekitagent 2>/dev/null
  fi
  exit "$rc"
}
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

copies=$(receipted_copies) || { echo "could not list the registered copies of $BUNDLE_ID" >&2; exit 2; }
if [ -n "$copies" ]; then
  mkdir -p "$(dirname "$MARKER")"
  printf '%s\n' "$copies" > "$MARKER"
  say "==> unregistering App Store/TestFlight copies of $BUNDLE_ID for this run"
  while IFS= read -r p; do
    "$LSREGISTER" -u "$p" </dev/null
    say "  unregistered: $p"
  done <<< "$copies"
  still=$(receipted_copies) || { echo "could not list the registered copies of $BUNDLE_ID" >&2; exit 2; }
  if [ -n "$still" ]; then
    echo "still registered after lsregister -u, so the test store would drop its updates:" >&2
    printf '  %s\n' "$still" >&2
    exit 2
  fi
else
  say "==> no App Store/TestFlight copy of $BUNDLE_ID registered"
fi

# A restart makes the agent resolve the bundle afresh. Harmless when it is not
# running; launchd starts it again on the first StoreKit call.
say "==> restarting storekitagent"
pkill -9 -x storekitagent 2>/dev/null || true

if [ -n "${BN_LOG_DIR:-}" ]; then
  LOG_DIR="$BN_LOG_DIR"; mkdir -p "$LOG_DIR"; KEEP_LOGS=1
else
  LOG_DIR="$(mktemp -d)"; KEEP_LOGS=0
fi
BUILD_LOG="$LOG_DIR/storekit-build.log"
TEST_LOG="$LOG_DIR/storekit-test.log"
RESULT_BUNDLE="$LOG_DIR/StoreKitTests.xcresult"
rm -rf "$RESULT_BUNDLE"

DEST='platform=macOS,arch=arm64'
BYPASS_A=BRISTLENOSE_SKIP_SIDECAR_ENSURE=1
BYPASS_B=BRISTLENOSE_ALLOW_STALE_SIDECAR=1
DD=()
[ -n "${BN_DERIVED_DATA:-}" ] && DD=(-derivedDataPath "$BN_DERIVED_DATA")
# Expanded with the `+` guard below: an empty array is "unbound" to set -u under
# /bin/bash 3.2 (test-swift.sh).

say "==> building test bundle"
build_rc=0
run_child env "$BYPASS_A" "$BYPASS_B" xcodebuild build-for-testing \
    -scheme Bristlenose -configuration Debug -destination "$DEST" \
    -project "$PROJECT_DIR/Bristlenose.xcodeproj" \
    ${DD[@]+"${DD[@]}"} "$BYPASS_A" "$BYPASS_B" > "$BUILD_LOG" 2>&1 || build_rc=$?
if [ "$build_rc" -ne 0 ]; then
  echo "BUILD FAILED (xcodebuild exit $build_rc); log: $BUILD_LOG" >&2
  grep -E "error:" "$BUILD_LOG" | sort -u 2>/dev/null | head -20 >&2 || true
  exit 3
fi

say "==> running $SUITE"
test_rc=0
run_child env "$BYPASS_A" TEST_RUNNER_BN_STOREKIT_LANE=1 xcodebuild test-without-building \
    -scheme Bristlenose -destination "$DEST" \
    -project "$PROJECT_DIR/Bristlenose.xcodeproj" \
    -only-testing:"BristlenoseTests/$SUITE" -resultBundlePath "$RESULT_BUNDLE" \
    ${DD[@]+"${DD[@]}"} > "$TEST_LOG" 2>&1 || test_rc=$?

set +e
passed=$(grep -oE "' passed on" "$TEST_LOG" | wc -l | tr -d ' ')
failed=$(grep -oE "' failed on" "$TEST_LOG" | wc -l | tr -d ' ')
skipped=$(grep -oE "' skipped on" "$TEST_LOG" | wc -l | tr -d ' ')
set -e

verdict=green
if [ "$failed" -gt 0 ]; then
  verdict=red
  echo "STOREKIT SUITE RED — $failed failed, $passed passed" >&2
  grep -E "' failed on" "$TEST_LOG" >&2 || true
  if [ -d "$RESULT_BUNDLE" ] && command -v python3 >/dev/null 2>&1; then
    echo "--- failure messages:" >&2
    xcrun xcresulttool get test-results summary --path "$RESULT_BUNDLE" 2>/dev/null \
    | python3 -c 'import json,sys
for f in json.load(sys.stdin).get("testFailures", []):
    name = f.get("testIdentifierString") or f.get("testName")
    print("  %s: %s" % (name, f.get("failureText", "")))' >&2 \
      || echo "  (could not read the result bundle)" >&2
  fi
elif [ "$skipped" -gt 0 ]; then
  verdict=red
  echo "STOREKIT SUITE NOT RUN — $skipped skipped, so nothing was tested." >&2
  echo "  It skips when the test host is not team-signed, or when BN_STOREKIT_LANE=1 did not reach it." >&2
elif [ "$test_rc" -ne 0 ]; then
  verdict=red
  echo "xcodebuild exited $test_rc with no failing test — suite did not report cleanly" >&2
  tail -30 "$TEST_LOG" >&2
elif [ "$passed" -eq 0 ]; then
  verdict=red
  echo "no test verdicts in output — nothing ran, or the reporter changed" >&2
  tail -30 "$TEST_LOG" >&2
fi

if [ "$verdict" = green ]; then
  say "StoreKit suite green — $passed passed, 0 failed"
  [ "$KEEP_LOGS" -eq 1 ] || rm -rf "$LOG_DIR"
  exit 0
fi
echo "logs kept: $LOG_DIR" >&2
exit 1
