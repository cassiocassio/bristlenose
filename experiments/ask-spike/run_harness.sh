#!/bin/bash
# Run the Ask harness in the spike's Debug build against one study copy.
#
#   experiments/ask-spike/run_harness.sh STUDY_DIR PORT ROUTES [CONVS]
#
# Serves STUDY_DIR from this worktree's venv on PORT (outside the app's
# sandbox), launches the Debug build in External Server mode with the harness
# launch arguments, waits for it to quit (or kills it after ASK_TIMEOUT
# seconds), stops the serve, and prints where the app wrote the run. Use
# copies of the public Talismanic study, never a study you care about:
# conversation 10 hides quotes (and undoes it).
set -u
STUDY="$1"; PORT="$2"; ROUTES="$3"; CONVS="${4:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
APP="${ASK_APP:-/Users/cassio/Code/ask-spike-study/DerivedData/Build/Products/Debug/Bristlenose.app}"
TIMEOUT="${ASK_TIMEOUT:-1800}"
LOG="$(dirname "$STUDY")/serve-$PORT.log"
LATEST="$HOME/Library/Containers/app.bristlenose/Data/tmp/ask-harness-latest.txt"

die() { echo "run_harness: $*" >&2; exit 1; }

# A stale serve on the port would pass the health check and the harness,
# which hides quotes, would run on whatever study it holds.
/usr/sbin/lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1 && die "port $PORT is already in use"
[ -d "$STUDY/bristlenose-output" ] || die "$STUDY has no bristlenose-output"

BRISTLENOSE_EXPERIMENTAL_AGENT=1 "$ROOT/.venv/bin/bristlenose" serve "$STUDY" --port "$PORT" --no-open >"$LOG" 2>&1 &
SERVE=$!
APP_PID=""
cleanup() {
  [ -n "$APP_PID" ] && kill "$APP_PID" 2>/dev/null
  kill "$SERVE" 2>/dev/null
  wait "$SERVE" 2>/dev/null
}
trap cleanup EXIT INT TERM

up=""
for _ in $(seq 1 30); do
  kill -0 "$SERVE" 2>/dev/null || die "serve exited; see $LOG"
  /usr/bin/curl -sf -o /dev/null "http://127.0.0.1:$PORT/api/health" && { up=1; break; }
  /bin/sleep 1
done
[ -n "$up" ] || die "serve never answered on $PORT; see $LOG"
# The served study must be the one asked for.
grep -q "$(basename "$STUDY")" "$LOG" || echo "run_harness: warning, $LOG does not name $(basename "$STUDY")" >&2

rm -f "$LATEST"
ARGS=(-BristlenoseAskHarness YES -BristlenoseAskRoutes "$ROUTES" -BristlenoseAskQuit YES)
[ -n "$CONVS" ] && ARGS+=(-BristlenoseAskConvs "$CONVS")
# Extra launch arguments, e.g. ASK_EXTRA="-BristlenoseAskNoCompaction YES".
[ -n "${ASK_EXTRA:-}" ] && read -r -a EXTRA <<< "$ASK_EXTRA" && ARGS+=("${EXTRA[@]}")
ENV_ARGS=(--env "BRISTLENOSE_DEV_EXTERNAL_PORT=$PORT")
[ "${BRISTLENOSE_DEBUG_ASK_NO_KEY:-}" = 1 ] && ENV_ARGS+=(--env "BRISTLENOSE_DEBUG_ASK_NO_KEY=1")
/usr/bin/open -n -a "$APP" "${ENV_ARGS[@]}" --args "${ARGS[@]}"
/bin/sleep 3
APP_PID=$(/usr/bin/pgrep -nf "$APP/Contents/MacOS/Bristlenose")
[ -n "$APP_PID" ] || die "the app did not start"

waited=0
while kill -0 "$APP_PID" 2>/dev/null; do
  /bin/sleep 5
  waited=$((waited + 5))
  [ "$waited" -ge "$TIMEOUT" ] && die "timed out after ${TIMEOUT}s; app killed"
done
APP_PID=""
[ -f "$LATEST" ] || die "the app quit without finishing a run (no $LATEST)"
echo "harness run: $(cat "$LATEST")"
