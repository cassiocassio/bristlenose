#!/bin/zsh
# One ChatGPT `bristlenose run` on a copy of a folder of VTT interviews.
# Usage: NE_DIR=<runs folder> ./run.sh <name> <vtt folder> <lang> [redact]
#   <lang>   the interface language (BRISTLENOSE_LANG), which steers labels
#   redact   pass --redact-pii
# The model is whatever ships for ChatGPT (no BRISTLENOSE_LLM_MODEL), at its own
# effort. The ChatGPT re-measure's wrapper is used only to log refused requests
# verbatim (CG_ERRLOG); CG_EFFORT is left unset, so requests go out as shipped.
S=${NE_DIR:?set NE_DIR to the runs folder}
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(git -C "$HERE" rev-parse --show-toplevel)"
PY="$REPO/.venv/bin/python"
name=$1 src=$2 lang=$3 redact=$4
[[ -e $S/$name ]] && { echo "exists: $S/$name"; exit 1 }
mkdir -p $S/$name || exit 1
cp "$src"/*.vtt $S/$name/ || exit 1
flags=(--llm chatgpt --no-serve -p ne-$name)
[[ $redact == redact ]] && flags+=(--redact-pii)
date -u +%FT%TZ > $S/$name.start
CG_ERRLOG=$S/refusals.jsonl BRISTLENOSE_LANG=$lang /usr/bin/time -p \
  $PY $REPO/experiments/chatgpt-default/run.py run $S/$name $flags > $S/$name.log 2>&1
echo "exit $?" >> $S/$name.log
date -u +%FT%TZ > $S/$name.end
echo "RUN-DONE $name $(grep -E 'Done in|estimated|exit' $S/$name.log | tr '\n' ' ')"
