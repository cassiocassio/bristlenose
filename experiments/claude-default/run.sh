#!/bin/zsh
# One Claude analyze run on a copy of a study's transcripts.
# Usage: CD_DIR=<runs folder> [CD_AUTO=1 CD_STRICT=1 CD_EFFORT=medium] ./run.sh <name> <model> <study-transcripts-raw>
S=${CD_DIR:?set CD_DIR to the runs folder}
HERE="$(cd "$(dirname "$0")" && pwd)"
PY="$(git -C "$HERE" rev-parse --show-toplevel)/.venv/bin/python"
name=$1 model=$2 src=$3
mkdir -p $S/$name && cp -R "$src" $S/$name/transcripts-raw || exit 1
cd $S/$name || exit 1
date -u +%FT%TZ > $S/$name.start
BRISTLENOSE_LLM_MODEL=$model /usr/bin/time -p \
  $PY $HERE/run.py analyze transcripts-raw --llm claude -p cd-$name > $S/$name.log 2>&1
echo "exit $?" >> $S/$name.log
date -u +%FT%TZ > $S/$name.end
echo "RUN-DONE $name $(grep -E 'Done in|exit' $S/$name.log | tr '\n' ' ')"
