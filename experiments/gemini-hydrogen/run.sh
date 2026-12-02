#!/bin/zsh
# One Gemini analyze run on a copy of a study's transcripts.
# Usage: GH_DIR=<runs folder> ./run.sh <name> <model> [LOW|MEDIUM|HIGH]
S=${GH_DIR:?set GH_DIR to the runs folder}
HERE="$(cd "$(dirname "$0")" && pwd)"
PY="$(git -C "$HERE" rev-parse --show-toplevel)/.venv/bin/python"
name=$1 model=$2 level=$3
cd $S/$name || exit 1
date -u +%FT%TZ > $S/$name.start
GH_THINKING=$level BRISTLENOSE_LLM_MODEL=$model /usr/bin/time -p \
  $PY $HERE/run.py analyze transcripts-raw --llm gemini -p fossda-$name > $S/$name.log 2>&1
echo "exit $?" >> $S/$name.log
date -u +%FT%TZ > $S/$name.end
echo "RUN-DONE $name $(grep -E 'Done in|exit' $S/$name.log | tr '\n' ' ')"
