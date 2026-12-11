# Study database migrations

Every file here is part of a contract with every researcher who has ever run
Bristlenose: their study's database was shaped by these files, and the next build
must open it with all their work. **Read `docs/design-schema-evolution.md` first.**

- **Start a new one with `scripts/new-migration.py "what it does"`.** It takes a
  random 12-hex-digit revision id (two branches that each add the "next number"
  collide) and the current head as its parent, and writes the obligations into the
  file's header.
- **A file a release has shipped never changes.** `tests/fixtures/released-migrations.json`
  records each one's git blob id; `tests/test_schema_rules.py` fails on any edit. Fix a
  mistake with a new migration.
- **Additive, guarded, frozen.** New tables, or columns that are nullable or have a
  `server_default` (mirrored in `models.py`). Every step guarded, because it also
  runs after `create_all()` on a brand-new study. Plain SQL and Alembic operations
  only; never import `bristlenose`.
- **It all runs in one transaction** (`run_migrations` in `bristlenose/server/db.py`),
  so never `COMMIT` inside a migration.
- **Prove it on every released format:** `tests/test_study_upgrade_corpus.py`
  upgrades every study format a release has ever written and compares every value.
  A deliberate change of meaning gets a `CONVERSIONS` entry with a verifier there.
- **Every build up to 0.49.0 refuses a study a new migration has touched.** Add
  migrations rarely.
