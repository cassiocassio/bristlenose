#!/bin/bash
# PreToolUse hook: the FIRST time a session edits a file that defines or reads a
# persisted study format, inject the schema-evolution rulebook's obligations into
# context. Once per session (sentinel keyed on session_id), non-blocking: a nudge,
# never a gate. The gates are the tests it names.
#
# Why this exists: until Dec 2026 the schema changed "with casual abandon" and the
# only check was "the current build works". On 8 Dec 2026 a branch build stamped
# the owner's trial studies with migrations main didn't have, and main refused them.
# On 10 Dec 2026 two real studies from earlier releases could not open at all. The
# rulebook (docs/design-schema-evolution.md) and its tests now hold the line; this
# hook makes sure a session that starts touching a format has read them BEFORE the
# first edit, not after a red corpus test.
#
# Matches on the absolute path (the repo dir and the package dir are both named
# bristlenose, so repo-relative slicing is unsafe; see frontend-stale-reminder.sh).

INPUT=$(cat)
FILE_PATH=$(echo "$INPUT" | jq -r '.tool_input.file_path // empty')
[ -z "$FILE_PATH" ] && exit 0

case "$FILE_PATH" in
  */bristlenose/server/alembic/versions/*.py) ;;
  */bristlenose/server/models.py) ;;
  */bristlenose/server/db.py) ;;
  */bristlenose/server/study_format.py) ;;
  */bristlenose/curation_counts.py) ;;
  */bristlenose/study_marker.py | */bristlenose/session_registry.py | */bristlenose/manifest.py) ;;
  */CurationCountsReader.swift | */GetInfoReaders.swift | */SourceFilesReader.swift) ;;
  *) exit 0 ;;
esac

SESSION_ID=$(echo "$INPUT" | jq -r '.session_id // "nosession"')
SENTINEL="${TMPDIR:-/tmp}/bn-persisted-format-${SESSION_ID}"
[ -f "$SENTINEL" ] && exit 0
: > "$SENTINEL"

MSG="You are editing a file that defines or reads a persisted study format. Read docs/design-schema-evolution.md (the rulebook, owner's promise: an old study opens in any newer build with all its work, or is refused untouched; never half-upgraded) BEFORE changing it. The mechanical rules, each a failing test: (1) a migration a release shipped never changes (tests/fixtures/released-migrations.json, tests/test_schema_rules.py); fix mistakes with a NEW migration. (2) Start a migration with scripts/new-migration.py: random 12-hex id, never the next number (two branches each adding 030 collide). (3) Migrations never import bristlenose; plain SQL and Alembic ops only, every step guarded (it also runs after create_all on a new study). (4) Additive only: new tables, or columns nullable / with a server_default, mirrored in models.py with the same default. Rename/drop/re-mean = expand then contract. (5) tests/test_study_upgrade_corpus.py upgrades every released study format (tests/fixtures/study-corpus, one per distinct schema, built by each tag's own code) and compares EVERY value; a deliberate conversion needs a CONVERSIONS entry with a verifier, never a skip. A red corpus test means your change breaks a real researcher's study: fix the change, not the expected data. (6) Readers of an un-upgraded study (curation_counts.py, the Mac's SQL readers) must work on every format: tests/test_curation_counts_kinds.py. (7) After a release is tagged, run scripts/build-study-corpus.py and commit the new fixture and register (tests/test_schema_rules.py fails until you do). Builds up to 0.49.0 refuse any study a new migration touched, so add migrations rarely."

jq -n --arg msg "$MSG" '{hookSpecificOutput: {hookEventName: "PreToolUse", additionalContext: $msg}}'
exit 0
