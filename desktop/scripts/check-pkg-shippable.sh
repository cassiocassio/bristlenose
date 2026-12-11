#!/usr/bin/env bash
# Publish gate: is this .pkg genuinely safe to send to App Store Connect?
#
# Sibling of check-dmg-shippable.sh, same doctrine, different channel. It is called
# as a PRECONDITION INSIDE upload-testflight.sh — not as a sibling step an operator
# can forget on the one night it matters.
#
# WHY IT INTERROGATES THE PKG PAYLOAD, NOT THE ARCHIVE
#
# build-all.sh's gates c-f read $EXPORTED_APP, which under method=app-store is the
# .app from the *xcarchive* — export yields only a .pkg, so :335-348 falls back and
# prints a `note:` saying so. So nothing has ever checked the bundle that actually
# ships. That is the .dmg channel's load-bearing lesson (create-dmg takes a COPY;
# stapling the original leaves the copy ticketless) applied to this channel, where
# it turns out to be a live gap rather than a hypothetical one.
#
# Verified 7 Aug 2026 that this is worth doing: `pkgutil --expand-full` round-trips
# the signature intact — the extracted payload reports "valid on disk" and
# "satisfies its Designated Requirement" under codesign --verify --deep --strict,
# and its entitlements are readable. If that ever stops being true, this script
# fails loudly rather than quietly falling back to the archive copy.
#
# WHAT IT CHECKS, AND WHY EACH ONE IS HERE
#
# Four of these exist because this project actually took the rejection:
#   - nested-executable app-sandbox     -> ASC rejection #2, 14 Jul 2026
#   - framework --identifier            -> ASC rejection #3, 14 Jul 2026
#   - host app-sandbox (ITMS-90296)     -> auto-reject
#   - Hardened Runtime (ITMS-90287)     -> auto-reject
# Local `codesign --verify` passes without any of them. That is the whole point:
# a battery written to prevent upload rejections that omits the rejections you
# received is decoration.
#
# EVERY ASSERTION IS `|| die`, NEVER `&& ok`.
# POSIX shells exempt the left operand of && from errexit, so `cmd && ok "passed"`
# is a gate that cannot fail — it prints nothing and falls through to the success
# banner. Two of build-dmg.sh stage 10's four gates were written that way and were
# decorative through two releases (fixed 4 Aug 2026, fc1d6ca7); the near-miss was a
# complete, correctly-sized .dmg that sat for 14 hours looking finished while spctl
# called it `rejected — Unnotarized Developer ID`.
#
# Usage:
#   check-pkg-shippable.sh <path-to-Bristlenose.pkg>
#
# Environment:
#   BRISTLENOSE_ASC_KEY_ID / _ISSUER_ID   if set (or in .ship-local.conf), the
#                                         final check runs Apple's own validator.
#   SIGN_IDENTITY                         "-" (ad-hoc) skips the Apple round trip.
#
# Exit codes:
#   0  Shippable.
#   1  NOT shippable — at least one assertion failed; the reason is printed.
#   2  Usage error / file not found.
set -euo pipefail

if [ $# -ne 1 ]; then
    echo "usage: $(basename "$0") <path-to-pkg>" >&2
    exit 2
fi

PKG="$1"
[ -f "$PKG" ] || { echo "not a file: $PKG" >&2; exit 2; }

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
TEAM_ID="${TEAM_ID:-Z56GZVA2QB}"  # env (release driver) > literal fallback
BUNDLE_ID="app.bristlenose"
INSTALLER_CERT="3rd Party Mac Developer Installer"

FAILURES=0
say()  { printf '  %s\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %-34s %s\n' "$1" "${2:-}"; }
skip() { printf '  \033[2m—\033[0m %-34s %s\n' "$1" "${2:-}"; }
die()  { printf '  \033[31m✗\033[0m %-34s %s\n' "$1" "${2:-}" >&2; FAILURES=$((FAILURES+1)); }
SCRATCH_MCP="$(mktemp "${TMPDIR:-/tmp}/check-pkg-mcp.XXXXXX")"

printf '\nSHIPPABLE?  %s\n\n' "$(basename "$PKG")"

# ---------------------------------------------------------------------------
# 1. The installer wrapper
# ---------------------------------------------------------------------------
SIGOUT=$(pkgutil --check-signature "$PKG" 2>&1) || true

grep -q "Status: signed by" <<<"$SIGOUT" \
    || die "installer signature" "pkgutil reports unsigned"

# Assert the SPECIFIC cert, not merely "trusted". A Developer ID Installer pkg
# satisfies the loose test, and there is a live Developer ID channel writing
# artefacts into the same desktop/build/ tree.
if grep -q "$INSTALLER_CERT" <<<"$SIGOUT"; then
    ok "installer certificate" "$INSTALLER_CERT"
else
    die "installer certificate" "expected '$INSTALLER_CERT'; got: $(grep -m1 '1\.' <<<"$SIGOUT" | sed 's/^ *//')"
fi

# ---------------------------------------------------------------------------
# 2. Expand the payload — the bundle the recipient actually receives
# ---------------------------------------------------------------------------
WORK=$(mktemp -d "${TMPDIR:-/tmp}/bn-pkg-gate.XXXXXX")
trap 'rm -rf "$WORK"' EXIT

pkgutil --expand-full "$PKG" "$WORK/x" >/dev/null 2>&1 \
    || { die "expand payload" "pkgutil --expand-full failed"; echo; exit 1; }

# Exactly one .app, or we are not looking at what we think we are.
# `mapfile` is bash 4; macOS's /bin/bash is 3.2, and that is the bash a CI runner finds.
APPS=()
while IFS= read -r app_path; do APPS+=("$app_path"); done \
    < <(find "$WORK/x" -maxdepth 6 -name '*.app' -type d)
if [ "${#APPS[@]}" -ne 1 ]; then
    die "payload shape" "expected exactly one .app, found ${#APPS[@]}"
    echo; exit 1
fi
APP="${APPS[0]}"
ok "payload" "1 app · $(basename "$APP")"

OUTER="$APP/Contents/MacOS/Bristlenose"
[ -x "$OUTER" ] || { die "host binary" "missing at Contents/MacOS/Bristlenose"; echo; exit 1; }

# ---------------------------------------------------------------------------
# 3. Identity — the pkg must be the tree you think you built
#
# "Expected" is read from the working tree, NOT from the artefact. Comparing the
# artefact to itself is a tautology, and the .pkg filename carries no version, so
# resolving "the newest pkg" cannot tell you which build it is.
# ---------------------------------------------------------------------------
PLIST="$APP/Contents/Info.plist"
GOT_ID=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$PLIST" 2>/dev/null || echo "")
GOT_VER=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$PLIST" 2>/dev/null || echo "")
GOT_BUILD=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleVersion' "$PLIST" 2>/dev/null || echo "")

# 3b. Release holds (docs/testing/release-holds.json). An open hold on the app-store
# channel refuses the upload until its fix is in HEAD and pinned by a test, or this
# exact version is waived. Opened 8 Dec 2026 for study upgrade compatibility. Runs
# for every pkg, ad-hoc included: there is no flag to skip it, by design.
if HOLD_OUT=$(python3 "$ROOT/scripts/check-release-holds.py" --channel app-store \
        --version "${GOT_VER:-?}" 2>&1); then
    ok "release holds" "none open on app-store"
else
    die "release holds" "this channel is held — read the hold below"
    printf '%s\n' "$HOLD_OUT" | sed 's/^/        /' >&2
fi

# 3c. Migrations frozen (docs/design-schema-evolution.md R14): every migration in the
# app's sidecar is registered with the same text and its study format archived, so a
# TestFlight build never upgrades a tester's study with a migration a later build may
# change. Checked on the artefact, not the tree: this is what ships.
if FROZEN_OUT=$(python3 "$ROOT/scripts/check-migrations-frozen.py" "$APP" 2>&1); then
    ok "migrations frozen" "every migration in the sidecar registered, head archived"
else
    die "migrations frozen" "this build carries a migration that is not frozen"
    printf '%s\n' "$FROZEN_OUT" | sed 's/^/        /' >&2
fi

if [ "$GOT_ID" = "$BUNDLE_ID" ]; then
    ok "bundle identifier" "$GOT_ID"
else
    die "bundle identifier" "expected $BUNDLE_ID, got '${GOT_ID:-<none>}'"
fi

PBXPROJ="$ROOT/desktop/Bristlenose/Bristlenose.xcodeproj/project.pbxproj"
WANT_VER=$(sed -n 's/^__version__ *= *"\(.*\)"/\1/p' "$ROOT/bristlenose/__init__.py" 2>/dev/null | head -1)
WANT_BUILD=$(sed -n 's/.*CURRENT_PROJECT_VERSION = \([0-9]*\);.*/\1/p' "$PBXPROJ" 2>/dev/null | head -1)

# Both guards used to read `[ -n "$WANT" ] && [ mismatch ]`, so an EMPTY
# extraction — an Xcode release reformatting the pbxproj, a changed __version__
# style, a moved script resolving ROOT wrong — made both false, fell through to
# the else, and printed a confident "agrees with tree" for a comparison that
# never ran. This is the only defence against the stale-artefact class this
# script's own header warns about (a live Developer ID build writes into the
# same desktop/build/ tree, and the .pkg filename carries no version), in a file
# whose stated doctrine is that every assertion must be able to fail.
[ -n "$WANT_VER" ]   || die "version" "cannot read __version__ from bristlenose/__init__.py — comparison impossible"
[ -n "$WANT_BUILD" ] || die "build number" "cannot read CURRENT_PROJECT_VERSION from $PBXPROJ — comparison impossible"

# The pbxproj carries CURRENT_PROJECT_VERSION once per build configuration and
# `head -1` silently compares against whichever appears first. They are identical
# today and bump-version.py moves them together, so a divergence means something
# edited one by hand — worth saying rather than picking one arbitrarily.
PBX_BUILDS=$(sed -n 's/.*CURRENT_PROJECT_VERSION = \([0-9]*\);.*/\1/p' "$PBXPROJ" 2>/dev/null | sort -u | tr '\n' ' ')
case "$(printf '%s' "$PBX_BUILDS" | wc -w | tr -d ' ')" in
    0|1) : ;;
    *)   die "build number" "pbxproj configurations disagree: $PBX_BUILDS" ;;
esac

# Separate ifs, not if/elif: a version mismatch used to mask a simultaneous
# build-number mismatch. die() accumulates rather than exits, so both report.
VERSION_OK=1
if [ -n "$WANT_VER" ] && [ "$GOT_VER" != "$WANT_VER" ]; then
    die "marketing version" "pkg is $GOT_VER, working tree is $WANT_VER — stale artefact?"
    VERSION_OK=0
fi
if [ -n "$WANT_BUILD" ] && [ "$GOT_BUILD" != "$WANT_BUILD" ]; then
    die "build number" "pkg is $GOT_BUILD, working tree is $WANT_BUILD — stale artefact?"
    VERSION_OK=0
fi
if [ -n "$WANT_VER" ] && [ -n "$WANT_BUILD" ] && [ "$VERSION_OK" -eq 1 ]; then
    ok "version" "$GOT_VER ($GOT_BUILD) · agrees with tree"
fi

# Cloud-import sign-in. A tester has no hand-set client ID, so an app built
# without the baked ones offers Teams, Meet and Zoom and cannot start their
# sign-in — which on the maintainer's Mac, where the defaults hold the IDs,
# looks exactly like working (Bristlenose-OAuth-Info.plist). Same row as
# check-dmg-shippable.sh's.
MISSING_IDS=""
for key in MicrosoftOAuthClientID MicrosoftOAuthRedirectURI GoogleOAuthClientID \
           ZoomOAuthPublicClientID ZoomOAuthRedirectURI; do
    val="$(/usr/libexec/PlistBuddy -c "Print :$key" "$PLIST" 2>/dev/null || echo '')"
    case "$val" in ''|*__*) MISSING_IDS="$MISSING_IDS $key" ;; esac
done
if [ -z "$MISSING_IDS" ]; then
    ok "cloud sign-in IDs" "Teams + Meet + Zoom client IDs baked"
else
    die "cloud sign-in IDs" "missing or placeholder:$MISSING_IDS"
fi

# ---------------------------------------------------------------------------
# 4. Signature validity
# ---------------------------------------------------------------------------
if codesign --verify --deep --strict "$APP" >"$WORK/codesign.log" 2>&1; then
    ok "code signature" "--deep --strict valid"
else
    die "code signature" "$(tail -1 "$WORK/codesign.log")"
fi

REQ=$(codesign -d --requirements - "$OUTER" 2>&1 || true)
if grep -q "$TEAM_ID" <<<"$REQ"; then
    ok "designated requirement" "references Team $TEAM_ID"
else
    die "designated requirement" "does not reference $TEAM_ID"
fi

# ---------------------------------------------------------------------------
# 5. Entitlements on the HOST binary
# ---------------------------------------------------------------------------
ENTS=$(codesign -d --entitlements :- "$OUTER" 2>/dev/null || echo "")

if grep -A1 'get-task-allow' <<<"$ENTS" | grep -q '<true/>'; then
    die "get-task-allow" "present and TRUE — Debug entitlement, App Store rejects"
else
    ok "get-task-allow" "absent"
fi

if grep -q 'com.apple.security.app-sandbox' <<<"$ENTS"; then
    ok "host app-sandbox" "present (ITMS-90296)"
else
    die "host app-sandbox" "MISSING — ITMS-90296 auto-reject"
fi

# Printing is post-v1 (owner, 23 Oct 2026): File ▸ Print is not in the menus,
# so the entitlement would be a capability with no affordance, and one App
# Review asks about. Generated from ENABLE_RESOURCE_ACCESS_PRINTING, so an Xcode
# capability toggle restores it with no change to any .entitlements file; this
# reads the artefact. See docs/design-printing.md.
if grep -q '<key>com.apple.security.print</key>' <<<"$ENTS"; then
    die "host print" "PRESENT — printing is post-v1; set ENABLE_RESOURCE_ACCESS_PRINTING = NO"
else
    ok "host print" "absent (printing is post-v1)"
fi

# The app group Background Assets needs to hand the PII model pack to the
# sidecar. Its absence is a SILENT capability loss, which is why it is gated
# here rather than trusted: the archive signs perfectly well without it and
# nothing complains until a user flicks the redaction toggle on a shipped
# build and the download has nowhere to land.
#
# The tree already proved it can go missing invisibly — the entitlement was
# added while the file carried `skip-worktree`, so `git status` said clean and
# a fresh clone would have built exactly that binary.
# `tests/test_entitlements_split.py` gates the source; this gates the artefact.
# Match the <key> element, not the bare name: these plists carry explanatory
# comments that mention the entitlement by name, so a substring grep answers
# "present" for a file that omits it. (Cost a wrong reading on 12 Sep 2026 —
# the sibling `tests/test_entitlements_split.py` avoids it by using plistlib.)
if grep -q '<key>com.apple.security.application-groups</key>' <<<"$ENTS"; then
    ok "app group" "present (Background Assets can reach the sidecar)"
else
    die "app group" "MISSING — Background Assets has nowhere to put the PII model"
fi

CSFLAGS=$(codesign -dvvv "$OUTER" 2>&1 || true)
if grep -qE 'flags=.*runtime' <<<"$CSFLAGS"; then
    ok "hardened runtime" "flags include runtime"
else
    die "hardened runtime" "MISSING — ITMS-90287 auto-reject"
fi

# ---------------------------------------------------------------------------
# 6. NESTED EXECUTABLES — ASC rejection #2, 14 Jul 2026
#
# Every nested Mach-O of type EXECUTABLE must carry app-sandbox. `codesign
# --verify` passes without it; only App Store Connect objects, after a 644 MB
# upload. Today that set is the host, ffmpeg, ffprobe, the sidecar (the
# three-plus-host the 14 Jul rejection named), the native MCP helper's copies,
# and, since 22 Oct 2026, the Apple speech helper. The check below counts
# whatever is there, so this list is a description, not the gate.
#
# EXECUTABLES ONLY, and the distinction is load-bearing. `find -perm -111`
# matches 227 Mach-Os here, but 207 are *bundles* (Python .so extension modules)
# and 16 are *dylibs*. Libraries and bundles carry no entitlements at all — they
# inherit from the loading process — so demanding app-sandbox on them is
# meaningless. The first draft of this check did exactly that and reported
# "223 of 227 missing it" against a correctly-signed pkg: a false alarm loud
# enough to look like a blocker. A gate that cries wolf gets switched off, so
# the filter is `Mach-O .* executable`, not bare `Mach-O`.
# ---------------------------------------------------------------------------
MISSING_SANDBOX=(); TOTAL_MACHO=0
while IFS= read -r -d '' b; do
    file -b "$b" 2>/dev/null | grep -qE 'Mach-O.*executable' || continue
    TOTAL_MACHO=$((TOTAL_MACHO+1))
    codesign -d --entitlements :- "$b" 2>/dev/null | grep -q 'app-sandbox' \
        || MISSING_SANDBOX+=("${b#"$APP"/}")
done < <(find "$APP" -type f -perm -111 -print0)

if [ "${#MISSING_SANDBOX[@]}" -eq 0 ]; then
    ok "nested app-sandbox" "$TOTAL_MACHO Mach-Os, all sandboxed"
else
    die "nested app-sandbox" "${#MISSING_SANDBOX[@]} of $TOTAL_MACHO missing it"
    printf '        %s\n' "${MISSING_SANDBOX[@]:0:8}" >&2
fi

# ---------------------------------------------------------------------------
# 6b. The native MCP helper — design-mcp-native-proxy §6.9 D3
#
# Every copy it ships (today: the ChatGPT plugin's bin/) must be sandboxed, carry
# exactly the host's team group, match its identifier to its signer kind, target
# the app's floor, and carry no private SPI and no spike mode. One gate script,
# shared with the .dmg lane and with the build itself.
# ---------------------------------------------------------------------------
MCP_COPIES=()
while IFS= read -r -d '' h; do MCP_COPIES+=("$h"); done \
    < <(find "$APP/Contents" -type f -name bristlenose-mcp -print0)
if [ "${#MCP_COPIES[@]}" -eq 0 ]; then
    ok "native MCP helper" "not in this build"
elif "$(dirname "$0")/check-mcp-helper.sh" --host "$APP" "${MCP_COPIES[@]}" >/dev/null 2>"$SCRATCH_MCP"; then
    ok "native MCP helper" "${#MCP_COPIES[@]} cop$([ "${#MCP_COPIES[@]}" = 1 ] && echo y || echo ies), gate passed"
else
    die "native MCP helper" "check-mcp-helper.sh refused it"
    sed 's/^/        /' "$SCRATCH_MCP" >&2
fi

# ---------------------------------------------------------------------------
# 6c. The Apple speech helper (design-apple-first-transcription.md §3 A, §8)
#
# Graduated 22 Oct 2026: every build embeds it, and the sidecar launches it to
# transcribe a first run while Whisper downloads. Absent is a broken build (the
# first run then waits for Whisper with nothing saying why); present, each copy
# must pass its one gate: arm64, the app's floor, Info.plist id, sandbox +
# inherit and nothing else, Hardened Runtime.
# ---------------------------------------------------------------------------
SPEECH_COPIES=()
while IFS= read -r -d '' h; do SPEECH_COPIES+=("$h"); done \
    < <(find "$APP/Contents" -type f -name bristlenose-speech -print0)
if [ "${#SPEECH_COPIES[@]}" -eq 0 ]; then
    die "Apple speech helper" "missing from this build"
elif "$(dirname "$0")/check-speech-helper.sh" "${SPEECH_COPIES[@]}" >/dev/null 2>"$SCRATCH_MCP"; then
    ok "Apple speech helper" "${#SPEECH_COPIES[@]} cop$([ "${#SPEECH_COPIES[@]}" = 1 ] && echo y || echo ies), gate passed"
else
    die "Apple speech helper" "check-speech-helper.sh refused it"
    sed 's/^/        /' "$SCRATCH_MCP" >&2
fi

# ---------------------------------------------------------------------------
# 6d. The sidecar's MLX is built for the app's floor, not the build host's
#
# 30 Oct 2026: the shipped sidecar carried MLX's macosx_26_0 wheels (minos 26.2) in
# an app whose floor is macOS 15, and on a clean macOS 15 guest `import mlx_whisper`
# aborted in Metal device creation: the Whisper probe, Retry and every run died.
# See check-sidecar-mlx-floor.sh.
# ---------------------------------------------------------------------------
if "$(dirname "$0")/check-sidecar-mlx-floor.sh" "$APP/Contents/Resources/bristlenose-sidecar" \
        >/dev/null 2>"$SCRATCH_MCP"; then
    ok "sidecar MLX floor" "mlx + mlx-metal built for the app's floor"
else
    die "sidecar MLX floor" "check-sidecar-mlx-floor.sh refused it"
    sed 's/^/        /' "$SCRATCH_MCP" >&2
fi

# ---------------------------------------------------------------------------
# 6e. Background Assets download extension(s) — design: background-assets-whisper plan §7
#
# Today the store build carries NO extension, and that passes. Once one ships
# (StoreDownloaderExtension, an ExtensionKit extension: Contents/Extensions/, and PlugIns/ is searched too), each .appex must be its own signed
# sandbox: app-sandbox + app groups the host holds, NEVER `inherit` (an extension is
# not a child process: inherit makes launchd refuse it), its own embedded profile
# (an extension with the host's profile, or none, is rejected at upload), and the
# host's marketing version and build number (ITMS-90125-class mismatches). The generic
# "nested app-sandbox" row above already counts the extension's executable; this row
# is what is specific to an extension.
# ---------------------------------------------------------------------------
EXTS=()
while IFS= read -r -d '' e; do EXTS+=("$e"); done \
    < <(find "$APP/Contents/PlugIns" "$APP/Contents/Extensions" -maxdepth 1 -name '*.appex' -print0 2>/dev/null)
if [ "${#EXTS[@]}" -eq 0 ]; then
    ok "extensions" "none in this build"
else
    HOST_ENTS_FILE="$WORK/host-ents.plist"
    codesign -d --entitlements :- "$OUTER" 2>/dev/null >"$HOST_ENTS_FILE" || true
    # All the groups, sorted, space-separated: the extension's must be within the host's set.
    groups_of() {
        /usr/libexec/PlistBuddy -c 'Print :com.apple.security.application-groups' "$1" 2>/dev/null \
            | sed -e '/^Array {$/d' -e '/^}$/d' -e 's/^ *//' | sort | tr '\n' ' ' || true
    }
    HOST_GROUPS=$(groups_of "$HOST_ENTS_FILE")
    EXT_PROBLEMS=()
    [ -n "$HOST_GROUPS" ] || EXT_PROBLEMS+=("host has no readable app group, so an extension's cannot be compared")
    for e in "${EXTS[@]}"; do
        en="$(basename "$e")"
        eplist="$e/Contents/Info.plist"
        eexec=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleExecutable' "$eplist" 2>/dev/null || echo "")
        ebin="$e/Contents/MacOS/$eexec"
        if [ -z "$eexec" ] || [ ! -f "$ebin" ]; then
            EXT_PROBLEMS+=("$en: no executable"); continue
        fi
        eents="$WORK/ext-ents.plist"
        codesign -d --entitlements :- "$ebin" 2>/dev/null >"$eents" || true
        [ "$(/usr/libexec/PlistBuddy -c 'Print :com.apple.security.app-sandbox' "$eents" 2>/dev/null || true)" = true ] \
            || EXT_PROBLEMS+=("$en: no app-sandbox")
        grep -q '<key>com.apple.security.inherit</key>' "$eents" \
            && EXT_PROBLEMS+=("$en: carries inherit (an extension is not a child process)")
        egroups=$(groups_of "$eents")
        if [ -z "$egroups" ]; then
            EXT_PROBLEMS+=("$en: no app group")
        elif [ -n "$HOST_GROUPS" ]; then
            # Every group the extension holds must be one the host holds (the host has the
            # Background Assets group AND the team group; the extension needs only the first).
            # A group the host lacks is a capability the host's profile does not authorise.
            # The team-prefixed group is the one the host's BAAppGroupID names: it needs no portal
            # registration, and the extension coordinates with the app through it.
            case " $egroups " in
                *" ${TEAM_ID}.app.bristlenose "*) : ;;
                *) EXT_PROBLEMS+=("$en: not in ${TEAM_ID}.app.bristlenose, the app group Background Assets uses") ;;
            esac
            for g in $egroups; do
                case " $HOST_GROUPS " in
                    *" $g "*) : ;;
                    *) EXT_PROBLEMS+=("$en: app group $g is not one the host holds ($HOST_GROUPS)") ;;
                esac
            done
        fi
        if [ ! -f "$e/Contents/embedded.provisionprofile" ]; then
            EXT_PROBLEMS+=("$en: no embedded provisioning profile of its own")
        elif cmp -s "$e/Contents/embedded.provisionprofile" "$APP/Contents/embedded.provisionprofile"; then
            EXT_PROBLEMS+=("$en: its profile is a copy of the host's, not its own")
        fi
        ever=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$eplist" 2>/dev/null || echo "")
        ebuild=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleVersion' "$eplist" 2>/dev/null || echo "")
        [ -n "$ever" ] && [ -n "$ebuild" ] && [ "$ever" = "$GOT_VER" ] && [ "$ebuild" = "$GOT_BUILD" ] \
            || EXT_PROBLEMS+=("$en: version $ever ($ebuild) is not the host's $GOT_VER ($GOT_BUILD)")
    done
    if [ "${#EXT_PROBLEMS[@]}" -eq 0 ]; then
        ok "extensions" "${#EXTS[@]} .appex, sandboxed, host's group, own profile, host's version"
    else
        # All on the ✗ line itself: the self-test matches that line, so a row that stopped
        # failing cannot be mistaken for one that still names its problem.
        die "extensions" "$(IFS=';'; printf '%s' "${EXT_PROBLEMS[*]}")"
    fi
fi

# ---------------------------------------------------------------------------
# 6f. The Background Assets adapter is compiled into the host when an extension ships
#
# D2 (docs/design-whisper-delivery.md section 11): an archive that embeds the extension but
# was built without BA_WHISPER is a dark build by accident. The extension is signed, the pack
# is uploaded, and the app never asks for it. Derived from the BUILT host binary, not from a
# comment or a build setting: the adapter's class name (`AssetPackManagerAdapter`, in the
# Swift type metadata) is in the executable only when `BA_WHISPER` was set when it compiled.
# Measured on a flag-on and a flag-off Release build of this app (17 Nov 2026).
# ---------------------------------------------------------------------------
if [ "${#EXTS[@]}" -eq 0 ]; then
    ok "BA adapter" "no extension in this build, nothing to serve"
else
    ADAPTER_HITS=$(strings -a "$OUTER" 2>/dev/null | grep -c 'AssetPackManagerAdapter' || true)
    if [ "${ADAPTER_HITS:-0}" -gt 0 ]; then
        ok "BA adapter" "compiled into the host (BA_WHISPER was set)"
    else
        die "BA adapter" "an extension is embedded but the host has no Background Assets adapter: it was built without BA_WHISPER, so the app would never request the pack (archive with BN_BA_WHISPER=1)"
    fi
fi

# ---------------------------------------------------------------------------
# 6g. No model in the bundle
#
# Every release to 0.49.0 shipped Contents/Resources/models: a faster-whisper
# small.en (483 MB) left from the February alpha, which nothing could load,
# since the sidecar is MLX-only. Whisper arrives by Background Assets or Hugging
# Face after install. `-L` too: a worktree's copy was once a dangling symlink
# (desktop/gotchas.md, the Copy Sidecar Resources entry).
# ---------------------------------------------------------------------------
BUNDLED_MODELS="$APP/Contents/Resources/models"
if [ -e "$BUNDLED_MODELS" ] || [ -L "$BUNDLED_MODELS" ]; then
    die "bundled model" "Contents/Resources/models present ($(du -sh "$BUNDLED_MODELS" 2>/dev/null | cut -f1 | tr -d " ")) — nothing loads it; a stale build product or a restored copy step put it there"
else
    ok "bundled model" "no Resources/models (Whisper downloads after install)"
fi

# ---------------------------------------------------------------------------
# 6h. No plain Accelerate import and no JIT — App Review rejection, 1 Dec 2026
#
# Build 7297 was rejected (2.5.1, non-public API): scipy imported 43 BLAS/LAPACK
# names from Accelerate by their plain spellings. scipy left in bf997b4e7; only the
# spec's excludes kept it out. check-accelerate-imports.sh scans every Mach-O and
# allows MLX's three BNNS names. 7297's archive fails it with 44 (the 43, plus its
# libllvmlite: the same pass refuses JIT, whose entitlements left that day); 7349
# passes. Exit 1 is a forbidden import, 2 a scan that could not run.
# ---------------------------------------------------------------------------
# `|| ACC_RC=$?`, never a bare `ACC_OUT=$(…)`: one that fails ends the gate under
# set -e before the row prints (the negative harness case caught exactly that).
ACC_RC=0
ACC_OUT=$("$SCRIPT_DIR/check-accelerate-imports.sh" "$APP" 2>&1) || ACC_RC=$?
if [ "$ACC_RC" -eq 0 ]; then
    ok "Accelerate imports" "$ACC_OUT"
elif [ "$ACC_RC" -eq 1 ]; then
    die "Accelerate imports" "$(head -1 <<<"$ACC_OUT") — App Review rejects plain names (2.5.1), and JIT is killed in the sandbox; first: $(sed -n 2p <<<"$ACC_OUT" | tr -s ' \t' ' ')"
else
    die "Accelerate imports" "the scan could not run (exit $ACC_RC), nothing was checked: $(head -1 <<<"$ACC_OUT")"
fi

# ---------------------------------------------------------------------------
# 7. Framework identifiers — ASC rejection #3, 14 Jul 2026
#
# sign-sidecar.sh passes --identifier from each framework's CFBundleIdentifier.
# Nothing verified the result, so a change to its find predicate silently reverts
# to an auto-derived `Python-<hash>` and every other gate still passes.
# ---------------------------------------------------------------------------
BAD_IDENT=()
while IFS= read -r -d '' b; do
    file -b "$b" 2>/dev/null | grep -q 'Mach-O' || continue
    ident=$(codesign -dvv "$b" 2>&1 | sed -n 's/^Identifier=//p')
    [[ "$ident" =~ -[0-9a-f]{20,}$ ]] && BAD_IDENT+=("${b#"$APP"/} -> $ident")
done < <(find "$APP" -path '*.framework/Versions/*' -type f -perm -111 ! -name '*.*' -print0 2>/dev/null)

if [ "${#BAD_IDENT[@]}" -eq 0 ]; then
    ok "framework identifiers" "none auto-derived"
else
    die "framework identifiers" "${#BAD_IDENT[@]} auto-derived (Name-<hash>)"
    printf '        %s\n' "${BAD_IDENT[@]:0:5}" >&2
fi

# ---------------------------------------------------------------------------
# 8. Privacy manifests — parsed by ASC at upload since 1 May 2024
# ---------------------------------------------------------------------------
MISSING_MANIFEST=()
for m in "$APP/Contents/Resources/PrivacyInfo.xcprivacy" \
         "$APP/Contents/Resources/bristlenose-sidecar/PrivacyInfo.xcprivacy"; do
    if [ ! -f "$m" ]; then
        MISSING_MANIFEST+=("${m#"$APP"/} (absent)")
    elif ! plutil -lint "$m" >/dev/null 2>&1; then
        MISSING_MANIFEST+=("${m#"$APP"/} (malformed)")
    fi
done
if [ "${#MISSING_MANIFEST[@]}" -eq 0 ]; then
    ok "privacy manifests" "host + sidecar present, lint-clean"
else
    die "privacy manifests" "${MISSING_MANIFEST[*]}"
fi

# ---------------------------------------------------------------------------
# 9. Export compliance
#
# Silent-failure class: delete this key and EVERY other gate here still passes,
# while builds stop reaching testers — they sit in ASC as "Missing Compliance"
# forever, with no error anywhere in the build chain.
# ---------------------------------------------------------------------------
ENC=$(/usr/libexec/PlistBuddy -c 'Print :ITSAppUsesNonExemptEncryption' "$PLIST" 2>/dev/null || echo "MISSING")
if [ "$ENC" != "MISSING" ]; then
    ok "export compliance" "ITSAppUsesNonExemptEncryption = $ENC"
else
    die "export compliance" "ITSAppUsesNonExemptEncryption absent — builds stall in Missing Compliance"
fi

# ---------------------------------------------------------------------------
# 10. App Store §2.5.2 — re-run against the SIDECAR INSIDE THE PKG
#
# build-all.sh step 2c scans the source tree's sidecar. Fine inside one linear
# run; wrong under this script's premise, which is that the artefact handed to
# the uploader gets re-checked whatever produced it.
# ---------------------------------------------------------------------------
SIDECAR="$APP/Contents/Resources/bristlenose-sidecar"
SCANNER="$SCRIPT_DIR/check-sidecar-appstore-strings.sh"
if [ ! -d "$SIDECAR" ]; then
    die "§2.5.2 string scan" "no sidecar at Contents/Resources/bristlenose-sidecar"
elif [ ! -x "$SCANNER" ]; then
    # die, not skip: a skip left the package SHIPPABLE with nothing scanned.
    die "§2.5.2 string scan" "scanner not executable at $SCANNER, nothing was checked"
else
    # Plain output (BN_REPORT=0), and the verdict told by exit code. Until 1 Dec 2026
    # this printed `tail -2` of the boxed report, which is the box's border: a ✗ on
    # 7324 that named nothing, and turned out to be a scan that could not run (it
    # overlapped a sidecar build in the same checkout), not a literal. 1 is a literal
    # only when the scanner names its carrier; an uncaught Python error exits 1 too.
    PYZ_RC=0
    BN_REPORT=0 "$SCANNER" "$SIDECAR" >"$WORK/pyz.log" 2>&1 || PYZ_RC=$?
    CARRIERS=$(grep -E '^  (PYZ frozen module|on-disk file):' "$WORK/pyz.log" | head -3 | sed 's/^ *//' | tr '\n' ';' || true)
    if [ "$PYZ_RC" -eq 0 ]; then
        ok "§2.5.2 string scan" "no App-Store-noncompliant literal (NEEDLES) in bundled PYZ"
    elif [ "$PYZ_RC" -eq 1 ] && [ -n "$CARRIERS" ]; then
        die "§2.5.2 string scan" "literal found (exit 1) — App Review rejects it: $CARRIERS"
    else
        # `|| true`: a scanner killed with no error line leaves grep nothing to
        # match, and under set -e that ended the gate with no row and no reason.
        PYZ_WHY=$(grep -E '^(error|Error|Traceback)|Error:' "$WORK/pyz.log" | tail -1 || true)
        die "§2.5.2 string scan" "the scan could not run (exit $PYZ_RC), nothing was checked: ${PYZ_WHY:-$(grep -v '^\s*$' "$WORK/pyz.log" | tail -1)}"
    fi
fi

# ---------------------------------------------------------------------------
# 11. Provisioning profile expiry
#
# The canonical evening-waster: an expired profile archives fine locally and only
# App Store Connect objects. Warn at T-30 so it never becomes a surprise.
# ---------------------------------------------------------------------------
EMBEDDED="$APP/Contents/embedded.provisionprofile"
if [ ! -f "$EMBEDDED" ]; then
    die "provisioning profile" "no embedded.provisionprofile in the payload"
else
    security cms -D -i "$EMBEDDED" > "$WORK/prof.plist" 2>/dev/null || true
    EXP=$(/usr/libexec/PlistBuddy -c 'Print :ExpirationDate' "$WORK/prof.plist" 2>/dev/null || echo "")
    if [ -z "$EXP" ]; then
        die "provisioning profile" "could not read ExpirationDate"
    else
        EXP_EPOCH=$(date -j -f "%a %b %d %T %Z %Y" "$EXP" "+%s" 2>/dev/null || echo 0)
        NOW=$(date +%s)
        DAYS=$(( (EXP_EPOCH - NOW) / 86400 ))
        if [ "$EXP_EPOCH" -eq 0 ]; then
            die "provisioning profile" "unparseable ExpirationDate: $EXP"
        elif [ "$DAYS" -lt 0 ]; then
            die "provisioning profile" "EXPIRED ${DAYS#-} days ago"
        elif [ "$DAYS" -lt 30 ]; then
            say "  ⚠ provisioning profile             expires in $DAYS days — renew before it bites"
            ok "provisioning profile" "valid, $DAYS days left"
        else
            ok "provisioning profile" "valid, $DAYS days left"
        fi
    fi
fi

# ---------------------------------------------------------------------------
# 12. Apple's own validator — LAST, because it is the only one that costs a round
# trip. Skipped for ad-hoc builds and when no ASC credential is configured, so
# build-all.sh's every-build path stays offline.
# ---------------------------------------------------------------------------
CONF="$SCRIPT_DIR/.ship-local.conf"
# shellcheck source=/dev/null
[ -f "$CONF" ] && . "$CONF"
KEY_ID="${BRISTLENOSE_ASC_KEY_ID:-}"
ISSUER="${BRISTLENOSE_ASC_ISSUER_ID:-}"

if [ "${SIGN_IDENTITY:-}" = "-" ]; then
    skip "App Store validation" "ad-hoc identity — nothing to validate"
elif [ -z "$KEY_ID" ] || [ -z "$ISSUER" ]; then
    skip "App Store validation" "no ASC credential configured (see .ship-local.conf)"
elif [ "${BN_SKIP_ASC_VALIDATE:-}" = "1" ]; then
    # Set ONLY by upload-testflight.sh, which runs this gate as its precondition
    # and then immediately transfers the pkg with --upload-package — whose
    # server side runs the same validation on the same bytes minutes later.
    # Running validate-app here too shipped the 675 MB artefact to Apple TWICE
    # back to back (~8 min, ~10% of the release's wall clock) to learn the same
    # answer, and a server-rejectable pkg discovered at upload costs the same
    # transfer it would have cost to discover pre-upload. Expected loss: ~zero.
    # (This also covers the duplicate-build-number refusal that validate-app
    # used to catch pre-transfer — the upload rejects it identically.)
    # A STANDALONE gate run never sets this: there, validate-app is the best
    # dry run available — server-side, on the real artefact — and stays.
    skip "App Store validation" "skipped by the uploader — --upload-package revalidates server-side (BN_SKIP_ASC_VALIDATE=1)"
elif xcrun altool --validate-app "$PKG" --type macos \
        --apiKey "$KEY_ID" --apiIssuer "$ISSUER" >"$WORK/validate.log" 2>&1; then
    ok "App Store validation" "altool --validate-app: no issues"
else
    die "App Store validation" "altool rejected it — Apple's own words below"
    sed 's/^/        /' "$WORK/validate.log" >&2
fi

# ---------------------------------------------------------------------------
echo
if [ "$FAILURES" -eq 0 ]; then
    printf '  \033[32mSHIPPABLE\033[0m  %s · %s (%s)\n\n' \
        "$(du -h "$PKG" | cut -f1)" "$GOT_VER" "$GOT_BUILD"
    exit 0
fi
printf '  \033[31mNOT SHIPPABLE\033[0m  %d check(s) failed — do not upload.\n\n' "$FAILURES"
exit 1
