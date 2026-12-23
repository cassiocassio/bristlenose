---
status: current
last-trued: 2026-10-11
trued-against: project.conf's eight CHANNELS incl. Copr plus CHANNELS_FOLLOW=winget; after-<channel>/<version> holds in release.sh verify; release.yml's seven jobs with trigger-copr needs verify-pypi; snap.yml building on every push and stamping a version suffix
---

# Release channels — the one-page map

> **Superseded 23 Aug 2026 — the `pypi` required-reviewer hold was REMOVED.**
> A tag push now publishes. Everything below that describes the publish job
> waiting for an approval is history, kept because the reasoning for the
> ordering still holds; only the act that lands the release moved from the
> approval to the tag. The replacement gate is the job graph:
> `publish → build → ci(strict-macos: true)`, asserted by
> `check-release-ready.sh`'s `publish gate` row. See `CLAUDE.md` § Release
> timing and `scripts/release.sh`.


Eight lockstep channels, plus winget as a follower (below). **Nothing takes a `--destination` flag.** You choose a channel by
choosing a *script* or a *trigger*, and the two Mac channels share almost nothing
but the sidecar.

| Channel | You do | Trigger | Artefact | Lifespan |
|---|---|---|---|---|
| **PyPI** | **push the tag** | tag `v*` | sdist + wheel | permanent |
| **GitHub Release** | *(nothing)* | same tag push | auto notes + assets | permanent |
| **Homebrew** | *(nothing)* | same tag push, after PyPI | tap formula bump | permanent |
| **Snap** | `release.sh run` dispatches edge; stable is a separate Tier 2 dispatch (`--ref vX.Y.Z`), or promote the tested edge revision on the dashboard | `workflow_dispatch`; **the ref is the channel** — `--ref main` → edge, `--ref vX.Y.Z` → stable | `.snap` → edge/stable | permanent |
| **Fedora Copr** | *(nothing)* | same tag push, **after `verify-pypi`** | RPM, `fedora-43-x86_64` | permanent |
| **Website** | maintainer rsync | you, locally | changelog + docs | — |
| **TestFlight** | `build-all.sh` → `upload-testflight.sh` | you, locally | `.pkg` → ASC | **90 days** |
| **Developer-ID `.dmg`** | `build-dmg.sh` → `upload-dmg.sh` | you, locally | `.dmg` → bristlenose.app | **30 days from the *build*** |

**winget is not a row: it is a *follower*.** The first version (0.36.0) was submitted by
hand on 9 Oct 2026; Microsoft's moderator merged it on 11 Nov 2026 (microsoft/winget-pkgs#449372), so the 0.37.0+ submissions are unblocked. `release.sh` does not run
it. `release.sh verify` probes it and reports it under *following*, with a `pending` state
backed by the open PR, and keeps it out of the exit code (`CHANNELS_FOLLOW` in
`scripts/project.conf`; `docs/design-channel-version-lag.md` §5.2). Procedure:
`docs/release-winget.md`.

---

## The PII model pack is an artefact, not a channel — and its clock runs the other way

`en_core_web_lg`, ~425 MB, self-hosted. It is deliberately **not** a row in the
table above: no release ships it, and pushing a tag does not publish it. It is
fetched *by* two of the channels — the `.dmg` over plain HTTPS, TestFlight/MAS
through Background Assets — while the CLI gets its copy from PyPI via `spacy
download` and never touches our host.

That inverts the expiry model the two Mac rows describe. A `.dmg` is stale after
30 days and a TestFlight build after 90, and in both cases the *artefact* dies
while the world stands still. The pack has no expiry at all and the opposite
obligation: **every shipped version that references it needs it to stay
reachable and byte-identical, indefinitely.** Replacing it in place breaks
installed copies; letting the host lapse breaks them just as thoroughly, and
neither shows up in any channel's own verification.

So it gets a preflight row of its own — `PII pack` in
`scripts/check-release-ready.sh`, reading `PII_PACK_URL` and `PII_PACK_SHA256`
from `scripts/project.conf`. Unreachable is `bad`; reachable but unpinned is
`warn`, because without a pin a swapped artefact is undetectable; a sha
mismatch is `bad`. Both keys are **empty until the pack is hosted**, and while
they are the row prints nothing rather than nagging on every unrelated release.
Exercised as shell, not grepped: `tests/test_pii_pack_probe.py`.

## One tag push does seven things

Pushing tag `v*` fires `release.yml`, which runs **seven** jobs. The spine is
`ci → build → publish`; `github-release`, `verify-pypi` and `notify-homebrew`
then hang off `publish` as **parallel siblings**, none of which gates another.
**`trigger-copr` is the exception** — it is `needs: verify-pypi`, never
`publish`, because Source0 is fetched from PyPI during the Copr build and would
otherwise race the CDN. The required-reviewer hold that used to park the spine
was removed 23 Aug 2026; `check-release-ready.sh`'s `publish gate` row now
asserts the `publish → build → ci(strict)` chain instead, and fails if it
breaks. There is no separate "make a GitHub release" step — it is job four.

```
ci → build (sdist, wheel, SBOMs, attestation) → publish (PyPI)
   ├→ github-release   (gh release create --generate-notes)
   ├→ verify-pypi ──────→ trigger-copr   (Copr; needs verify-pypi, NOT publish)
   └→ notify-homebrew  (repository_dispatch → cassiocassio/homebrew-bristlenose)
```

> _Trued 20 Sep 2026._ The heading and lede said **six**, and the diagram had no
> `trigger-copr` row at all — while this doc's own front-matter said seven and
> the prose named the job. The one job whose ordering is load-bearing was the
> one missing from the picture a reader scans. `release.yml:229`.

So **PyPI, the GitHub Release, and Homebrew are one action, not three.** Homebrew
is downstream of PyPI: the tap workflow polls `pypi.org` for the new version
before bumping the formula, so it can only succeed once PyPI has actually
accepted the upload.

**Snap is the exception — but the exception is PUBLISHING, not building.** Its
`push`/`pull_request` triggers were restored on 8 Aug 2026: `build` runs on every
push to main and every PR. What stays manual is `publish-edge`, which is
`workflow_dispatch`-only. The distinction is the one `snap.yml`'s own header was
written to preserve, and this paragraph had collapsed it — a stale claim that
made the channel look dormant when only its publish half is.

**What an edge snap claims (3 Sep 2026).** Edge builds `--ref main`, and
`__init__.py` already carries the released number by the time snap runs, so an
edge build after the tag used to announce a released `X.Y.Z` while containing
main-plus-drift. It now carries `+git.<sha>` unless HEAD is exactly a release
tag, and the build asserts its own filename matches. The ref was never the
defect — edge *should* mean latest main; the version claim was. Reasoning:
[design-doctor-and-snap.md](design-doctor-and-snap.md).

---

## The two Mac channels do not mix

This is the easiest mistake in the repo. They are separate scripts, separate
certs, separate export plists, and **neither takes a flag**.

| | **TestFlight** | **`.dmg`** |
|---|---|---|
| Build | `desktop/scripts/build-all.sh` | `desktop/scripts/build-dmg.sh` |
| Send | `desktop/scripts/upload-testflight.sh` | `desktop/scripts/upload-dmg.sh` |
| Export plist | `ExportOptions.plist` | `ExportOptions-DeveloperID.plist` |
| Signed with | Apple Distribution | Developer ID Application |
| Checked by | App Store Connect, server-side | Apple's notary, then Gatekeeper |
| Notarised | **no** — notarytool rejects Apple Distribution | yes, once: the dmg (app-level notarisation retired 14 Aug 2026; `build-dmg.sh`) |

`build-all.sh` produces nothing bristlenose.app can serve. `build-dmg.sh`
produces nothing App Store Connect will accept.

**Why two commands per channel, not one.** Building and sending are separate
acts with different credentials, and only one is irreversible. A `--upload` flag
would be off in every run — configuration for the configurable.

---

## The commands

**CLI (PyPI + GitHub Release + Homebrew), after 9pm on working days:**

```bash
./scripts/bump-version.py minor    # or patch — minor = feature, patch = fix
# ... write CHANGELOG.md + README.md, stage, commit ...
git push origin main               # publishes nothing; buys CI signal
gh workflow run ci.yml --ref main -f strict-macos=true   # the strict verdict,
                                   # obtainable WITHOUT a tag
# ... strict CI green, Mac artefacts built + uploaded ...
git tag v<X.Y.Z>                   # after the commit — it must point at it
git push origin v<X.Y.Z>           # ← the release lands HERE. release.yml runs
                                   #   CI (strict macOS) then publishes. No
                                   #   approval step since 23 Aug 2026.
```

Then **verify PyPI actually accepted it** — a tag reaching GitHub is not a
release. Five versions silently failed to publish this way.

```bash
curl -s -o /dev/null -w '%{http_code}\n' https://pypi.org/pypi/bristlenose/<X.Y.Z>/json
```

`200` = published. Budget 25–40 minutes (0.44.0 took 40); some releases have taken two hours.

**TestFlight:**

```bash
./desktop/scripts/build-all.sh
./desktop/scripts/upload-testflight.sh
```

**`.dmg`:**

```bash
./desktop/scripts/build-dmg.sh
./desktop/scripts/upload-dmg.sh --dry-run
./desktop/scripts/upload-dmg.sh
```

**Snap:** run *Snap Build & Publish* from the Actions tab.

**Watching it** — the release board, a Tube map of the run drawn from the
files the train writes (no network, no time axis, no data is a third state):

```bash
.venv/bin/python scripts/release-board.py            # → .release/<v>/board.html, open it
./scripts/release.sh status                          # asks GitHub; writes the CI tiles
./scripts/release.sh verify <X.Y.Z>                  # asks the channels; writes the cards;
                                                     # lists the after-<channel>/<version> holds
```

Regenerate and reload to watch; `while sleep 5; do …; done` is the live mode.
The page never inlines log text — `--with-logs` writes a separately named file
that says not to attach it. Design: `docs/design-release-board.md`.

---

## What bites

**Every TestFlight upload spends its build number forever.** ASC keys on
`(marketing version, build number)`; re-uploading the same pair is refused with a
409. A replacement needs a higher build:

```bash
./scripts/bump-version.py --build-only
```

**The `.dmg`'s 30-day clock starts at the *build*, not the upload** — sitting on
a cut costs its shelf life. TestFlight's 90 days start at upload.

**A tag push that reaches GitHub is not a release.** Always verify PyPI. If the
workflow never fired (GitHub debounces tag pushes bundled with branch pushes),
re-deliver the same SHA:

```bash
git push --delete origin v<X.Y.Z> && git push origin v<X.Y.Z>
```

But if the workflow *fired and a job failed*, that's a different fix — `gh run
rerun --failed` replays the **tagged commit**, not `main`, so a later fix on
`main` won't be picked up. Move the tag to the fixed commit instead.

**Test-only fixes reuse the tag, they don't bump it.** If a change touches only
`tests/`, `e2e/`, `docs/`, `.github/` or `.claude/`, the shipped wheel is
byte-identical — force-move the existing tag rather than forking the version line.
Counter-rule: if the version ever *published*, PyPI immutability means you must
bump.

**Releases land after 9pm London on working days — and the landing act is the
tag push.** Weekends and UK bank holidays are outside the window entirely: the
rule protects client working hours, so it has nothing to protect on a day when
clients are not working. Pushing `main` publishes nothing and can happen any time; it buys CI
signal. The **tag** is what waits for the window, because since 23 Aug 2026 it
publishes directly — there is no approval left to wait on. Weekends are
unrestricted. (The old `main:wip` preview workaround is retired — main can
simply be pushed, and wip never triggered CI anyway.)

---

## See also

- [design-fedora-packaging.md](design-fedora-packaging.md) — the Copr channel, live since 28 Aug 2026
- [design-release-machine.md](design-release-machine.md) — the driver behind the tag push
- [scripts/README.md](../scripts/README.md) — what to type

- [release.md](release.md) — the CLI release process in full (version bumping, CHANGELOG conventions, the verification loop)
- [design-dmg-build.md](design-dmg-build.md) — the `.dmg` channel end to end
- [design-testflight-upload.md](design-testflight-upload.md) — the TestFlight uploader's design and the measured altool contract
- [design-homebrew-packaging.md](design-homebrew-packaging.md) — tap mechanics, and the 6.0 tap-trust trap
- `desktop/scripts/README.md` — per-script reference for both Mac channels
