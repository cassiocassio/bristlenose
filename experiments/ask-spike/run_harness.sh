#!/bin/bash
# Run the Ask harness in the spike's Debug build against one study copy.
#
#   experiments/ask-spike/run_harness.sh STUDY_DIR PORT ROUTES [CONVS]
#
# Serves STUDY_DIR from this worktree's venv on PORT (outside the app's
# sandbox), launches the Debug build in External Server mode with the harness
# launch arguments, waits for it to quit, stops the serve, and prints where the
# app wrote the run. Use copies of the public Talismanic study, never a study
# you care about: prompt 10 hides quotes (and undoes it).
set -u
STUDY="$1"; PORT="$2"; ROUTES="$3"; CONVS="${4:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
APP="${ASK_APP:-/Users/cassio/Code/ask-spike-study/DerivedData/Build/Products/Debug/Bristlenose.app}"
LOG="$(dirname "$STUDY")/serve-$PORT.log"

"$ROOT/.venv/bin/bristlenose" serve "$STUDY" --port "$PORT" --no-open >"$LOG" 2>&1 &
SERVE=$!
for _ in $(seq 1 30); do
  /usr/bin/curl -sf -o /dev/null "http://127.0.0.1:$PORT/api/health" && break
  /bin/sleep 1
done

ARGS=(-BristlenoseAskHarness YES -BristlenoseAskRoutes "$ROUTES" -BristlenoseAskQuit YES)
[ -n "$CONVS" ] && ARGS+=(-BristlenoseAskConvs "$CONVS")
/usr/bin/open -n -W -a "$APP" --env "BRISTLENOSE_DEV_EXTERNAL_PORT=$PORT" --args "${ARGS[@]}"

kill "$SERVE" 2>/dev/null
wait "$SERVE" 2>/dev/null
echo "harness run: $(cat "$HOME/Library/Containers/app.bristlenose/Data/tmp/ask-harness-latest.txt")"
