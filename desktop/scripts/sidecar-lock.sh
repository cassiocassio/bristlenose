# shellcheck shell=bash
# One sidecar build at a time per checkout. Sourced, never run.
#
# WHY
#
# On 1 Dec 2026 at 14:11 two ensure-sidecar.sh runs started 4 s apart in the
# same checkout, from two Claude sessions. Both rebuilt
# desktop/Bristlenose/Resources/bristlenose-sidecar at once, and together they
# left a 410 MB bundle whose self-test failed with "decompression resulted in
# return code -3". Nothing serialised them. This makes "one writer of the
# bundle at a time" a mechanism rather than a hope.
#
# WHAT IT DOES
#
# - sidecar_lock_acquire takes desktop/build/sidecar.lock for this checkout
#   (each worktree has its own desktop/build, so its own lock). The lock is a
#   symlink whose target names the holder: "<pid>|<start time>|<what>".
#   `ln -sn` creates it atomically and refuses if it exists, so two runs can
#   never both succeed, and the holder's name arrives with the lock.
# - A second run WAITS, printing who holds it, and goes ahead when the holder
#   is done. It gives up after BN_SIDECAR_LOCK_WAIT_S (default an hour, longer
#   than a --force rebuild) with an error naming the holder's pid.
# - It does NOT fail open, unlike tests/full_run_lock.py, whose shape this
#   follows otherwise. Two overlapping test runs are slow; two overlapping
#   sidecar builds are the corruption itself, so running anyway would bring
#   back the bug. A hung holder gets a loud error, and the fix is in it.
# - A lock whose holder has gone (killed, SIGKILLed by Xcode's Stop, a crash)
#   is taken over. The holder is "gone" when its pid is not running, or when
#   the pid now belongs to a process that started at a different time (pid
#   reuse), which is why the start time is in the lock.
# - Nested runs pass through: ensure-sidecar.sh holds the lock while it calls
#   build-sidecar.sh and sign-sidecar.sh, which take it too when run by hand.
#   The holder exports BN_SIDECAR_LOCK_OWNER; a child whose value matches the
#   live lock proceeds without taking or releasing it.
# - Every acquire, wait, takeover, timeout and release appends one line to
#   desktop/build/sidecar-lock.log.
#
# bash-3.2-SAFE: ensure-sidecar.sh runs as an Xcode build phase under /bin/bash.
#
# Use:
#   . "$SCRIPT_DIR/sidecar-lock.sh"
#   sidecar_lock_acquire "$(basename "$0") $*" || exit 1
#   trap 'sidecar_lock_release' EXIT     # and keep it in any later EXIT trap
#
# Env:
#   BN_SIDECAR_LOCK_WAIT_S   seconds to wait for a live holder; default 3600; 0 = don't wait
#   BN_SIDECAR_LOCK_POLL_S   seconds between looks; default 2
#
# Known gap: two runs that find the SAME stale lock within microseconds of each
# other can both take it over. The 1 Dec incident was 4 s apart.

_SIDECAR_LOCK_DESKTOP="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SIDECAR_LOCK="$_SIDECAR_LOCK_DESKTOP/build/sidecar.lock"
SIDECAR_LOCK_LOG="$_SIDECAR_LOCK_DESKTOP/build/sidecar-lock.log"
_SIDECAR_LOCK_MINE=""
_SIDECAR_LOCK_SINCE=0

# The process's start time, one line, spaces squeezed; empty if it isn't running.
_sidecar_lock_started() {
    ps -p "$1" -o lstart= 2>/dev/null | tr -s ' ' | sed 's/^ //; s/ $//' || true
}

_sidecar_lock_log() {
    printf '%s pid=%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$$" "$*" \
        >> "$SIDECAR_LOCK_LOG" 2>/dev/null || true
}

# Is the holder named by a lock value still the process that took it?
_sidecar_lock_alive() {
    local value="$1" pid rest start now
    pid="${value%%|*}"
    rest="${value#*|}"
    start="${rest%%|*}"
    case "$pid" in ''|*[!0-9]*) return 1 ;; esac
    now="$(_sidecar_lock_started "$pid")"
    if [ -n "$(_sidecar_lock_started $$)" ]; then
        # ps works here: running AND the same start time, or it's a reused pid.
        [ -n "$now" ] && [ "$now" = "$start" ]
    else
        # ps can't see processes (it can see this one, normally): pid only.
        kill -0 "$pid" 2>/dev/null
    fi
}

_sidecar_lock_who() {  # a lock value, for people
    local value="$1" rest
    rest="${value#*|}"
    printf 'pid %s, started %s: %s' "${value%%|*}" "${rest%%|*}" "${rest#*|}"
}

# Move a stale lock aside. If what we moved is not the stale value we judged
# (another run took it over in between), put it back.
_sidecar_lock_take_over() {
    local stale="$1" aside="$SIDECAR_LOCK.stale.$$" moved
    mv "$SIDECAR_LOCK" "$aside" 2>/dev/null || return 0
    moved="$(readlink "$aside" 2>/dev/null || true)"
    if [ "$moved" != "$stale" ]; then
        ln -sn "$moved" "$SIDECAR_LOCK" 2>/dev/null || true
        rm -f "$aside"
        return 0
    fi
    rm -f "$aside"
    echo "sidecar lock: taking over a lock left by a run that has ended ($(_sidecar_lock_who "$stale"))" >&2
    _sidecar_lock_log "event=took-over stale=\"$(_sidecar_lock_who "$stale")\""
}

sidecar_lock_acquire() {
    local what="$*" me cur waited start_s told=0
    local limit="${BN_SIDECAR_LOCK_WAIT_S:-3600}" poll="${BN_SIDECAR_LOCK_POLL_S:-2}"
    what="$(printf '%s' "$what" | tr '/|' '__')"   # no path separators in a link target
    mkdir -p "$(dirname "$SIDECAR_LOCK")" || {
        echo "error: sidecar lock: cannot create $(dirname "$SIDECAR_LOCK")" >&2
        return 1
    }

    # Nested: our parent holds it for us.
    if [ -n "${BN_SIDECAR_LOCK_OWNER:-}" ]; then
        cur="$(readlink "$SIDECAR_LOCK" 2>/dev/null || true)"
        if [ "$cur" = "$BN_SIDECAR_LOCK_OWNER" ] && _sidecar_lock_alive "$cur"; then
            _sidecar_lock_log "event=nested what=\"$what\" holder=\"$(_sidecar_lock_who "$cur")\""
            return 0
        fi
    fi

    me="$$|$(_sidecar_lock_started $$)|$what"
    start_s="$(date +%s)"
    while :; do
        if ln -sn "$me" "$SIDECAR_LOCK" 2>/dev/null; then
            break
        fi
        cur="$(readlink "$SIDECAR_LOCK" 2>/dev/null || true)"
        [ -n "$cur" ] || continue   # released between our ln and readlink: try again
        if ! _sidecar_lock_alive "$cur"; then
            _sidecar_lock_take_over "$cur"
            continue
        fi
        waited=$(( $(date +%s) - start_s ))
        if [ "$waited" -ge "$limit" ]; then
            echo "error: sidecar lock: another sidecar build still holds this checkout after ${waited} s" >&2
            echo "       ($(_sidecar_lock_who "$cur"))." >&2
            echo "       If that run is hung, stop it: kill ${cur%%|*}. A lock whose run has ended is" >&2
            echo "       taken over by itself; never delete $SIDECAR_LOCK while its run is alive." >&2
            _sidecar_lock_log "event=gave-up what=\"$what\" waited_s=$waited holder=\"$(_sidecar_lock_who "$cur")\""
            return 1
        fi
        if [ "$told" = 0 ]; then
            echo "warning: sidecar lock: waiting for another sidecar build in this checkout ($(_sidecar_lock_who "$cur")). This run starts by itself when that one ends; giving up after ${limit} s." >&2
            _sidecar_lock_log "event=waiting what=\"$what\" holder=\"$(_sidecar_lock_who "$cur")\""
            told=1
        fi
        sleep "$poll"
    done
    waited=$(( $(date +%s) - start_s ))
    _SIDECAR_LOCK_MINE="$me"
    _SIDECAR_LOCK_SINCE="$(date +%s)"
    BN_SIDECAR_LOCK_OWNER="$me"
    export BN_SIDECAR_LOCK_OWNER
    [ "$told" = 1 ] && echo "sidecar lock: the other build has ended; going ahead" >&2
    _sidecar_lock_log "event=acquired what=\"$what\" waited_s=$waited"
    return 0
}

# Safe in an EXIT trap under `set -e`: never fails, and does nothing unless
# this process took the lock (a nested run leaves its parent's lock alone).
sidecar_lock_release() {
    local cur
    [ -n "${_SIDECAR_LOCK_MINE:-}" ] || return 0
    cur="$(readlink "$SIDECAR_LOCK" 2>/dev/null || true)"
    if [ "$cur" = "$_SIDECAR_LOCK_MINE" ]; then
        rm -f "$SIDECAR_LOCK" 2>/dev/null || true
        _sidecar_lock_log "event=released held_s=$(( $(date +%s) - _SIDECAR_LOCK_SINCE ))"
    fi
    _SIDECAR_LOCK_MINE=""
    return 0
}
