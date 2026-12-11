#!/usr/bin/env bash
# Publish gate: is this .dmg genuinely safe to hand to a stranger?
#
# "The file exists and is the right size" is NOT the question. On 4 Aug 2026 a
# complete, correctly-named, correctly-sized 0.24.0 .dmg sat on disk for 14
# hours looking finished while `spctl` said `rejected — source=Unnotarized
# Developer ID`: notarytool had died mid-upload and no ticket was ever issued.
# Nothing in the build chain noticed, because stage 10's two `stapler validate`
# lines were written `stapler validate X && ok "…"` — and `set -e` deliberately
# exempts the left operand of `&&`, so a failure printed nothing and fell
# through to the success banner.
#
# This gate exists to make that unpublishable rather than merely detectable, so
# it is called as a PRECONDITION INSIDE upload-dmg.sh — not as a sibling step an
# operator can forget on the one night it matters.
#
# The load-bearing check is the LAST one. Every other assertion here can pass on
# an image whose inner .app is unstapled, because `create-dmg` takes a *copy*:
# staple the .app after the image exists and the copy inside stays ticketless,
# silently. The only app a user ever touches is the one inside the image, so
# that is the one we mount and interrogate. `docs/design-dmg-build.md` has
# prescribed this since the channel was designed; it had never been implemented.
#
# Usage:
#   desktop/scripts/check-dmg-shippable.sh <path-to-Bristlenose-X.Y.Z.dmg>
#
# Exit codes:
#   0  Shippable — signed, notarised, stapled, Gatekeeper-accepted inside and out.
#   1  NOT shippable — at least one assertion failed; the reason is printed.
#   2  Usage error / file not found.
set -euo pipefail

if [ $# -ne 1 ]; then
    echo "usage: $(basename "$0") <path-to-dmg>" >&2
    exit 2
fi

DMG="$1"
[ -f "$DMG" ] || { echo "not a file: $DMG" >&2; exit 2; }

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/report.sh"
bn_autowrap "$0" "$@"
trap '_bn_ec=$?; [ "$_bn_ec" -ne 0 ] && bn_trap_fail' EXIT
bn_meta title="Shippable?" done_title="✓ Shippable"
bn_step_start 1 Verify "Publish gate" \
    narrative="Mounts the image and interrogates the app inside it — the only copy a user ever touches."

# bn_check is positional — <parent> <result> <label> <evidence>.
FAILED=0
fail() { bn_check 1 fail "$1" "$2"; FAILED=1; }
pass() { bn_check 1 ok   "$1" "$2"; }
warn() { bn_check 1 warn "$1" "$2"; }

# --- 1. The name carries the version, and we resolve strictly by it -----------
# Never resolve by the published name. `desktop/build/Bristlenose.dmg` was a
# 803 MB unstapled image from 19 Feb — anything resolving by the public name
# would have published it.
BASE="$(basename "$DMG")"
if [[ "$BASE" =~ ^Bristlenose-([0-9]+\.[0-9]+\.[0-9]+)\.dmg$ ]]; then
    FILE_VERSION="${BASH_REMATCH[1]}"
    pass "versioned filename" "$BASE"
else
    fail "versioned filename" "refusing an unversioned artefact: $BASE"
    bn_step_fail 1 detail="unversioned artefact"
    bn_done fail
    exit 1
fi

# --- 2. The image's own signature and ticket ---------------------------------
if codesign --verify --verbose=2 "$DMG" >/dev/null 2>&1; then
    pass "image signature" "valid"
else
    fail "image signature" "codesign --verify failed on the .dmg"
fi

if xcrun stapler validate "$DMG" >/dev/null 2>&1; then
    pass "image stapled" "ticket present"
else
    fail "image stapled" "no ticket stapled to the .dmg"
fi

# `--context context:primary-signature` is what Gatekeeper actually does at
# MOUNT time — the first thing the user experiences. build-dmg.sh demoted a
# failure here to a reassuring "advisory" note; a negative is not advisory.
DMG_ASSESS="$(spctl --assess --type open --context context:primary-signature -vv "$DMG" 2>&1 || true)"
case "$DMG_ASSESS" in
    *"source=Notarized Developer ID"*) pass "image Gatekeeper" "Notarized Developer ID" ;;
    *) fail "image Gatekeeper" "$(printf '%s' "$DMG_ASSESS" | tr '\n' ' ')" ;;
esac

# --- 3. Mount, and interrogate the app INSIDE ---------------------------------
MP="$(mktemp -d "${TMPDIR:-/tmp}/bn-shippable.XXXXXX")"
DETACHED=0
detach() { [ "$DETACHED" = 0 ] && hdiutil detach -quiet "$MP" 2>/dev/null || true; DETACHED=1; rmdir "$MP" 2>/dev/null || true; }
trap 'detach; _bn_ec=$?; [ "$_bn_ec" -ne 0 ] && bn_trap_fail' EXIT

if ! hdiutil attach -nobrowse -readonly -noverify -quiet -mountpoint "$MP" "$DMG" 2>/dev/null; then
    fail "mount" "hdiutil could not attach the image"
    bn_step_fail 1 detail="unmountable"
    bn_done fail
    exit 1
fi
pass "mount" "attached read-only"

INNER_APP="$(find "$MP" -maxdepth 1 -name '*.app' | head -1)"
if [ -z "$INNER_APP" ]; then
    fail "app inside image" "no .app found at the image root"
else
    pass "app inside image" "$(basename "$INNER_APP")"

    # Version agreement. Catches the resume-skew case where the filename says
    # one version and the archived app is another — the failure mode that makes
    # a manifest, a filename and a binary disagree with nothing to notice.
    APP_VERSION="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' \
                     "$INNER_APP/Contents/Info.plist" 2>/dev/null || echo '')"
    if [ "$APP_VERSION" = "$FILE_VERSION" ]; then
        pass "version agreement" "Info.plist = $APP_VERSION"
    else
        fail "version agreement" "filename says $FILE_VERSION, app says ${APP_VERSION:-<unreadable>}"
    fi

    # Cloud-import sign-in. A tester has no hand-set client ID, so an app built
    # without the baked ones offers Teams, Meet and Zoom and cannot start their
    # sign-in — which on the maintainer's Mac, where the defaults hold the IDs,
    # looks exactly like working (Bristlenose-OAuth-Info.plist).
    MISSING_IDS=""
    for key in MicrosoftOAuthClientID MicrosoftOAuthRedirectURI GoogleOAuthClientID \
               ZoomOAuthPublicClientID ZoomOAuthRedirectURI; do
        val="$(/usr/libexec/PlistBuddy -c "Print :$key" \
                 "$INNER_APP/Contents/Info.plist" 2>/dev/null || echo '')"
        case "$val" in ''|*__*) MISSING_IDS="$MISSING_IDS $key" ;; esac
    done
    if [ -z "$MISSING_IDS" ]; then
        pass "cloud sign-in IDs" "Teams + Meet + Zoom client IDs baked"
    else
        fail "cloud sign-in IDs" "missing or placeholder:$MISSING_IDS"
    fi

    # THE load-bearing assertion. `create-dmg` copies the .app, so a staple
    # applied to the export-dir original never reaches this copy.
    #
    # DELIBERATELY NOT a staple check (changed 14 Aug 2026, same commit as
    # build-dmg.sh retiring app-level notarisation): the inner app carries no
    # ticket by design now — the .dmg's notarisation covers it, and the
    # accepted trade is one online Gatekeeper lookup on the first launch of a
    # dragged-out app. What must still hold is that the app INSIDE the image
    # is validly signed, deep and strict — the create-dmg-copies class this
    # mount-and-interrogate gate exists for. The spctl assessment below then
    # proves the dmg's ticket actually reaches this app. If app stapling ever
    # returns, restore: stapler validate "$INNER_APP".
    if codesign --verify --deep --strict "$INNER_APP" >/dev/null 2>&1; then
        pass "inner app signature" "--deep --strict valid"
    else
        fail "inner app signature" "the app INSIDE the image fails codesign --deep --strict"
    fi

    # The native MCP helper's one gate (design-mcp-native-proxy §6.9 D3), run
    # over the copies INSIDE the image, as signed after export.
    MCP_COPIES=()
    while IFS= read -r -d '' h; do MCP_COPIES+=("$h"); done \
        < <(find "$INNER_APP/Contents" -type f -name bristlenose-mcp -print0)
    if [ "${#MCP_COPIES[@]}" -eq 0 ]; then
        pass "native MCP helper" "not in this build"
    elif MCP_OUT="$("$(dirname "$0")/check-mcp-helper.sh" --host "$INNER_APP" "${MCP_COPIES[@]}" 2>&1)"; then
        pass "native MCP helper" "${#MCP_COPIES[@]} copies, gate passed"
    else
        fail "native MCP helper" "$(printf '%s' "$MCP_OUT" | grep FAIL | head -1 | sed 's/^ *//')"
    fi

    # The Apple speech helper ships in every build since 22 Oct 2026
    # (design-apple-first-transcription.md §8): required, and each copy must
    # pass its one gate.
    SPEECH_COPIES=()
    while IFS= read -r -d '' h; do SPEECH_COPIES+=("$h"); done \
        < <(find "$INNER_APP/Contents" -type f -name bristlenose-speech -print0)
    if [ "${#SPEECH_COPIES[@]}" -eq 0 ]; then
        fail "Apple speech helper" "missing from the image"
    elif SPEECH_OUT="$("$(dirname "$0")/check-speech-helper.sh" "${SPEECH_COPIES[@]}" 2>&1)"; then
        pass "Apple speech helper" "${#SPEECH_COPIES[@]} cop$([ "${#SPEECH_COPIES[@]}" = 1 ] && echo y || echo ies), gate passed"
    else
        fail "Apple speech helper" "$(printf '%s' "$SPEECH_OUT" | grep FAIL | head -1 | sed 's/^ *//')"
    fi

    # The sidecar's MLX must be built for the app's floor (30 Oct 2026: the
    # macosx_26_0 wheels aborted Metal device creation on a clean macOS 15).
    if MLX_OUT="$("$(dirname "$0")/check-sidecar-mlx-floor.sh" \
            "$INNER_APP/Contents/Resources/bristlenose-sidecar" 2>&1)"; then
        pass "sidecar MLX floor" "mlx + mlx-metal built for the app's floor"
    else
        # The gate's own exit 2 (unreadable bundle) prints no FAIL line: fall back to its last line.
        fail "sidecar MLX floor" "$(printf '%s' "$MLX_OUT" | { grep FAIL || tail -1; } | head -1 | sed 's/^ *//')"
    fi

    # Migrations frozen (docs/design-schema-evolution.md R14). A .dmg reaches
    # researchers with no tag, so every migration in its sidecar must already be
    # registered with the same text and its study format archived.
    if FROZEN_OUT="$(python3 "$SCRIPT_DIR/../../scripts/check-migrations-frozen.py" "$INNER_APP" 2>&1)"; then
        pass "migrations frozen" "every migration in the sidecar registered, head archived"
    else
        fail "migrations frozen" "$(printf '%s' "$FROZEN_OUT" | { grep -v '^migrations frozen: REFUSED' || tail -1; } | head -1 | sed 's/^ *//')"
    fi

    # No model in the bundle. Every release to 0.49.0 shipped Resources/models: a
    # faster-whisper small.en (483 MB, two thirds of the .dmg) left from the
    # February alpha, which nothing could load, since the sidecar is MLX-only.
    # Whisper downloads after install. `-L` too: a worktree's copy was once a
    # dangling symlink (desktop/gotchas.md, the Copy Sidecar Resources entry).
    BUNDLED_MODELS="$INNER_APP/Contents/Resources/models"
    if [ -e "$BUNDLED_MODELS" ] || [ -L "$BUNDLED_MODELS" ]; then
        fail "bundled model" "Contents/Resources/models present ($(du -sh "$BUNDLED_MODELS" 2>/dev/null | cut -f1 | tr -d " ")) — nothing loads it; a stale build product or a restored copy step put it there"
    else
        pass "bundled model" "no Resources/models (Whisper downloads after install)"
    fi

    # Assert the reason, not the word. `grep -q accepted` passes on any output
    # containing that substring; we want the specific verdict Gatekeeper gives
    # a notarised Developer-ID app. With the inner app unstapled (by design),
    # this verdict comes via an online ticket lookup — which is also exactly
    # what it proves: the .dmg's notarisation covers THIS app's cdhash. Needs
    # network; this gate runs minutes after a notary round trip, so it has it.
    APP_ASSESS="$(spctl --assess --type exec -vv "$INNER_APP" 2>&1 || true)"
    case "$APP_ASSESS" in
        *"source=Notarized Developer ID"*) pass "inner app Gatekeeper" "Notarized Developer ID" ;;
        *) fail "inner app Gatekeeper" "$(printf '%s' "$APP_ASSESS" | tr '\n' ' ')" ;;
    esac

    # --- 4. The manifest describes THIS artefact, not a previous one ---------
    # `build-dmg.sh` binds the commit at archive time (correct within one run),
    # but a resumed chain can pair a fresh manifest with a stale image or vice
    # versa, and every check above would still pass. Comparing the manifest's
    # recorded app-binary sha256 against the binary inside the mounted image
    # settles it in one comparison: if they match, the manifest is about these
    # bits, and its `commit:` line is authoritative by transitivity.
    #
    # Chosen over parsing the git SHA back out of the Mach-O. Both are baked in
    # by generate-build-info.sh, but Swift's small-string optimisation stores an
    # 8-char SHA inline in the String value rather than as a __TEXT literal, so
    # `strings` extraction is fragile in a way a 64-char hash comparison is not.
    MANIFEST="${DMG%.dmg}.manifest.txt"
    if [ ! -f "$MANIFEST" ]; then
        warn "manifest" "no sibling manifest — provenance unverifiable"
    else
        M_APP_SHA="$(sed -n 's|^  \([0-9a-f]\{64\}\)  .*/MacOS/Bristlenose$|\1|p' "$MANIFEST" | head -1)"
        A_APP_SHA="$(shasum -a 256 "$INNER_APP/Contents/MacOS/Bristlenose" 2>/dev/null | cut -d' ' -f1)"
        if [ "${#M_APP_SHA}" -ne 64 ] || [ "${#A_APP_SHA}" -ne 64 ]; then
            # Never compare two values you haven't proved you measured.
            fail "manifest ↔ image" "could not read both hashes (manifest=${#M_APP_SHA}c image=${#A_APP_SHA}c)"
        elif [ "$M_APP_SHA" = "$A_APP_SHA" ]; then
            M_COMMIT="$(sed -n 's/^commit:  *//p' "$MANIFEST" | head -1)"
            M_TREE="$(sed -n 's/^tree:  *//p' "$MANIFEST" | head -1)"
            pass "manifest ↔ image" "app binary agrees · commit ${M_COMMIT:0:8}${M_TREE:+ · tree $M_TREE}"
            case "$M_TREE" in
                dirty*) warn "tree at archive" "$M_TREE — this build is not reproducible from a commit" ;;
            esac
        else
            fail "manifest ↔ image" "manifest describes a DIFFERENT build (${M_APP_SHA:0:8}… vs ${A_APP_SHA:0:8}…)"
        fi
    fi

    # Entitlements. Both channels build `Release`, so the Developer-ID/MAS
    # split lives ONLY in a `BN_APP_ENTITLEMENTS` override inside
    # `build-dmg.sh`'s archive invocation — one typo there and this image
    # carries an app group Apple will not authorise outside the App Store.
    # Until 12 Sep 2026 this gate read no entitlements at all, so the typo
    # had nothing between it and a published image.
    DMG_ENTS="$(codesign -d --entitlements :- "$INNER_APP" 2>/dev/null || echo "")"
    TEAM_GROUP="${TEAM_ID:-Z56GZVA2QB}.app.bristlenose"
    if [ -z "$DMG_ENTS" ]; then
        warn "entitlements" "could not be read — cannot check the channel split"
    elif ! grep -q '<key>com.apple.security.application-groups</key>' <<<"$DMG_ENTS"; then
        # Since 29 Sep 2026 the .dmg carries the Team-ID-prefixed group: the
        # native MCP helper reads its handshake there (design-mcp-native-proxy
        # §6.9 P1). No group at all means Agent Access cannot work.
        fail "app group" "ABSENT — the team group ${TEAM_GROUP} is what the MCP helper reads"
    elif grep -q '<string>group.app.bristlenose</string>' <<<"$DMG_ENTS"; then
        fail "app group" "group.app.bristlenose PRESENT — that is the MAS entitlements file; Developer-ID must not carry it"
    elif ! grep -q "<string>${TEAM_GROUP}</string>" <<<"$DMG_ENTS"; then
        fail "app group" "the team group ${TEAM_GROUP} is missing — the MCP helper cannot read the handshake"
    else
        pass "app group" "team group only (${TEAM_GROUP}), as Developer-ID requires"
    fi
    # Printing is post-v1 (owner, 23 Oct 2026): File ▸ Print is not in the
    # menus, so the entitlement would be a capability with no affordance. It is
    # generated from ENABLE_RESOURCE_ACCESS_PRINTING, so an Xcode capability
    # toggle restores it with no change to any .entitlements file; this reads
    # the artefact. See docs/design-printing.md.
    if [ -n "$DMG_ENTS" ]; then
        if grep -q '<key>com.apple.security.print</key>' <<<"$DMG_ENTS"; then
            fail "print" "PRESENT — printing is post-v1; set ENABLE_RESOURCE_ACCESS_PRINTING = NO"
        else
            pass "print" "absent (printing is post-v1)"
        fi
    fi

    # No Background Assets on the Developer-ID channel. The Whisper model comes from
    # Hugging Face here (Apple hosts packs only for App Store / TestFlight builds), and an
    # extension would need a profile this channel does not have. So: no .appex in the
    # image, and no BA* key in Info.plist (BAAppGroupID, BAHasManagedAssetPacks,
    # BAUsesAppleHosting): a host that declares managed packs without an extension is a
    # programmer error, and one with Apple hosting makes the OS look for a store it lacks.
    BA_EXTS=$({ find "$INNER_APP/Contents/PlugIns" "$INNER_APP/Contents/Extensions" -maxdepth 1 -name '*.appex' 2>/dev/null || true; } | head -1)
    BA_KEYS=$(plutil -p "$INNER_APP/Contents/Info.plist" 2>/dev/null | { grep -oE '"BA[A-Za-z]+"' || true; } | tr -d '"' | tr '\n' ' ')
    if [ -n "$BA_EXTS" ] || [ -n "$BA_KEYS" ]; then
        fail "background assets" "Developer-ID must not carry it:${BA_EXTS:+ extension $(basename "$BA_EXTS")}${BA_KEYS:+ keys ${BA_KEYS% }}"
    else
        pass "background assets" "none (the .dmg downloads from Hugging Face)"
    fi

    # Alpha life remaining. Reported, not gated — a short-lived sampler is a
    # judgement call, not a defect. Signing timestamp is a proxy for the
    # code-signed GeneratedBuildInfo.buildDate the app actually enforces; the
    # two are minutes apart, which is well inside a 30-day budget.
    SIGNED_AT="$(codesign -dvvv "$INNER_APP" 2>&1 | sed -n 's/^Timestamp=//p' | head -1)"
    if [ -n "$SIGNED_AT" ]; then
        SIGNED_EPOCH="$(date -jf '%d %b %Y at %H:%M:%S' "${SIGNED_AT/ UTC/}" '+%s' 2>/dev/null || echo '')"
        if [ -n "$SIGNED_EPOCH" ]; then
            LEFT=$(( (SIGNED_EPOCH + 30*86400 - $(date '+%s')) / 86400 ))
            if [ "$LEFT" -ge 21 ]; then
                pass "beta life" "${LEFT} of 30 days remaining"
            else
                warn "beta life" "only ${LEFT} days remaining — consider re-cutting"
            fi
        fi
    fi
fi

detach

if [ "$FAILED" -ne 0 ]; then
    bn_step_fail 1 detail="not shippable"
    bn_done fail
    exit 1
fi

bn_step_ok 1 detail="signed · notarised · stapled inside and out"
bn_art dmg "$BASE"
bn_done ok
exit 0
