---
status: draft (5 Oct 2026) — plan v1, before the first build
---

# Bristlenose on winget

**Goal.** `winget install Bristlenose` on a Windows machine with no Python gives a working
`bristlenose` in a new terminal; `winget upgrade` replaces it in place; `winget uninstall`
leaves nothing but the user's own data; and a corporate IT department can approve it.

**Why winget, not only uv or a script.** The uv route works today but is four commands
with flags (`docs/design-windows-port.md`). A one-line `install.ps1` is the interim
(being written separately). winget is the channel Windows itself offers, the one IT can
allow or push through Intune, and the one a researcher's laptop already has. It is the
long-term form; this plan is how to do it properly the first time.

## What winget is, for us

A catalogue of YAML manifests in `microsoft/winget-pkgs`. Each manifest points at an
installer **we** build and host (a GitHub Release asset) and pins its SHA-256. Microsoft
builds nothing: it validates the manifest, scans the binary (multi-engine antivirus,
then Defender after a real non-elevated install), and a moderator approves the first
submission. Not an endorsement of what the app does; it is a known, hash-pinned,
malware-scanned index that IT recognises.

So the work is ours: **a self-contained Windows build** (Windows has no system Python)
and **an installer** around it, then a manifest per release.

## Decisions

### 1. Build: PyInstaller one-folder, CPU only, x64

We already ship a PyInstaller one-folder bundle on the Mac (`desktop/bristlenose-sidecar.spec`).
A Windows spec forks it: drop the MLX and App Store parts, **keep** `faster_whisper` and
`ctranslate2` (the Windows transcription engine), and collect what no hook collects:

- `collect_dynamic_libs("ctranslate2")` — its `__init__` loads every `*.dll` in its own
  folder, so they must land in `_internal/ctranslate2/`. pyinstaller-hooks-contrib has no
  ctranslate2 or faster_whisper hook.
- `collect_data_files("faster_whisper")` — `assets/silero_vad_v6.onnx`, or voice-activity
  detection fails at runtime.
- `av` and `onnxruntime` have hooks. The Mac spec's onnxruntime trim matches
  `libonnxruntime.*` and must be rewritten or dropped.
- Entry point `bristlenose.cli:app` with `multiprocessing.freeze_support()`; not the Mac
  `sidecar_entry.py`, which rewrites a bare call to `serve`.
- `upx=False`, `strip=False`, `console=True`.

CPU only: the GPU path is where every faster-whisper-on-Windows report fails (cuBLAS and
cuDNN DLLs off the search path). x64 only: `ctranslate2` has no win_arm64 wheel, and an
x64 build runs under emulation on Arm, which is what every other route already does.

Rejected: **onefile** (unpacks ~400 MB to %TEMP% on every run, and trips more antivirus
heuristics); **Nuitka** (still flagged as Wacatac, long builds); **pynsist** (inactive
since 2022); **Briefcase** (credible — embeds CPython unfrozen, MSI output — but a second
toolchain beside the one we already run on the Mac; revisit if antivirus blocks the
PyInstaller build); **python-build-standalone + relocatable uv venv** (avoids the frozen
bootloader entirely; unproven on Windows; worth a spike if antivirus bites).

### 2. Installer: Inno Setup, user scope

Not winget's "portable" zip, which is what uv and ripgrep use. Two reasons, both
measured by others and cited in the research:

- winget exposes a portable app through a **symlink**, and a PyInstaller folder exe
  cannot start through a Windows symlink (it fails to load its Python DLL;
  pyinstaller#8300, closed as not supported).
- The workaround, `ArchiveBinariesDependOnPath`, puts the folder on PATH instead, and
  **leaves it on PATH after uninstall** (winget-cli#6160, open). Moderators also put
  `Portable-Archive` / `Zip-Binary` labels on archives, which add a blocking issue.

Inno Setup is what the closest analogues ship: **Buzz** (PyInstaller + faster-whisper)
and **Ollama** (a CLI plus server). It gives a real Apps & Features entry, an uninstaller
that removes the whole folder, an in-place upgrade, and a PATH entry we control.

- **Scope: user.** Install to `%LOCALAPPDATA%\Programs\Bristlenose`, no admin, no UAC
  prompt (winget's validation installs non-elevated). A machine-scope entry
  (`/ALLUSERS`) can come later, Streamlink/Buzz style.
- **PATH:** the installer adds the install folder to the *user* PATH and removes it on
  uninstall. New terminals see it; the one that ran `winget install` does not (say so).
- **Fixed AppId** so a newer installer upgrades in place.
- **Silent:** Inno's `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART` — winget sets these
  itself for `InstallerType: inno`.
- **Uninstall leaves user data:** `~/.config/bristlenose` (key file, settings), the
  Whisper model cache and project folders. Documented, as on every platform.

### 3. FFmpeg: bundled

`PackageDependencies: Gyan.FFmpeg` is allowed and yt-dlp does it, but winget's
dependency handling has open bugs on exactly the paths we need (upgrade skips a new
dependency #4112, reinstalls an existing one and skips the main package #4679, apps with
dependencies fail to upgrade #4880), and a dependency's PATH change is invisible to the
shell that ran the install. Bundle `ffmpeg.exe` and `ffprobe.exe` beside
`bristlenose.exe`, as the Mac app bundles its own. A GPL build of FFmpeg alongside an
AGPL-3.0 app is licence-compatible; carry FFmpeg's licence and source pointer in the
installer, as the Mac app does.

Code: `bundled_binary_path` today prefers a host env var, then the Mac bundle layout,
then PATH. Add a frozen-Windows branch (next to `sys.executable`) so the bundled copy
wins over whatever else is on PATH, deterministically.

### 4. What the frozen build does differently, and must not

- `doctor.py` treats any frozen build as "the Mac app" (`in_app = frozen or hosted_by_desktop()`),
  which switches its copy to "no terminal". Narrow it to the Mac host.
- PII redaction: the frozen sidecar refuses the spaCy model fetch (`_is_frozen_sidecar`).
  On Windows, decide: allow the lazy fetch when frozen on Windows, or exclude PII from the
  Windows build and have doctor say so. v1: exclude; it is a CLI-only, opt-in feature.
- Voice pass: include onnxruntime + kaldi-native-fbank (they have Windows wheels for 3.12;
  the build uses 3.12, so the 3.14 gap does not apply).
- Whisper model: not bundled (1.6 GB); first transcription downloads it, as everywhere.

### 5. Identity and manifest

- `PackageIdentifier: Bristlenose.Bristlenose` (the `Ollama.Ollama` pattern; renaming
  later needs a migration, so choose once). `Publisher` must match what the installer
  writes to Apps & Features.
- `InstallerType: inno`, `Scope: user`, `UpgradeBehavior: install`,
  `Commands: [bristlenose]`, `Moniker: bristlenose`, `License: AGPL-3.0-only`,
  `ReleaseNotesUrl` → the changelog, `InstallerUrl` → a versioned GitHub Release asset.
- x64 only.

### 6. Signing

Not required by winget, but it decides how much antivirus and SmartScreen fight us.
Microsoft's Artifact Signing (ex-Trusted Signing, ~$10/month) issues public-trust
certificates to **individuals only in the US and Canada**; UK **organisations** are
eligible. Options: an OV certificate from a commercial CA, a company entity, or SignPath's
free OSS programme (terms unverified). **Maintainer decision before the first public
submission.** Internal testing does not need it.

### 7. Release flow

- A `windows-latest` job in `release.yml` builds the bundle and installer, runs the smoke
  tests below on the built artefact, and attaches the installer to the GitHub Release.
- **First winget submission by hand** with Komac or `wingetcreate` (winget-releaser needs
  a version already in the repo). One version per PR; sign the Microsoft CLA; expect a
  false-positive cycle (submit to Microsoft WDSI with the PR URL, then `@wingetbot run`).
- **Later releases:** `vedantmgoyal9/winget-releaser` (Komac underneath) after
  `verify-pypi`, with a classic PAT (`public_repo` + `workflow`) and a winget-pkgs fork.
- A verify row on the release board: the manifest PR merged and `winget show
  Bristlenose.Bristlenose` reports the version.

### 8. Testing — who runs what

| Where | What |
|---|---|
| **aella** (fresh Windows Server 2025 x64, ~$0.19/h) | Build; `winget validate`; `winget install --manifest` as Administrator **and as a non-admin user** (validation installs non-elevated); version, doctor, transcribe, serve; upgrade from the previous build; uninstall leaves no folder and no PATH entry |
| **UTM VM** (Windows 11 Arm, free, can run overnight) | The same through x64 emulation, a real desktop session, Windows Defender as shipped, SmartScreen behaviour |
| **CI** (`windows-latest`) | Every release: the smoke tests on the built artefact |
| **Sandbox** (`SandboxTest.ps1`) | Not on Server; Windows 11 Pro on x64 hardware only. Optional |

Smoke tests on the built bundle, with PATH stripped of Python and FFmpeg:
`--version` and `--help` redirected to a file; `doctor --self-test`; `transcribe` of a
short fixture with a kanji filename using a cached tiny Whisper model; `serve` →
`/report/` returns the SPA → stop; the bundle copied to a path with spaces and non-ASCII
characters still runs; a DLL audit (no stray CUDA DLLs, VC runtime present); Defender scan
of the folder; `winget validate` + local install.

## Who to lean on

- **The winget-pkgs docs** — Authoring.md, Policies.md, Validation.md,
  ValidationFailureGuide.md, the 1.12 manifest schema. The authority; no credible agent
  skill for winget packaging exists (searched).
- **Moderators** whose manifests and reviews set the practice: @Trenly, @russellbanks
  (author of Komac), @mdanish-kh, @ItzLevvie; Microsoft's @denelon.
- **Buzz** (`chidiwilliams/buzz`, `Buzz.spec`, and its winget manifest
  `c/ChidiWilliams/Buzz`) — the nearest twin: PyInstaller, faster-whisper, Inno, winget.
- **Ollama** (`o/Ollama/Ollama`) — user-scope Inno for a CLI-plus-server.
- **GitHub CLI** (`g/GitHub/cli`) — how a CLI offers MSI for IT alongside a zip.

## Open questions

1. Signing route (section 6).
2. Machine scope for IT-managed installs: when.
3. PII on Windows: exclude (v1) or allow the lazy spaCy fetch.
4. Size: estimated 300–450 MB installed, 130–180 MB download, before FFmpeg (~100 MB).
