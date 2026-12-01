#!/usr/bin/env bash
# One sidecar build per checkout: prove a second run is held off.
#
# On 1 Dec 2026 two ensure-sidecar.sh runs 4 s apart in one checkout left a
# corrupt 410 MB bundle. sidecar-lock.sh serialises the writers. This runs the
# REAL ensure-sidecar.sh, build-sidecar.sh and sign-sidecar.sh from a copy of
# desktop/scripts in a temporary tree (so the lock, the log and every write
# land there, never in this checkout), with the expensive children stubbed.
#
# Cases: two simultaneous ensure-sidecar runs do not interleave and the second
# says it waited; the lock is released after; a lock left by a dead run is
# taken over; a live holder fails a run that will not wait, loudly and before
# it writes; build-sidecar.sh and sign-sidecar.sh are held off too; a nested
# build-sidecar.sh under a holder passes through and leaves the lock alone;
# a dry run does not wait.
#
# SIDECAR_LOCK_TEST_SRC points at another copy of desktop/scripts (mutation
# checks run against a mutated copy, never the live scripts).
#
# Usage: test-sidecar-lock.sh          Exit: 0 all passed · 1 a case failed
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SRC="${SIDECAR_LOCK_TEST_SRC:-$SCRIPT_DIR}"
TMP=$(mktemp -d "${TMPDIR:-/tmp}/bn-sidecar-lock-test.XXXXXX")
HOLDER=""
cleanup() {
    if [ -n "$HOLDER" ]; then
        pkill -P "$HOLDER" 2>/dev/null
        kill "$HOLDER" 2>/dev/null
    fi
    rm -rf "$TMP"
}
trap cleanup EXIT
PASS=0; FAIL=0
ok()  { echo "  ✓ $1"; PASS=$((PASS+1)); }
bad() { echo "  ✗ $1"; FAIL=$((FAIL+1)); }

# The bash that runs the scripts: ensure-sidecar.sh runs under /bin/bash (3.2 on
# macOS) as an Xcode build phase, so the helper is exercised there.
BASH32=/bin/bash

# Tree A: the real ensure-sidecar.sh + sidecar-lock.sh, every child it runs stubbed.
A="$TMP/a"
mkdir -p "$A/desktop/scripts" "$A/desktop/Bristlenose/Resources/bristlenose-sidecar" "$TMP/bin"
cp "$SRC/ensure-sidecar.sh" "$SRC/sidecar-lock.sh" "$A/desktop/scripts/"
EVENTS="$TMP/events"
cat > "$A/desktop/scripts/build-sidecar.sh" <<'SH'
#!/usr/bin/env bash
# Stub: a build that takes long enough for a second run to collide with it.
echo "$TAG start" >> "$EVENTS"
sleep 1.5
echo "$TAG end" >> "$EVENTS"
SH
for s in fetch-ffmpeg.sh build-mcpb.sh sign-ffmpeg.sh sign-sidecar.sh; do
    printf '#!/usr/bin/env bash\nexit 0\n' > "$A/desktop/scripts/$s"
done
chmod +x "$A/desktop/scripts/"*.sh
for b in ffmpeg ffprobe bristlenose-sidecar/bristlenose-sidecar; do
    printf '#!/bin/sh\n' > "$A/desktop/Bristlenose/Resources/$b"
    chmod +x "$A/desktop/Bristlenose/Resources/$b"
done
# codesign stub: every verify passes, and ffmpeg "carries" the sandbox entitlement.
printf '#!/bin/sh\necho com.apple.security.app-sandbox\nexit 0\n' > "$TMP/bin/codesign"
chmod +x "$TMP/bin/codesign"
export PATH="$TMP/bin:$PATH" EVENTS
unset BN_SIDECAR_LOCK_OWNER BN_SIDECAR_LOCK_WAIT_S
export BN_SIDECAR_LOCK_POLL_S=0.2
LOCK_A="$A/desktop/build/sidecar.lock"
LOG_A="$A/desktop/build/sidecar-lock.log"

ensure_a() {  # <tag> [args…] — run tree A's ensure-sidecar.sh with this tag
    local tag="$1"; shift
    TAG="$tag" "$BASH32" "$A/desktop/scripts/ensure-sidecar.sh" "$@"
}

# Hold tree <dir>'s lock from a background process, as a real run would. The
# holder never waits (a lock it cannot take would hang the harness), and the
# whole run stops if it did not get the lock: every later case needs it held.
hold() {  # <desktop-dir>
    BN_SIDECAR_LOCK_WAIT_S=0 "$BASH32" -c '. "$1/scripts/sidecar-lock.sh"
        sidecar_lock_acquire "holder for the test" || exit 1
        trap "sidecar_lock_release" EXIT
        sleep 60 & wait $!' _ "$1" >/dev/null 2>&1 &
    HOLDER=$!
    local n=0
    while [ "$(readlink "$1/build/sidecar.lock" 2>/dev/null | cut -d'|' -f1)" != "$HOLDER" ] \
        && kill -0 "$HOLDER" 2>/dev/null && [ $n -lt 50 ]; do
        sleep 0.1; n=$((n+1))
    done
    if [ "$(readlink "$1/build/sidecar.lock" 2>/dev/null | cut -d'|' -f1)" != "$HOLDER" ]; then
        bad "the test's holder could not take the lock: $(readlink "$1/build/sidecar.lock")"
        echo "$PASS passed, $FAIL failed"
        exit 1
    fi
}
unhold() {
    pkill -P "$HOLDER" 2>/dev/null   # the sleep, so the holder's wait returns
    kill "$HOLDER" 2>/dev/null
    wait "$HOLDER" 2>/dev/null
    HOLDER=""
}

echo "== test-sidecar-lock =="

# 1. Two ensure-sidecar.sh runs started together: the builds do not interleave.
: > "$EVENTS"
ensure_a one > "$TMP/out1" 2>&1 & p1=$!
sleep 0.3
ensure_a two > "$TMP/out2" 2>&1 & p2=$!
wait "$p1"; rc1=$?
wait "$p2"; rc2=$?
ev="$(tr '\n' ' ' < "$EVENTS")"
# Either may win on a loaded machine; what matters is that neither starts inside the other.
case "$ev" in
    "one start one end two start two end "|"two start two end one start one end ")
        ok "two simultaneous ensure-sidecar runs build one after the other" ;;
    *)  bad "two simultaneous ensure-sidecar runs interleaved: [$ev]" ;;
esac
[ "$rc1" -eq 0 ] && [ "$rc2" -eq 0 ] && ok "both runs succeed" \
    || bad "a run failed (exit $rc1, $rc2): $(cat "$TMP/out1" "$TMP/out2")"
told="$(cat "$TMP/out1" "$TMP/out2" | grep -c "waiting for another sidecar build")"
[ "$told" -eq 1 ] \
    && ok "the run that lost says it is waiting, and for whom" \
    || bad "expected one waiting message, saw $told: $(cat "$TMP/out1" "$TMP/out2")"
[ ! -e "$LOCK_A" ] && [ ! -L "$LOCK_A" ] \
    && ok "the lock is released when the runs end" \
    || bad "the lock outlived its runs: $(readlink "$LOCK_A")"
[ "$(grep -c 'event=acquired' "$LOG_A" 2>/dev/null)" -eq 2 ] \
    && [ "$(grep -c 'event=released' "$LOG_A" 2>/dev/null)" -eq 2 ] \
    && ok "each run logs its acquire and release" \
    || bad "the lock log is short: $(cat "$LOG_A" 2>/dev/null)"

# 2. A lock left by a run that died is taken over (a pid that has exited, and a
#    start time no live process has, so a reused pid cannot pass for it).
"$BASH32" -c 'exit 0' & dead=$!; wait "$dead"
mkdir -p "$(dirname "$LOCK_A")"
ln -sn "$dead|Thu Jan 1 00:00:00 1970|ensure-sidecar.sh --force" "$LOCK_A"
: > "$EVENTS"
if BN_SIDECAR_LOCK_WAIT_S=5 ensure_a three > "$TMP/out3" 2>&1 \
    && grep -q "three end" "$EVENTS" && grep -q "event=took-over" "$LOG_A"; then
    ok "a stale lock from a dead run is taken over, and the takeover logged"
else
    bad "a stale lock blocked the run: $(cat "$TMP/out3")"
fi

# 2b. Pid reuse: the lock's pid is running, but it is another process that started
#     later than the run that took the lock. That run is gone; take it over.
sleep 30 & stranger=$!
rm -f "$LOCK_A"
ln -sn "$stranger|Thu Jan 1 00:00:00 1970|ensure-sidecar.sh --force" "$LOCK_A"
: > "$EVENTS"
if BN_SIDECAR_LOCK_WAIT_S=2 ensure_a reuse > "$TMP/out3b" 2>&1 && grep -q "reuse end" "$EVENTS"; then
    ok "a lock whose pid now belongs to another process is taken over"
else
    bad "a reused pid passed for the lock's holder: $(cat "$TMP/out3b")"
fi
kill "$stranger" 2>/dev/null; wait "$stranger" 2>/dev/null

# 3. A live holder and a run that may not wait: loud failure, nothing built.
hold "$A/desktop"
: > "$EVENTS"
BN_SIDECAR_LOCK_WAIT_S=1 ensure_a four > "$TMP/out4" 2>&1; rc4=$?
if [ "$rc4" -ne 0 ] && grep -q "error: sidecar lock: another sidecar build still holds" "$TMP/out4" \
    && grep -q "kill $HOLDER" "$TMP/out4"; then
    ok "a run that times out on a live holder fails loudly, naming the holder's pid"
else
    bad "a held lock did not fail the run loudly (exit $rc4): $(cat "$TMP/out4")"
fi
[ ! -s "$EVENTS" ] && ok "…and it built nothing" || bad "it built while held: $(cat "$EVENTS")"
[ "$(readlink "$LOCK_A")" != "" ] && [ "${HOLDER:-x}" = "$(readlink "$LOCK_A" | cut -d'|' -f1)" ] \
    && ok "…and left the holder's lock alone" || bad "the holder's lock changed: $(readlink "$LOCK_A")"

# 4. A dry run writes nothing, so it does not wait for the holder.
if BN_SIDECAR_LOCK_WAIT_S=0 ensure_a five --dry-run > "$TMP/out5" 2>&1; then
    ok "a dry run does not wait for the lock"
else
    bad "a dry run was held off: $(cat "$TMP/out5")"
fi
unhold

# Tree B: the real build-sidecar.sh and sign-sidecar.sh. No .tool-versions and no
# bundle here, so either fails at once if it gets past the lock (build-sidecar.sh
# reading .tool-versions, sign-sidecar.sh finding no bundle): that is the tell.
B="$TMP/b"
mkdir -p "$B/desktop/scripts"
cp "$SRC/build-sidecar.sh" "$SRC/sign-sidecar.sh" "$SRC/sidecar-lock.sh" "$B/desktop/scripts/"
LOCK_B="$B/desktop/build/sidecar.lock"

# 5. build-sidecar.sh and sign-sidecar.sh are held off by a live holder.
hold "$B/desktop"
out="$(BN_SIDECAR_LOCK_WAIT_S=0 bash "$B/desktop/scripts/build-sidecar.sh" 2>&1)"; rc=$?
if [ $rc -ne 0 ] && grep -q "sidecar lock: another sidecar build still holds" <<<"$out" \
    && ! grep -q ".tool-versions" <<<"$out"; then
    ok "build-sidecar.sh is held off by a live holder"
else
    bad "build-sidecar.sh got past a held lock (exit $rc): $out"
fi
out="$(BN_SIDECAR_LOCK_WAIT_S=0 bash "$B/desktop/scripts/build-sidecar.sh" --deps-only 2>&1)"; rc=$?
[ $rc -ne 0 ] && grep -q "still holds" <<<"$out" \
    && ok "build-sidecar.sh --deps-only (it recreates the venv) is held off too" \
    || bad "--deps-only got past a held lock (exit $rc): $out"
if (( BASH_VERSINFO[0] > 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] >= 3) )); then
    out="$(BN_SIDECAR_LOCK_WAIT_S=0 SIGN_JOBS=1 bash "$B/desktop/scripts/sign-sidecar.sh" 2>&1)"; rc=$?
    if [ $rc -ne 0 ] && grep -q "still holds" <<<"$out" && ! grep -q "bundle not found" <<<"$out"; then
        ok "sign-sidecar.sh is held off by a live holder"
    else
        bad "sign-sidecar.sh got past a held lock (exit $rc): $out"
    fi
else
    echo "  - sign-sidecar.sh case skipped: it needs bash 4.3+, this is $BASH_VERSION"
fi
unhold

# 6. Nested: under a holder that exported its name, build-sidecar.sh passes the
#    lock (and stops at the missing .tool-versions instead), and leaves the lock held.
out="$("$BASH32" -c '. "$1/scripts/sidecar-lock.sh"
    sidecar_lock_acquire "parent" || exit 9
    before="$(readlink "$SIDECAR_LOCK")"
    BN_SIDECAR_LOCK_WAIT_S=0 bash "$1/scripts/build-sidecar.sh" 2>&1
    after="$(readlink "$SIDECAR_LOCK")"
    [ "$before" = "$after" ] && echo "LOCK-KEPT"
    sidecar_lock_release' _ "$B/desktop" 2>&1)"
if grep -q ".tool-versions" <<<"$out" && ! grep -q "still holds" <<<"$out"; then
    ok "a nested build-sidecar.sh passes through its parent's lock"
else
    bad "a nested build-sidecar.sh was held off by its own parent: $out"
fi
grep -q "LOCK-KEPT" <<<"$out" && ok "…and does not release the parent's lock" \
    || bad "the nested run released or replaced the parent's lock: $out"
[ ! -L "$LOCK_B" ] && ok "the parent's release removes it" || bad "lock left behind: $(readlink "$LOCK_B")"

echo "$PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
