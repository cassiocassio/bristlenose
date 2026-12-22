---
status: current — the single home for winget (past, present, future). winget serves 0.36.0 only (merged 11 Nov 2026); nothing submitted since; the next submission rides with the Mac App Store version and the website flip waits on a code-signing certificate
last-trued: 2026-12-22
trued-against: HEAD@main on 2026-12-22
---

## Changelog

- _2026-12-22_ — trued against 0.50.1: winget is now 14 minors behind; the
  Windows installer workflow failed on a `main` push on 20 Dec, so its last `main` run
  is red, not green. Cause not investigated.
- _2026-12-17_ — made this the single home for winget: new **Status quo**, **Planned**
  and **Ideal future** sections at the top, gathered from the release log, the
  hardware-testing doc (§3.3, §3.4), the channel-lag doc, the Windows port doc, the
  19 Nov real-Windows record, `scripts/project.conf`, the workflows, the website
  repo's switch, the hold branches and the maintainer's notes. Everything below
  "History and mechanics" is the earlier plan, kept whole; dated notes mark where it
  has gone stale (Certum not bought, step 3 merged, the 0.47.0 sequence moved to the
  App Store version). `docs/release-winget.md` stays the runbook.
- _2026-10-12_ — trued up: step 3 and the front matter record 0.37.0 (installer built on
  the tag and attached, hash matched, submission held behind #449372, which verify reads
  overdue); marked the third review's bare-name finding fixed, with the `safe_which`
  app-alias VM check as its follow-up; added `hf_xet` to "What exists"; the Goal uses the
  runbook's `--id … -e` form. Anchors: "winget and nvidia-smi on windows: never run one
  from the current directory", "silence huggingface_hub's first-download warnings, and
  bundle hf_xet on windows", windows-installer.yml run 38286075052.

# Bristlenose on winget

winget is the Windows package manager's catalogue, and the planned Windows channel for
the Bristlenose **command-line tool** (Windows is the CLI plus the report in a browser,
`bristlenose serve`; there is no Windows desktop app). This page is the one place that
says where winget stands, what is decided, and where it could go. The per-release
procedure is [`docs/release-winget.md`](release-winget.md), the runbook; it is linked,
not merged in.

**The Mac app comes first.** winget follows the Mac App Store version and waits on a
Windows code-signing certificate, which itself waits until after the App Store. No
winget work is scheduled ahead of that.

## Status quo

What is true today. Checked 17 Dec 2026 unless a fact carries its own date.

| Fact | Source |
|---|---|
| **winget serves one version: 0.36.0.** The catalogue's `manifests/b/Bristlenose/Bristlenose/` holds a single `0.36.0` folder. | `gh api repos/microsoft/winget-pkgs/contents/manifests/b/Bristlenose/Bristlenose`, checked 17 Dec 2026 |
| **The only PR ever opened is the first one.** microsoft/winget-pkgs#449372, opened 9 Oct 2026 07:09 UTC, merged 11 Nov 2026 01:30 UTC (labels Moderator-Approved, Publish-Pipeline-Succeeded). The new-package wait was about 33 days, and included one moderator bounce (4 Nov: drop `DisplayVersion`), fixed with schema 1.28.0 and a `PrivacyUrl` in `64a935740`. No other Bristlenose PR exists, open or closed. | `gh pr view 449372` and `gh pr list --search Bristlenose`, checked 17 Dec 2026; `TODO.md:242` |
| **The latest release is 0.49.0**, so winget is 13 minor versions behind. _As of 22 Dec 2026: the latest release is 0.50.1 (21 Dec), so winget is 14 minor versions behind. 0.50.0 never reached PyPI or a GitHub Release; v0.50.1's GitHub Release carries no `setup-x64.exe`._ | `bristlenose/__init__.py:110`; tag `v0.49.0`; `gh release view v0.50.1`, 22 Dec 2026 |
| **Installers on GitHub Releases: 0.36.0 and 0.37.0 only.** No `setup-x64.exe` on v0.38.0 through v0.49.0. 0.37.0's was attached on 12 Oct and never submitted (held behind #449372, then overtaken). Its artefact (run 38286075052) expires **10 Jan 2027**; it may lapse, since winget needs no unbroken run of versions. | `gh release view` per tag, checked 17 Dec 2026; `docs/release-winget.md:75`; `docs/design-windows-linux-hardware-testing.md` §3.3 |
| **A 0.46.0 rehearsal installer exists, unattached and unsubmitted**: run 44420596704 (18 Nov), SHA-256 `EDE0BDA4…BC82799`, artefact kept until 16 Feb 2027. It is *the* 0.46.0 installer: never dispatch `v0.46.0` again. | `docs/design-windows-linux-hardware-testing.md` §3.3 |
| **`windows-installer.yml` has never run on v0.47.0, v0.48.0 or v0.49.0.** Its last run on `main` was green (28 Nov, run 46130247712). Two Dependabot PR runs since (5 and 15 Dec, `setup-node` 7.2.0) failed; not investigated here. _As of 22 Dec 2026: it has not run on v0.50.0 or v0.50.1 either, and its last run on `main` failed: run 50670322453 (push, 20 Dec, `f2b85781f`), at the step "Build, smoke-test, package". A third Dependabot run (21 Dec) failed too. Cause not investigated._ | `gh run list --workflow windows-installer.yml`, checked 17 Dec 2026; `gh run view 50670322453`, 22 Dec 2026 |
| **No release step builds or submits it.** `release.sh` does not dispatch the workflow, `release.yml` has no Windows job, and the workflow's header still says "Not yet a release gate". The build, attach and `komac submit` are by hand. | `.github/workflows/windows-installer.yml:10-11`; `grep -i windows .github/workflows/release.yml` (no hits), 17 Dec 2026 |
| **winget is a follower channel** in `release.sh verify`: reported under *following*, never in the exit code, `pending` only with an open PR, `overdue` past 72 h. | `scripts/project.conf:75-82`; `docs/design-channel-version-lag.md` §5.2 |
| **Unsigned.** Every winget user meets SmartScreen's "Windows protected your PC / Unknown publisher" (winget applies the Mark of the Web itself, measured 8 Oct 2026). The Certum certificate planned for November 2026 was **not bought**; on 5 Dec 2026 the owner deferred it to a February 2027 reminder, App Store first. | § Signing below; the maintainer's notes |
| **The website still leads Windows with the PowerShell one-liner.** `windows-install.json` in the website repo has `"mode": "script"` and `"winget_min_version": "0.47.0"`; its `deploy.sh` refuses `mode: winget` until `scripts/winget-ready.py` (website repo) sees winget serve 0.47.0 or newer. Website commits `bf94754`, `3b5abfc`. | website repo, read 17 Dec 2026 |
| **Parked user-facing docs.** `after-winget/0.36.0` holds the drafts that make winget the lead Windows route, here (`00c83766d`, INSTALL.md and README) and in the website repo (`bfcd776`, install page and homepage), both 8 Oct 2026. `after-pypi/0.47.0-start-menu` holds a Start-menu entry for the installer (`4594bd4e6`, `5746a3187`, 19 Nov), needed before any download-button route (mockup `docs/mockups/windows-install-cta.html`, awaiting the owner's approval). `README.md:365` still calls the PowerShell line "the interim". | `git log main..<branch>` in both repos, 17 Dec 2026 |
| **What a current installer carries that 0.36.0 lacks**: the silent-uninstall refusal that never waits on a hidden dialog (`4b506104f`, 9 Nov; **unproven on Windows**), the Hugging Face and Xet first-run warnings silenced (0.37.0), schema 1.28.0 with `PrivacyUrl` and a tag-pinned `LicenseUrl`, and the constraints re-locked for `msvc-runtime` (`a96abd211`, 28 Nov). All are in `v0.49.0`. | `git merge-base --is-ancestor`, 17 Dec 2026 |
| **The live 0.36.0 installs from the catalogue** with `winget install --id Bristlenose.Bristlenose -e --source winget`; the bare `winget install Bristlenose.Bristlenose` failed on Server 2025 (`0x8a15005e`, msstore), so every page uses the long form (website `af39143`). | `docs/windows-real-run-2026-11-19.md:28`, `:38-40` |
| **`packaging/windows/winget-accept.ps1`** (the guest acceptance script, written 19 Nov 2026) has no recorded run anywhere. | `docs/release-winget.md` step 3a; `docs/design-windows-linux-hardware-testing.md` §3.3 |
| **Test machines.** aella (disposable AWS Server 2025 desktops, x64) and benbecula's VirtualBox Windows 10 22H2 and 11 26H2 VMs (still used 28 Nov, `9a6a2ec05`). The Windows 11 evaluation expires **7 Jan 2027**; the Windows 10 VM ships no winget. | `docs/design-windows-linux-hardware-testing.md` §1; `TODO.md:243` |
| **Still open from the reviews and runs**: a VM check that `safe_which('winget')` finds the App Execution Alias; dependency hashes; an `[InstallDelete]` rollback on failures other than a running exe; two installs coexisting on one PATH; 0.36.0's `serve` crashing on a database a newer version migrated (a downgrade problem, not winget's); the human SmartScreen click-through on a client desktop; a winget.exe that printed success and never exited. | § Reviews below; `TODO.md:243` |

## Planned

Decided and waiting. Each item says what it waits on.

1. **The next winget version is the Mac App Store version.** Owner, 18 Nov 2026:
   0.47.0 to the App Store and winget together, "parity by process, not by coinciding
   dates" (`docs/design-windows-linux-hardware-testing.md` §3.4). Owner, 20 Nov 2026:
   no winget PR for 0.47.0; "the winget PR is made from the version also submitted to
   the App Store" (`docs/release-log.md:140`, `a702733fc`). The App Store submission
   became 0.49.0 (7297 rejected by the automated pass on 1 Dec, resubmitted as 7349 the
   same day, Waiting for Review per CLAUDE.md's current status). So the next winget
   submission is **0.49.0 from tag `v0.49.0`** unless Apple's outcome moves the App
   Store to a later version, which then goes to winget instead. *Inferred from the two
   rulings, not stated in these words. Note: store build 7349 was cut from
   `7088e44f7`, after the tag; winget always builds from the tag.*
   **Waits on:** the App Store version being settled.
2. **Signing before winget leads anything.** A Certum Open Source Code Signing
   certificate, signed by hand with SimplySign on a Windows machine before each attach
   (no CI support). **Waits on:** the owner's February 2027 reminder, after the App
   Store. Whether the next PR goes up unsigned, as 0.36.0 did, or waits for the
   certificate is not recorded as decided; the website flip (item 5) is what the
   certificate unblocks.
3. **The submission sequence**, the ten steps of `docs/design-windows-linux-hardware-testing.md`
   §3.4 retargeted from 0.47.0 to the App Store version: dispatch
   `windows-installer.yml` on the tag **once**; download the artefact and check hash
   and URLs; run `winget-accept.ps1` from a desktop session as a normal user
   (uninstall-while-running must not be skipped); sign, once there is a certificate;
   attach and re-hash the public download; `komac submit --dry-run`, then submit; time
   the PR from submit to merge (the first measured *update*); rename both
   `after-winget/0.36.0` branches to the new version; when winget serves it **and**
   the App Store listing is public, land both and drop `README.md:365`'s "interim"
   line in the same change; after merge, `winget search`/`upgrade`/`list`/`uninstall`.
   Mechanics: `docs/release-winget.md` steps 1–7.
4. **Then automate** (step 5 of the road below), after that version merges: the release
   workflow calls `windows-installer.yml` through its existing `workflow_call` and
   attaches the `.exe`; `winget-releaser` submits, with a classic token, behind a
   GitHub environment that needs the owner's click at least until
   uninstall-while-running is proven on a published version; the workflow's
   "not yet a release gate" header is updated.
   **Waits on:** one merged version after 0.36.0.
5. **The website flip**: `"mode": "winget"` in the website's `windows-install.json`,
   deployed from a clean worktree; `winget-ready.py` already guards it.
   **Waits on:** winget serving ≥ 0.47.0, and a signed installer (or the owner
   accepting SmartScreen again).
6. **Measure, then write the cadence sentence.** Once a second version merges, decide
   whether `INSTALL.md` and the website's install page carry one standing sentence on
   winget's lag (`docs/design-channel-version-lag.md` §5.3 item 2), and re-tune
   `WINGET_BUDGET_HOURS=72`, which was sized to the new-package queue
   (`scripts/project.conf:78-82`).

## Ideal future

**Not decided.** The end state the decisions above point towards, gathered from the
plan's step 6, the hardware-testing doc and the channel-lag doc. None of it is
scheduled.

- **Every release reaches winget on its own**, signed, within hours of the tag, the
  same version the App Store carries, so the website can say "Mac: App Store.
  Windows: winget." Peers' version updates merge in 1–4 h
  (`docs/design-channel-version-lag.md` §3); ours is unmeasured.
- **No SmartScreen dialog**, once a signed publisher has built reputation.
- **The PowerShell one-liner retired as the lead route**, with a Start-menu entry and,
  if the owner approves the mockup, a download button beside the winget line.
- **Machine scope or an MSI for IT and Intune**, a **native Arm build** once
  ctranslate2 publishes a win_arm64 wheel, and a **shared FFmpeg** to roughly halve
  the size (the road's step 6).
- **GPU support** in the winget build, or a guided "add GPU support" step; an open
  owner question (`docs/design-windows-linux-hardware-testing.md` §7 item 1).
- **PII redaction in the frozen build**, by downloading the spaCy model to a data
  folder and loading it by path (§ Decisions, PII redaction).
- **Dependency hashes** in the build (`--require-hashes`), not only pins.
- **A published per-channel availability record** ("winget: 0.49.0") rendered on the
  website: Option B of `docs/design-channel-version-lag.md` §4, deferred until a real
  user could be misled by docs running ahead of a channel.

---

# History and mechanics

The plan as written from 5 Oct 2026 and trued through 12 Oct, kept whole. Where the
present differs, the Status quo above wins; dated notes mark the main drifts. Until
17 Dec 2026 the front matter read: *plan v2 — steps 1 and 2 done; step 3 submitted
9 Oct 2026 (microsoft/winget-pkgs#449372), validation passed the same morning, still
awaiting a moderator on 12 Oct (verify reads it overdue, past the 72 h budget); 0.37.0's
installer built on the tag and attached 12 Oct, its submission held behind #449372;
step 5's verify half (follower channel, after-winget holds) built, its submission half
not.*

> **Trued 9 Oct 2026.** "What exists" is shipped with 0.36.0, not unreleased; the
> Inno 7 and antivirus worries in step 3 did not happen; step 5's pending state is
> built (`CHANNELS_FOLLOW` in `scripts/project.conf`); client Windows 10/11 testing
> moved to VirtualBox VMs on an Intel Mac (`docs/release-winget.md` § Client Windows
> in VMs), and Azure was decided against for it (9 Oct, cost). The per-release
> procedure is `docs/release-winget.md`.
>
> **Trued again 12 Oct 2026.** 0.37.0's installer is built and attached, its submission
> held behind #449372 (step 3); the bare-name `winget` and `nvidia-smi` launches from
> the third review are fixed (§ Reviews); the spec bundles `hf_xet`.

**Goal.** `winget install --id Bristlenose.Bristlenose -e` on a Windows machine with no Python gives a
working `bristlenose` in a new terminal; `winget upgrade` replaces it in place;
`winget uninstall` leaves nothing but the user's own data.

**Where Windows stands** (`docs/design-windows-port.md`, status section): since 0.34.0
the CLI installs and runs on Windows through pipx or uv on x64 Python, and a one-line
installer (`irm …/scripts/windows/install.ps1 | iex`) wraps the uv route. That
one-liner is the near-term way in. winget is the channel Windows itself offers,
the one IT departments recognise, and the long-term form; this plan is how to do it
properly once.

## What winget is, for us

A catalogue of YAML manifests in `microsoft/winget-pkgs`. Each manifest points at an
installer **we** build and host (a GitHub Release asset) and pins its SHA-256.
Microsoft builds nothing: it validates the manifest, scans the installer (multi-engine
antivirus, then Defender after a real non-elevated install), and a moderator approves
the first submission. It is a hash-pinned, malware-scanned index that IT recognises,
not an endorsement of what the app does. The `winget` client itself is Microsoft's and
ships with Windows 10 and 11.

So the work is ours: **a self-contained Windows build** (Windows has no system Python)
and **an installer** around it, then one manifest per release.

**The per-release procedure and its gotchas** are in `docs/release-winget.md`; this
page is the plan and the reasoning.

## Decisions

| | Decision | Why |
|---|---|---|
| Build | PyInstaller one-folder, x64, CPU only, from the **released wheel** | Fork of the Mac sidecar spec we already run. The wheel carries every data folder (SPA, export build, locales, alembic, prompts, codebooks, measured 5 Oct), so the Windows build ships exactly what PyPI ships, with no second SPA build. CPU only because the GPU path is where every faster-whisper-on-Windows report fails. x64 because `ctranslate2` has no win_arm64 wheel; Arm runs it under emulation |
| Installer | Inno Setup 7, **user scope** (`%LOCALAPPDATA%\Programs\Bristlenose`), fixed AppId, adds the folder to the **user** PATH and removes exactly that entry on uninstall | What the nearest twins ship (Buzz: PyInstaller + faster-whisper + Inno; Ollama: user-scope Inno). Not winget's "portable" zip: winget exposes portable apps through a symlink, and a PyInstaller exe cannot start through a Windows symlink (pyinstaller#8300); the workaround flag leaves the folder on PATH after uninstall (winget-cli#6160) |
| FFmpeg | Bundled, in `tools\` beside `bristlenose.exe`, pinned GyanD 9.0.2 essentials, SHA-256 checked at build | winget's dependency handling has open bugs on the upgrade paths we need (#4112, #4679, #4880). `tools\`, not the PATH folder, so ours neither shadows nor is shadowed by a user's own FFmpeg; `bundled_binary_path` looks there first in a frozen Windows build |
| PII redaction | **Not in the Windows installer build in v1.** `--redact-pii` refuses with a plain sentence pointing at the uv install | Its spaCy model cannot be downloaded into a frozen build. Opt-in, CLI-only; revisit by downloading the model to a data folder and loading it by path, which `s07` already supports |
| Upgrade while running | The installer and uninstaller **refuse** while `bristlenose.exe` is locked (a write-open check), with "Stop it, then run this again"; nothing is touched | Restart Manager closed it as Administrator (5 Oct), but as a non-admin user `RmGetList` failed and the rollback left an exe with no `_internal` (6 Oct). Refusing also never kills a long transcription. Consequence, not yet measured: `winget upgrade` with `serve` open fails until it is stopped |
| Identity | `PackageIdentifier: Bristlenose.Bristlenose`; Apps & Features Publisher **Bristlenose** | The `Ollama.Ollama` pattern. A one-way door: renaming later needs a migration |
| Signing | **Submit unsigned first; add a Certum Open Source Code Signing certificate later** | See "Signing" below |
| Arm64 | x64 installer only | Installs and runs under emulation on Windows on Arm, which is what every other route already does |

### Signing

winget accepts unsigned installers. An unsigned one meets SmartScreen's
"Windows protected your PC … Unknown publisher" on first run (seen on the test box,
5 Oct), and PyInstaller builds attract antivirus false positives. Options for the maintainer,
who signs as a private individual:

- **Microsoft Artifact Signing** (ex-Trusted Signing, ~$10/month): public-trust
  certificates for individuals only in the US and Canada; UK *organisations* are
  eligible. Out unless a company holds it (reported by two independent research
  passes citing Microsoft Learn's "code signing options"; re-read before relying on it).
- **SignPath Foundation's free OSS programme**: its terms require an OSI licence
  "without commercial dual-licensing", and the certificate names SignPath Foundation as
  publisher. Bristlenose's CLA exists to allow commercial or dual-licence versions, and
  Mac App Store distribution of AGPL code is commonly treated as needing one. Does not
  fit.
- **Certum Open Source Code Signing (cloud)**: ~€49 / $58 a year, issued to a natural
  person as "Open Source Developer, …", key in Certum's cloud HSM, signed through the
  SimplySign desktop app with a code from its phone app. **No CI support yet**, so each
  release is signed by hand on a Windows machine before the installer is published.

**Decision (5 Oct 2026): submit unsigned, add Certum later.** Adding signing later costs
nothing for future releases: each installer is signed before it is attached, and its
manifest carries the new hash. Published versions stay unsigned (signing changes the
bytes, and winget pins the hash). SmartScreen reputation starts accruing when signing
starts. Certum verifies identity documents first, so order a few days ahead.

**What the warning hits: winget installs too (measured 8 Oct 2026).** SmartScreen's
dialog is triggered by an unsigned executable carrying the Mark of the Web. The plan
inferred that an installer winget downloads and runs itself would carry no such mark,
so `winget install` might never show the dialog. **That was wrong.** winget applies the
mark itself (its log: "Started applying motw using IAttachmentExecute"), and on a
Windows Server 2025 desktop session `winget install --manifest` of the unsigned
installer stopped at the full-screen "Windows protected your PC — Microsoft Defender
SmartScreen prevented an unrecognized app from starting", Publisher: Unknown publisher,
with **Run anyway** behind "More info". It appeared again on `winget install --force`.
Measured with a local manifest served from 127.0.0.1; a package from the community
source is applied the same way, so the same dialog is expected there (inferred). The
uv route and the one-liner run no downloaded `.exe`, so they are unaffected.

So the unsigned period hits **every winget user**, not only people who download the
installer by hand. The decision above rested on the opposite assumption, so it was
reopened. **Decision (8 Oct 2026): buy the Certum certificate next month (November
2026); held until then for cost. The first submission does not wait for it** — it goes
up unsigned, accepting the SmartScreen screen for early users, and signed builds take
over from the first release after the certificate arrives.

*17 Dec 2026: not bought. The owner deferred it on 5 Dec 2026 to a February 2027
reminder, with the App Store first; see Planned, item 2.*

## What exists (on main since 5 Oct 2026; shipped as the 0.36.0 installer)

- `packaging/windows/bristlenose-win.spec` — the PyInstaller spec (fork of the Mac
  sidecar spec, with ctranslate2's DLLs and faster-whisper's VAD model collected
  explicitly, since no hook does). Since 0.37.0 it also bundles `hf_xet` with its
  metadata, so model downloads use Xet rather than plain HTTP (`3af480bb`).
- `packaging/windows/entry.py` — the whole CLI as the entry point, with
  `multiprocessing.freeze_support()`.
- `packaging/windows/build.ps1` — wheel → build venv (uv, Python 3.12) → PyInstaller →
  pinned FFmpeg into `tools\` → install-method marker → `smoke.ps1` → Inno →
  `-Manifest` fills the templates. Installs against `constraints.txt` (written by
  `lock.py`), refuses a wheel that is not this checkout's version, stamps the commit.
- `packaging/windows/smoke.ps1` — the 1.5 smoke tests, Python and FFmpeg off PATH.
- `packaging/windows/winget/` — the three manifest templates (schema 1.28.0 since 9 Nov 2026; 1.12.0 before).
- `packaging/windows/bristlenose.iss` — the installer.
- Product changes, each with a test that fails on any OS by recreating the Windows
  condition (`tests/test_windows_portability.py`):
  - the frozen Windows build never claims CUDA (it ships no cuBLAS/cuDNN, while
    ctranslate2 counts any NVIDIA GPU);
  - `bundled_binary_path` / `bundled_binaries_dir` prefer `tools\`;
  - doctor: "no terminal" is the Mac app only, "ships the extras" is any frozen build;
    the `winget` install method gives "reinstall with winget" fix text, never `pip`;
  - the PII refusal in a frozen Windows build speaks Windows.
- `doctor --self-test` checks the Windows transcription engine (ctranslate2,
  faster-whisper, the VAD model, FFmpeg from `tools\`).
- Contract tests in `tests/test_windows_packaging.py`: constraints match
  pyproject, the manifest's ProductCode is the Inno AppId, templates use only
  what the build fills, the smoke fixture is where `smoke.ps1` looks.

## What was measured (5 Oct 2026, fresh Windows Server 2025 x64 on aella)

| Check | Result |
|---|---|
| Build | 615 MB folder, 157 MB installer (FFmpeg's two static exes are 201 MB of it), 1,157 files, 250 PE files; deepest relative path 101 characters |
| Silent install as Administrator | exit 0; Apps & Features entry correct; user PATH gained the folder |
| `bristlenose` from a new session | `--version`, doctor (redirected to a file, prints `+`/`x`), transcribe a VTT, transcribe real audio with a kanji filename (52 s including the 1.6 GB first-run model download) |
| Upgrade in place with `serve` running | Restart Manager closed it; exit 0 in 21 s; new layout in place |
| Uninstall | exit 0; folder gone; exactly our PATH entry removed; Apps & Features entry gone; user config kept |
| Non-admin user | installs to its own AppData, PATH set, doctor and transcribe work |
| `winget validate` | succeeded (schema 1.9 for the box's winget 1.9) |
| `winget install --manifest` | succeeded |
| `winget list --id Bristlenose.Bristlenose` | not found — winget correlates installed apps against its sources, and the package is in none yet. Expected until published; re-check after |
| SmartScreen | "Unknown publisher" on a double-click from the desktop |

Testing traps found on the way (not product bugs): `Start-Process -Credential` from an
SSH session fails with 0xC0000142 even for cmd.exe; standard users on Server lack
"log on as a batch job", so scheduled tasks as them never run; `C:\Users\Public`
grants interactive but not network logons. The working route for a non-admin session
is SSH as that user (add to "OpenSSH Users", key file owned by the user).

## Reviews and where each finding landed

Two reviews of plan v1 (a design review and a parsimony review). Adopted: CUDA guard,
FFmpeg out of the PATH folder, stale files removed on upgrade (`[InstallDelete]`),
doctor's install method and frozen-build split, PII refusal text, Apps & Features
entries, pinned FFmpeg. Deferred by the parsimony review until a version is accepted:
release automation (winget-releaser), the release-board row (since arrived anyway:
verify's follower rows reach the board as chips, 9 Oct), machine scope / MSI,
Sandbox testing, a CI Defender scan (Microsoft's validation already scans). Open and
taken into step 1 below: dependency pinning, a transcription self-test, a long-path
gate, smoke tests on the artefact, uninstall while running. Still open beyond step 1:
two installs coexisting (a uv/pipx `bristlenose` and the winget one on one PATH, and an
older install opening a database a newer one migrated), long project paths,
Smart App Control.

A third review (8 Oct 2026: correctness, silent failures, security) of the step-1
code. Fixed and re-proven on a fresh Server 2025 box the same night
(`git log --grep='review fixes' --grep='runs the engine'`):

- **Uninstall deleted `{app}` wholesale.** winget passes `--location` through as
  `/DIR=`, so `{app}` can be a folder of the user's. Now `_internal` and `tools`,
  then `{app}` only if empty; measured: a `keep.txt` in the chosen folder survives.
- **The running check refused on any open handle.** It now opens the exe sharing
  everything: a running image still refuses (exit 7), a sharing reader (Defender,
  Explorer's preview) does not; measured both ways.
- **No check ran the engine.** The self-test now runs the bundled `ffmpeg -version`
  and decodes a generated WAV through faster-whisper's decoder (PyAV).
- **The build could install unpinned packages** (`--constraint` pins only what it
  names): every installed distribution must now be in `constraints.txt` at its pin.
- **Smaller:** a stale server could pass the serve check; vcruntime was accepted
  anywhere; the moved-folder check ran only `--version`; a damaged install fell
  back to an FFmpeg on PATH (and Windows' `which` searches the current directory
  first); exit 7 now maps to winget's `packageInUse`; post-release versions, wheel
  paths with spaces, git stderr and a missing FFmpeg licence are handled.

Open from that review: dependency **hashes** (`--generate-hashes` /
`--require-hashes`; the pins stop drift but not a wheel added to a pinned version);
an `[InstallDelete]` rollback that a failure *other* than a running exe (disk full,
antivirus on a `.pyd`) can still leave half-installed; `winget` and `nvidia-smi`
still launched by bare name (`ollama.py`'s `winget install` argv and
`utils/hardware.py`'s `nvidia-smi`; ollama itself now resolves through `safe_which`,
and `doctor_fixes.py` only names winget as an install method). The current-directory lookup for Ollama and
FFmpeg was fixed separately (`5f3d5ac8`, `47ee59af`).

*Fixed 11 Oct 2026 (`d7bd25b7`, "winget and nvidia-smi on windows: never run one from
the current directory"):* the last two bare-name launches now resolve through
`safe_which`. With the Ollama and FFmpeg fixes it is one family with one cause:
`CreateProcess` searches the current directory first, so a planted `.exe` in a
researcher's folder would run. Gate: `tests/test_windows_cwd_binaries.py`. **Still open:**
a check on a real Windows VM that `safe_which` finds winget's App Execution Alias.
`python -c "from bristlenose.utils.safe_which import safe_which; print(safe_which('winget'))"`
must print the `WindowsApps\winget.exe` path; if it prints `None`, `configure local`
falls back to the download page instead of installing Ollama with winget.

## The road

1. **Land the work** (detailed below). ~1 day.
2. **Build it in CI before the tag.** A `workflow_dispatch` job on `windows-latest`
   runs step 1's build and smoke tests from `main` and keeps the installer as an
   artefact, so the Windows verdict exists before the irreversible act (the release
   machine's own rule). *As run for 0.36.0 it was not before the tag: `release.sh`
   does not dispatch this workflow, and the installer was built on the tag after it
   was pushed (`docs/release-winget.md` step 1). A release that touches nothing under
   `packaging/windows/` therefore reaches its tag with no Windows verdict. Open
   (trued 11 Oct 2026).* *Written 8 Oct 2026 as
   `.github/workflows/windows-installer.yml` (also on pull requests and pushes that
   touch `packaging/windows/`), with Inno Setup 7.1.0 pinned by hash. Green on GitHub
   on its fourth run (PR #156, 6.5 min): all nine smoke checks, a 157 MB installer,
   the manifest checked against winget's own schemas, the installer kept as a
   164 MB artefact. GitHub's runner cannot install winget (`Add-AppxPackage`
   refuses the bundle), so CI validates against the vendored schemas
   (`packaging/windows/validate_manifest.py`); `winget validate` runs on a real
   Windows machine before a submission. Two builds of one commit differ in hash
   (timestamps), which is why a published version is never rebuilt.* That exact installer
   is attached to the GitHub Release **by hand** for now (`docs/release-winget.md`
   steps 1–3; `release.yml` has no Windows job); it is **never rebuilt** for a published version (a rebuild changes the
   hash winget pinned).
3. **First submission by hand** — *submitted 9 Oct 2026 as
   microsoft/winget-pkgs#449372 (0.36.0, installer built on the tag by
   windows-installer.yml and attached to the GitHub Release, SHA-256
   `63850c4d…6a0d2`). Komac 2.16's `submit` needs the fork to exist first
   (`gh repo fork microsoft/winget-pkgs`), and its `analyze` refuses Inno Setup 7
   installers ("newer than the maximum supported version 6.7"), but winget's own
   validation accepted the Inno 7 installer, so no 6.7 rebuild. Validation failed once on a 404
   `ReleaseNotesUrl`, then passed all ten checks by 08:30 BST on 9 Oct, the
   installer scan and a real install included: the unsigned PyInstaller build drew no
   antivirus flag, and the Inno 7 installer raised nothing. Labelled `New-Package`;
   waiting for a volunteer moderator.* *12 Oct 2026: still unmerged, and `release.sh
   verify 0.36.0` reads it `overdue` (past the 72 h budget). 0.37.0's installer was
   built on the tag (run 38286075052), attached to the release, and its public hash
   matched the manifest; its submission is held until #449372 merges, then goes in as
   a version update (`docs/release-winget.md` step 4a).* *11 Nov 2026: #449372 merged
   (about 33 days), after the `DisplayVersion` bounce of 4 Nov. 0.37.0 was never
   submitted; the next submission is the App Store version (Planned, item 1).* With Komac or `wingetcreate`: one version per PR, sign
   Microsoft's CLA on the PR (a click-through, no country restriction), days in the
   new-package moderator queue. The plan expected a Defender false-positive cycle
   (microsoft.com/wdsi/filesubmission, then `@wingetbot run`); 0.36.0 drew none.
4. **Signing** (Certum): buy in November 2026 (see *Signing*); a manual SimplySign
   step per release from then on. *17 Dec 2026: not bought; deferred to February
   2027 (Planned, item 2).*
5. **Automate** after one or two accepted versions: `winget-releaser` (classic PAT with
   `public_repo` + `workflow`, a winget-pkgs fork). *The verify half is built:
   winget is a follower channel (`CHANNELS_FOLLOW="winget"`, a 72-hour budget) whose
   "pending" state sits outside the exit code ("verify: follower channels with a
   pending state, outside the exit code"). So are the holds: the docs that make
   winget the lead route wait on `after-winget/<version>` branches here and in the
   website repo, and `release.sh verify` reports each one as `wait` until winget
   serves that version or a later one (`docs/design-channel-version-lag.md` §8).*
   *17 Dec 2026: the submission half is still unbuilt; only 0.36.0 has been accepted.
   The shape it takes is Planned, item 4.*
6. **Later, if earned:** machine scope for IT/Intune, a native Arm build once
   ctranslate2 publishes one, a shared FFmpeg build to roughly halve the size.

## Step 1 in detail: land the work

**Outcome:** on `main`, `packaging/windows/build.ps1 -Wheel <released wheel> -Installer`
on any Windows x64 machine produces an installer that passes every smoke test below;
the product changes are merged with their tests; the plan and the Windows record say
what is true.

**Where it stands (6 Oct 2026; step 1 is done, see the front-matter):** 1.1–1.8 are on main, and the acceptance run on a
fresh Windows Server 2025 box (aella) passed everything but the winget install:

- `build.ps1 -Installer -Manifest` from a HEAD wheel: all nine smoke checks green
  (deepest path 101, 615 MB folder, 157 MB installer), `winget validate` of the
  1.12.0 manifest passed under winget 1.29.
- Non-admin install: user PATH, a per-user Apps & Features entry (Bristlenose
  0.34.0), doctor and transcribe from a new session. Administrator install too.
- With `serve` running, install refuses (exit 7) and uninstall refuses (exit 1),
  the install intact; both are clean once it stops.
- **Settled 8 Oct 2026, on a desktop session over RDP:** `winget install
  --manifest` downloads, verifies the hash, then stops at SmartScreen's "Windows
  protected your PC / Unknown publisher" (the headless run on 6 Oct was waiting on
  exactly this, with no desktop to show it). After Run anyway it installs (exit 0);
  `winget install --force` reinstalls the same version (so doctor's reinstall advice
  works), with the dialog again. `winget list --id` and `winget uninstall --id` find
  nothing for a local manifest, which is not a source winget can match; that part is
  only testable once a version is published. See *Signing*: the dialog reopens the
  unsigned-first decision.

The run found two defects, fixed in the same commit (`git log --grep='winget
acceptance'`): the build packaged the checkout instead of the wheel when run from
the repo root, and an upgrade or uninstall over a running `serve` as a non-admin
user (Restart Manager's `RmGetList` failed) left `bristlenose.exe` without
`_internal`. The installer now refuses when the exe is locked, checked by a write
open; a WMI query was refused to that user and failed open.

### 1.1 Restore `winget-wip` onto main

Apply the branch's own diff (`git diff <base> winget-wip`) to the working tree with a
three-way merge, so anything the 0.34.0 run changed in the same files survives.
Resolve, run the gates (`pytest`, `ruff`, `check-ratchet`, `gen-test-inventory
--check`, `check-gate-policy`), commit in two parts: product changes with tests;
packaging + this doc.

### 1.2 Pin the build to what CI tested

The Mac lesson (0.30.0 #5): a build that resolves its own dependencies at release time
ships something nobody tested.
- Add `packaging/windows/constraints.txt`, generated with
  `uv pip compile pyproject.toml --extra voice --python-version 3.12
  --python-platform x86_64-pc-windows-msvc`, and have `build.ps1` install with
  `--constraint` it.
- A check that fails when `pyproject.toml` changes and the constraints file was not
  regenerated (the same shape as the inventory drift check).

### 1.3 Build from the released wheel, and say which

- `build.ps1` takes the wheel the release already builds (`Build wheel + sdist`), so
  the Windows bundle and PyPI carry the same code and the same SPA.
- It refuses a wheel whose version differs from `bristlenose.__version__` at the
  checkout, and writes `bristlenose/_build_info.py` into the build venv (commit SHA,
  build time) so `--version` and doctor's banner name the build, as the Mac sidecar's do.

### 1.4 A self-test for the Windows transcription engine

`doctor --self-test` checks the bundle's data but not transcription, because the Mac
build excludes it. Add `check_bundle_transcription` (frozen Windows build only):
import ctranslate2 so its DLL loop runs, assert faster-whisper's
`assets/silero_vad_v6.onnx` resolves, assert `bundled_binary_path("ffmpeg")` and
`("ffprobe")` resolve to `tools\` ahead of PATH. Unit-tested with the platform
patched, as the other frozen-build tests are. This lets a broken build fail in seconds
instead of at a user's first recording.

### 1.5 Smoke tests on the built folder (in `build.ps1`, also what CI runs)

Run with PATH stripped of Python and FFmpeg:
1. `bristlenose --version` and `--help`, each redirected to a file (the cp1252 case).
2. `bristlenose doctor --self-test`.
3. `bristlenose transcribe` on the smoke VTT fixture, from a folder with a space and a
   kanji in its name.
4. `bristlenose serve` on that output → `GET /report/` returns 200 with
   `bn-app-root` → stop it.
5. Copy the whole folder to a path with spaces and non-ASCII characters and rerun 1.
6. Gates: the deepest relative path in the bundle is at most 150 characters (101
   today); no CUDA DLL beyond ctranslate2's `cudnn64_9.dll` stub; `vcruntime140*.dll`
   present.

Not in v1: a real-audio transcription (needs the 1.6 GB model; the measured run above
stands in until CI caches a small model).

### 1.6 Installer hardening

- **Uninstall while running.** Check that the uninstaller closes a running
  `bristlenose` too (Restart Manager), so "uninstall leaves no folder" holds with
  `serve` open; if Inno does not, add an `InitializeUninstall` check that says
  "close Bristlenose first".
- **`DisplayVersion` = `PackageVersion` = `__version__`**, asserted by `build.ps1`
  after the installer is built (read back from the Inno script's `AppVersion`).
- Keep `[InstallDelete]` for `_internal` and `tools`.

### 1.7 The manifest lives in the repo

`packaging/windows/winget/` holds the three manifest templates (current schema for
submission), and `build.ps1 -Manifest` fills version, URL and SHA-256 from the built
installer. One source for what the manual submission (step 3) and the later automation
(step 5) send.

### 1.8 Docs

- This plan: mark step 1 done with what was measured.
- `docs/design-windows-port.md`: winget status line.
- `INSTALL.md`: nothing until a version is on winget.

### Acceptance for step 1

On a fresh aella Windows Server box: `build.ps1 -Wheel <0.34.x wheel> -Installer
-Manifest` passes every gate in 1.5; the installer installs as a non-admin user and as
Administrator; upgrade with `serve` running and uninstall with `serve` running both
leave the expected state; `winget validate` and `winget install --manifest` succeed.
On a stock Windows 11 machine (the UTM VM): `winget install --manifest` of the unsigned
installer, recording whether SmartScreen's dialog appears (the Mark-of-the-Web question
above), and the same installer double-clicked after a browser download, for comparison.
Then `aella down`.

*As run (9 Oct 2026):* client Windows moved to VirtualBox VMs on an Intel Mac
(`packaging/windows/vbox-test.sh`; Windows 10 22H2 and Windows 11 26H2 both pass every
product check, `docs/release-winget.md` § Client Windows in VMs). That harness installs
the setup.exe silently and never runs `winget install --manifest`, so the
SmartScreen-under-winget check on client Windows is still undone; Server 2025 has it.

## Who to lean on

- **The winget-pkgs docs** — Authoring.md, Policies.md, Validation.md,
  ValidationFailureGuide.md, the manifest schema. The authority; no credible agent skill
  for winget packaging exists (searched 5 Oct 2026).
- **Moderators** whose manifests and reviews set the practice: @Trenly, @russellbanks
  (author of Komac), @mdanish-kh, @ItzLevvie; Microsoft's @denelon.
- **Buzz** (`chidiwilliams/buzz`, `Buzz.spec`, manifest `c/ChidiWilliams/Buzz`) — the
  nearest twin: PyInstaller, faster-whisper, Inno, winget.
- **Ollama** (`o/Ollama/Ollama`) — user-scope Inno for a CLI plus server.
- **GitHub CLI** (`g/GitHub/cli`) — how a CLI offers an MSI for IT beside a zip.
