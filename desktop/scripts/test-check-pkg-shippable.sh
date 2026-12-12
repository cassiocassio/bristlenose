#!/usr/bin/env bash
# Negative fixtures for check-pkg-shippable.sh.
#
# Every assertion is shown to FAIL on its own violation, because a gate that
# can't fail is worse than no gate — it converts "unchecked" into "checked and
# fine", which is the more expensive state to be in.
#
# This is not paranoia. The gate's FIRST run against a real .pkg reported
# "223 of 227 Mach-Os missing app-sandbox" — a false alarm, because the check
# matched every Mach-O rather than only executables (207 of those are Python .so
# bundles, which carry no entitlements by design). It looked exactly like a
# blocker. A gate is only worth what its failure mode is worth, so each one gets
# driven red here before it is trusted green.
#
# Method: build a tiny synthetic .app, sign it ad-hoc, wrap it with pkgbuild,
# then mutate ONE thing per case and assert the gate rejects it FOR THAT ROW.
#
# Every fixture is rejected whatever the case — it has an unsigned installer, no
# provisioning profile, no speech helper — so the exit code proves nothing, and
# the row LABEL proves nothing either, because the ✓ line prints it too. Until
# 22 Oct 2026 cases 1-6 matched the label and could not fail: turning the export
# compliance row's die into an ok left this harness at 9 passed. So a negative
# case matches its row's ✗ line, and an intact fixture must print that row's ✓
# line — the second half catches a row that always fails, which the first half
# would read as a pass.
#
# A synthetic pkg is ~50 KB and builds in under a second, so this runs in the
# inner loop; the real 644 MB artefact is exercised by the positive path in
# build-all.sh.
#
# Deliberately NOT covered here (needs a real signed artefact, so it is proven
# by the green run against the actual .pkg rather than synthesised):
#   - the §2.5.2 PYZ scan (needs a real PyInstaller bundle)
#   - Apple's --validate-app (needs a credential and a network round trip)
#   - designated-requirement / Team ID (ad-hoc signing has no team)
#
# Usage: test-check-pkg-shippable.sh
# Exit:  0 all cases behaved · 1 at least one gate failed to fail
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
if [ "$(uname)" != Darwin ] || ! command -v pkgbuild >/dev/null 2>&1; then
    echo "check-pkg-shippable: skipped — needs macOS (codesign, pkgbuild)"; exit 0
fi
GATE="$SCRIPT_DIR/check-pkg-shippable.sh"
[ -x "$GATE" ] || { echo "gate not executable: $GATE" >&2; exit 2; }
# Synthetic fixtures must never reach Apple: the gate runs altool --validate-app
# with the machine's App Store Connect key unless the identity is ad-hoc.
export SIGN_IDENTITY=-
# And the uploader's skip too: the gate sources .ship-local.conf after reading
# the environment, so a conf that ever set SIGN_IDENTITY would undo the line above.
export BN_SKIP_ASC_VALIDATE=1

# The fixture carries the working tree's version, read as the gate reads it, so
# the intact fixture passes the version row and case 3 is a real mismatch.
ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
TREE_VER=$(sed -n 's/^__version__ *= *"\(.*\)"/\1/p' "$ROOT/bristlenose/__init__.py" 2>/dev/null | head -1)
TREE_BUILD=$(sed -n 's/.*CURRENT_PROJECT_VERSION = \([0-9]*\);.*/\1/p' \
    "$ROOT/desktop/Bristlenose/Bristlenose.xcodeproj/project.pbxproj" 2>/dev/null | head -1)
[ -n "$TREE_VER" ] && [ -n "$TREE_BUILD" ] \
    || { echo "cannot read the working tree's version/build under $ROOT" >&2; exit 2; }

PASS=0; FAIL=0; SKIP=0
WORK=$(mktemp -d "${TMPDIR:-/tmp}/bn-gate-test.XXXXXX")
trap 'rm -rf "$WORK"' EXIT

pass() { printf '  \033[32m✓\033[0m %s\n' "$*"; PASS=$((PASS+1)); }
fail() { printf '  \033[31m✗\033[0m %s\n' "$*" >&2; FAIL=$((FAIL+1)); }
skip() { printf '  \033[2m—\033[0m %s\n' "$*"; SKIP=$((SKIP+1)); }

# build_app <dir> — a minimal, structurally-valid .app the gate can chew on.
build_app() {
    local app="$1/Bristlenose.app"
    mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources/bristlenose-sidecar"
    # A real Mach-O executable, so `file` classifies it as one.
    # FIXTURE_ADAPTER=1: the host carries the adapter's class name, as a flag-on build does.
    if [ "${FIXTURE_ADAPTER:-0}" = 1 ]; then
        printf 'const char marker[]="_TtC11Bristlenose23AssetPackManagerAdapter";\nint main(void){return marker[0]==0;}' > "$WORK/m.c"
    else
        printf 'int main(void){return 0;}' > "$WORK/m.c"
    fi
    cc -o "$app/Contents/MacOS/Bristlenose" "$WORK/m.c" 2>/dev/null
    cp "$app/Contents/MacOS/Bristlenose" "$app/Contents/Resources/bristlenose-sidecar/bristlenose-sidecar"
    # The frozen migrations, where PyInstaller puts them (row 3c). The registered copies,
    # not the tree's: a migration not yet frozen must not turn this suite red.
    python3 "$ROOT/scripts/copy-frozen-migrations.py" \
        "$app/Contents/Resources/bristlenose-sidecar/_internal/bristlenose/server/alembic/versions" \
        --stamp "$app/Contents/Resources/bristlenose-sidecar/.file-formats.json" >&2
    cat > "$app/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>app.bristlenose</string>
  <key>CFBundleExecutable</key><string>Bristlenose</string>
  <key>CFBundleShortVersionString</key><string>$TREE_VER</string>
  <key>CFBundleVersion</key><string>$TREE_BUILD</string>
  <key>ITSAppUsesNonExemptEncryption</key><false/>
  <key>MicrosoftOAuthClientID</key><string>00000000-0000-0000-0000-000000000000</string>
  <key>MicrosoftOAuthRedirectURI</key><string>msauth.app.bristlenose://auth</string>
  <key>GoogleOAuthClientID</key><string>0-test.apps.googleusercontent.com</string>
  <key>ZoomOAuthPublicClientID</key><string>test-zoom-public-client-id</string>
  <key>ZoomOAuthRedirectURI</key><string>https://bristlenose.invalid/auth/zoom</string>
</dict></plist>
PLIST
    for m in Contents/Resources Contents/Resources/bristlenose-sidecar; do
        cat > "$app/$m/PrivacyInfo.xcprivacy" <<'P'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>NSPrivacyTracking</key><false/></dict></plist>
P
    done
    echo "$app"
}

# Signing the bundle re-signs its main executable, so the bundle is signed with
# the host's options too. A bare `codesign --sign - "$app"` here stripped the
# host's runtime flag and entitlements, until 22 Oct 2026: every fixture then
# failed the host sandbox, hardened runtime and nested sandbox rows, and cases 5
# and 6 passed on the host whatever their own mutation did.
sign_app() {   # sign_app <app> <entitlements-or-empty>
    local app="$1" ents="${2:-}" b
    for b in "$app/Contents/Resources/bristlenose-sidecar/bristlenose-sidecar" "$app"; do
        if [ -n "$ents" ]; then
            codesign --force --options=runtime --entitlements "$ents" --sign - "$b" 2>/dev/null
        else
            codesign --force --options=runtime --sign - "$b" 2>/dev/null
        fi
    done
}

make_pkg() {   # make_pkg <app> <out.pkg>
    pkgbuild --component "$1" --install-location /Applications "$2" >/dev/null 2>&1
}

ENTS="$WORK/ents.plist"
cat > "$ENTS" <<'E'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>com.apple.security.app-sandbox</key><true/></dict></plist>
E

# expect_reject <label> <pattern> <pkg> — <pattern> must match only the row's ✗
# line ("✗.*<row label>", or its detail text), never the bare label.
expect_reject() {
    local label="$1" pattern="$2" pkg="$3" out
    out=$("$GATE" "$pkg" 2>&1)
    if [ $? -eq 0 ]; then
        fail "$label — gate PASSED a broken pkg (it cannot fail on this)"
    elif grep -qi "$pattern" <<<"$out"; then
        pass "$label"
    else
        fail "$label — rejected, but not for the expected reason"
        sed 's/^/        /' <<<"$out" | grep -i '✗' >&2
    fi
}

# reject_case <label> <pattern> <dir> — package <dir>'s app and expect_reject it.
# A pkgbuild failure is a failed case, not a skipped one: `make_pkg && expect`
# would run no assertion and count nothing.
reject_case() {
    if make_pkg "$3/Bristlenose.app" "$3/t.pkg"; then
        expect_reject "$1" "$2" "$3/t.pkg"
    else
        fail "$1 — pkgbuild failed, case not run"
    fi
}

# expect_row_passes <label> <pattern> — <pattern> matches the row's ✓ line in
# the intact fixture's output. Asserts the ✓, not the absence of the ✗: a gate
# that never ran prints neither, and an absence check would pass it.
expect_row_passes() {
    if grep -qi "$2" <<<"$INTACT_OUT"; then
        pass "$1"
    else
        fail "$1 — row did not pass the intact fixture"
        sed 's/^/        /' <<<"$INTACT_OUT" | grep -i '✗' >&2
    fi
}

printf '\nNEGATIVE FIXTURES — check-pkg-shippable.sh\n\n'

command -v cc >/dev/null 2>&1 || { skip "no compiler — cannot synthesise Mach-Os"; printf '\n  %d passed · %d failed · %d skipped\n\n' "$PASS" "$FAIL" "$SKIP"; exit 0; }

# --- 1. privacy manifest deleted -------------------------------------------
D=$WORK/c1; mkdir -p "$D"; A=$(build_app "$D"); sign_app "$A" "$ENTS"
rm -f "$A/Contents/Resources/bristlenose-sidecar/PrivacyInfo.xcprivacy"
reject_case "privacy manifest absent" "✗.*privacy manifests" "$D"

# --- 2. export-compliance key removed ---------------------------------------
# The silent-failure case: without this, builds process fine and then sit in
# ASC as "Missing Compliance" forever, reaching no testers, with nothing red.
D=$WORK/c2; mkdir -p "$D"; A=$(build_app "$D")
/usr/libexec/PlistBuddy -c 'Delete :ITSAppUsesNonExemptEncryption' "$A/Contents/Info.plist" >/dev/null 2>&1
sign_app "$A" "$ENTS"
reject_case "export compliance absent" "✗.*export compliance" "$D"

# --- 3. version disagrees with the working tree ------------------------------
# Two rows, two cases: the gate reports them separately, so one matching pattern
# for both would let either row go dead behind the other.
D=$WORK/c3; mkdir -p "$D"; A=$(build_app "$D")
/usr/libexec/PlistBuddy -c 'Set :CFBundleShortVersionString 9.9.9' "$A/Contents/Info.plist" >/dev/null 2>&1
sign_app "$A" "$ENTS"
reject_case "stale artefact (marketing version mismatch)" "✗.*marketing version" "$D"

D=$WORK/c3b; mkdir -p "$D"; A=$(build_app "$D")
/usr/libexec/PlistBuddy -c "Set :CFBundleVersion $((TREE_BUILD + 1))" "$A/Contents/Info.plist" >/dev/null 2>&1
sign_app "$A" "$ENTS"
reject_case "stale artefact (build number mismatch)" "✗.*build number.*pkg is" "$D"

# --- 4. wrong bundle identifier ---------------------------------------------
D=$WORK/c4; mkdir -p "$D"; A=$(build_app "$D")
/usr/libexec/PlistBuddy -c 'Set :CFBundleIdentifier com.evil.other' "$A/Contents/Info.plist" >/dev/null 2>&1
sign_app "$A" "$ENTS"
reject_case "wrong bundle identifier" "✗.*bundle identifier" "$D"

# --- 5. nested executable missing app-sandbox — ASC rejection #2 -------------
# The regression this gate exists for. Sign the sidecar WITHOUT entitlements,
# the host WITH: codesign --verify still passes, only ASC would object.
D=$WORK/c5; mkdir -p "$D"; A=$(build_app "$D")
codesign --force --options=runtime --sign - "$A/Contents/Resources/bristlenose-sidecar/bristlenose-sidecar" 2>/dev/null
codesign --force --options=runtime --entitlements "$ENTS" --sign - "$A" 2>/dev/null
reject_case "nested executable unsandboxed" "✗.*nested app-sandbox" "$D"

# --- 6. hardened runtime absent — ITMS-90287 ---------------------------------
D=$WORK/c6; mkdir -p "$D"; A=$(build_app "$D")
codesign --force --entitlements "$ENTS" --sign - "$A/Contents/Resources/bristlenose-sidecar/bristlenose-sidecar" 2>/dev/null
codesign --force --entitlements "$ENTS" --sign - "$A" 2>/dev/null
reject_case "hardened runtime absent" "✗.*hardened runtime" "$D"

# --- 7. cloud sign-in ID missing ---------------------------------------------
# The quiet one: an app without the baked IDs offers Teams and Meet and cannot
# start either sign-in, and on a Mac whose defaults hold the IDs it looks fine.
D=$WORK/c7; mkdir -p "$D"; A=$(build_app "$D")
/usr/libexec/PlistBuddy -c 'Delete :GoogleOAuthClientID' "$A/Contents/Info.plist" >/dev/null 2>&1
sign_app "$A" "$ENTS"
# Glyph AND detail: the detail alone also matches a die turned into an ok that
# keeps its text, which is how this case survived its own mutation.
reject_case "cloud sign-in ID absent" "✗.*missing or placeholder: GoogleOAuthClientID" "$D"
for zkey in ZoomOAuthPublicClientID ZoomOAuthRedirectURI; do
    D=$WORK/c7-$zkey; mkdir -p "$D"; A=$(build_app "$D")
    /usr/libexec/PlistBuddy -c "Delete :$zkey" "$A/Contents/Info.plist" >/dev/null 2>&1
    sign_app "$A" "$ENTS"
    reject_case "Zoom sign-in key absent: $zkey" "✗.*missing or placeholder: $zkey" "$D"
done

# --- 8. host may print — printing is post-v1 ---------------------------------
# File ▸ Print is not in the menus for v1 (owner, 23 Oct 2026), so an artefact
# carrying com.apple.security.print is a capability with no affordance. The
# entitlement comes from a build setting, so an Xcode capability toggle brings it
# back with no diff in any .entitlements file; this row is what notices.
ENTS_PRINT="$WORK/ents-print.plist"
cat > "$ENTS_PRINT" <<'E'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>com.apple.security.app-sandbox</key><true/><key>com.apple.security.print</key><true/></dict></plist>
E
D=$WORK/c8; mkdir -p "$D"; A=$(build_app "$D"); sign_app "$A" "$ENTS_PRINT"
reject_case "host may print (post-v1)" "✗.*host print.*PRESENT" "$D"

# --- 10. Background Assets extension rows -----------------------------------
# Today's store build has no .appex and must keep passing (the positive control
# below). Each case here gives a build one extension, wrong in exactly one way.
ents_with() {   # ents_with <out> <extra-xml-keys>  — sandbox + whatever else
    cat > "$1" <<E
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>com.apple.security.app-sandbox</key><true/>$2</dict></plist>
E
}
GRP='<key>com.apple.security.application-groups</key><array><string>Z56GZVA2QB.app.bristlenose</string></array>'
OTHER_GRP='<key>com.apple.security.application-groups</key><array><string>group.com.evil.other</string></array>'
ents_with "$WORK/ents-host-grp.plist" "$GRP"
ents_with "$WORK/ents-ext-ok.plist" "$GRP"
ents_with "$WORK/ents-ext-nogrp.plist" ""
ents_with "$WORK/ents-ext-othergrp.plist" "$OTHER_GRP"
ents_with "$WORK/ents-ext-inherit.plist" "$GRP<key>com.apple.security.inherit</key><true/>"
cat > "$WORK/ents-ext-nosandbox.plist" <<E
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>$GRP</dict></plist>
E

# build_ext_app <dir> <ext-ents> [ext-version] [with-profile: 1|0] — a fixture
# with one extension, signed inside-out (extension first, then the host).
build_ext_app() {
    local d="$1" eents="$2" ever="${3:-$TREE_VER}" prof="${4:-1}" where="${5:-PlugIns}" a e
    a=$(build_app "$d"); e="$a/Contents/$where/BAExt.appex"
    mkdir -p "$e/Contents/MacOS"
    cp "$a/Contents/MacOS/Bristlenose" "$e/Contents/MacOS/BAExt"
    cat > "$e/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>app.bristlenose.BAExtension</string>
  <key>CFBundleExecutable</key><string>BAExt</string>
  <key>CFBundleShortVersionString</key><string>$ever</string>
  <key>CFBundleVersion</key><string>$TREE_BUILD</string>
</dict></plist>
PLIST
    [ "$prof" = 1 ] && printf 'profile' > "$e/Contents/embedded.provisionprofile"
    codesign --force --options=runtime --entitlements "$eents" --sign - "$e/Contents/MacOS/BAExt" 2>/dev/null
    codesign --force --options=runtime --entitlements "$eents" --sign - "$e" 2>/dev/null
    sign_app "$a" "$WORK/ents-host-grp.plist"
    echo "$a"
}

# D2 gate: an extension with no adapter in the host is refused; with the adapter it passes.
D=$WORK/ad0; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-ok.plist")
reject_case "extension embedded but the adapter not compiled in" "✗.*BA adapter.*without BA_WHISPER" "$D"
D=$WORK/ad1; mkdir -p "$D"; A=$(FIXTURE_ADAPTER=1 build_ext_app "$D" "$WORK/ents-ext-ok.plist")
if make_pkg "$A" "$D/t.pkg"; then AD_OUT=$("$GATE" "$D/t.pkg" 2>&1); else AD_OUT=""; fail "adapter fixture — pkgbuild failed"; fi
if grep -qi '✓.*BA adapter.*compiled into the host' <<<"$AD_OUT"; then pass "extension with the adapter compiled in → BA adapter row passes"; else fail "extension with the adapter did not pass the BA adapter row"; sed 's/^/        /' <<<"$AD_OUT" | grep -iE 'BA adapter' >&2; fi

D=$WORK/e0; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-ok.plist")
if make_pkg "$A" "$D/t.pkg"; then EXT_OUT=$("$GATE" "$D/t.pkg" 2>&1); else EXT_OUT=""; fail "intact extension fixture — pkgbuild failed"; fi
if grep -qi '✓.*extensions.*1 .appex' <<<"$EXT_OUT"; then
    pass "intact extension → extensions row passes"
else
    fail "intact extension → extensions row did not pass"; sed 's/^/        /' <<<"$EXT_OUT" | grep -iE '✗|extensions' >&2
fi

# The real form is an ExtensionKit extension in Contents/Extensions: the same row must see it.
D=$WORK/e0x; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-ok.plist" "$TREE_VER" 1 Extensions)
if make_pkg "$A" "$D/t.pkg"; then EXT_OUT=$("$GATE" "$D/t.pkg" 2>&1); else EXT_OUT=""; fi
if grep -qi '✓.*extensions.*1 .appex' <<<"$EXT_OUT"; then pass "an extension in Contents/Extensions is seen and passes"; else fail "an extension in Contents/Extensions was not seen"; fi
D=$WORK/e0y; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-nosandbox.plist" "$TREE_VER" 1 Extensions)
reject_case "an unsandboxed extension in Contents/Extensions is refused" "✗.*extensions.*BAExt.appex: no app-sandbox" "$D"

D=$WORK/e1; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-nosandbox.plist")
reject_case "extension unsandboxed" "✗.*extensions.*BAExt.appex: no app-sandbox" "$D"
D=$WORK/e2; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-inherit.plist")
reject_case "extension carries inherit" "✗.*extensions.*BAExt.appex: carries inherit" "$D"
D=$WORK/e3; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-nogrp.plist")
reject_case "extension without the app group" "✗.*extensions.*BAExt.appex: no app group" "$D"
D=$WORK/e4; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-othergrp.plist")
reject_case "extension in a different group" "✗.*extensions.*BAExt.appex: app group group.com.evil.other is not one the host holds" "$D"
D=$WORK/e5; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-ok.plist" "$TREE_VER" 0)
reject_case "extension without its own profile" "✗.*extensions.*BAExt.appex: no embedded provisioning profile" "$D"
# a group the host does not hold is refused even beside one it does
ents_with "$WORK/ents-ext-extra.plist" '<key>com.apple.security.application-groups</key><array><string>Z56GZVA2QB.app.bristlenose</string><string>group.com.evil.other</string></array>'
D=$WORK/e4b; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-extra.plist")
reject_case "extension holding the host's group plus another" "✗.*extensions.*BAExt.appex: app group group.com.evil.other is not one the host holds" "$D"
# the real shape: the host holds two groups, the extension only the Background Assets one
ents_with "$WORK/ents-host-two.plist" '<key>com.apple.security.application-groups</key><array><string>group.app.bristlenose</string><string>Z56GZVA2QB.app.bristlenose</string></array>'
D=$WORK/e4d; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-ok.plist"); sign_app "$A" "$WORK/ents-host-two.plist"
if make_pkg "$A" "$D/t.pkg"; then OUT4D=$("$GATE" "$D/t.pkg" 2>&1); else OUT4D=""; fi
if grep -qi '✓.*extensions.*1 .appex' <<<"$OUT4D"; then pass "extension with one of the host's two groups passes"; else fail "extension with one of the host's two groups did not pass"; sed 's/^/        /' <<<"$OUT4D" | grep -iE 'extensions' >&2; fi
# ...but an extension holding only the host's OTHER group is refused: it needs the team-prefixed group itself
ents_with "$WORK/ents-ext-team.plist" '<key>com.apple.security.application-groups</key><array><string>group.app.bristlenose</string></array>'
D=$WORK/e4e; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-team.plist"); sign_app "$A" "$WORK/ents-host-two.plist"
reject_case "extension without the Background Assets group" "✗.*extensions.*BAExt.appex: not in Z56GZVA2QB.app.bristlenose" "$D"
# a host with no readable group cannot vouch for an extension's
D=$WORK/e4c; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-ok.plist"); sign_app "$A" "$ENTS"
reject_case "host without an app group cannot vouch for an extension's" "✗.*extensions.*host has no readable app group" "$D"
# an extension carrying a copy of the host's profile
D=$WORK/e5b; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-ok.plist"); printf 'hostprofile' > "$A/Contents/embedded.provisionprofile"; cp "$A/Contents/embedded.provisionprofile" "$A/Contents/PlugIns/BAExt.appex/Contents/embedded.provisionprofile"
codesign --force --options=runtime --entitlements "$WORK/ents-ext-ok.plist" --sign - "$A/Contents/PlugIns/BAExt.appex" 2>/dev/null; sign_app "$A" "$WORK/ents-host-grp.plist"
reject_case "extension with a copy of the host's profile" "✗.*extensions.*its profile is a copy of the host's" "$D"
D=$WORK/e6; mkdir -p "$D"; A=$(build_ext_app "$D" "$WORK/ents-ext-ok.plist" "9.9.9")
reject_case "extension version differs from the host" "✗.*extensions.*BAExt.appex: version 9.9.9" "$D"

# --- a model folder in the bundle (every release to 0.49.0 shipped one) -------
# Made before signing: added afterwards it also reddens the code-signature row.
# A non-executable model.bin leaves the nested app-sandbox row alone.
D=$WORK/m1; mkdir -p "$D"; A=$(build_app "$D")
mkdir -p "$A/Contents/Resources/models/small.en"; printf 'weights\n' > "$A/Contents/Resources/models/small.en/model.bin"
sign_app "$A" "$ENTS"
reject_case "bundled model folder" "✗.*bundled model.*Contents/Resources/models present" "$D"

# --- a plain BLAS name imported from Accelerate (App Review rejected 7297 for 43) -
# A dylib calling cblas_sgemm without ACCELERATE_NEW_LAPACK imports the plain name.
D=$WORK/a1; mkdir -p "$D"; A=$(build_app "$D")
printf '#include <Accelerate/Accelerate.h>\nvoid f(float*a){cblas_sgemm(CblasRowMajor,CblasNoTrans,CblasNoTrans,1,1,1,1,a,1,a,1,0,a,1);}\n' > "$WORK/blas.c"
cc -Wno-deprecated-declarations -dynamiclib -framework Accelerate -o "$A/Contents/Resources/bristlenose-sidecar/libblas_fixture.dylib" "$WORK/blas.c" 2>/dev/null
sign_app "$A" "$ENTS"
reject_case "plain BLAS import from Accelerate" "✗.*Accelerate imports.*_cblas_sgemm" "$D"

# --- the same name linked through libBLAS (-lblas, the Fortran-build fallback) --
# nm labels it "(from libBLAS)", which a match on "(from Accelerate)" let through.
D=$WORK/a2; mkdir -p "$D"; A=$(build_app "$D")
printf 'extern void dgemm_(void);\nvoid f(void){dgemm_();}\n' > "$WORK/lblas.c"
cc -dynamiclib -lblas -o "$A/Contents/Resources/bristlenose-sidecar/liblblas_fixture.dylib" "$WORK/lblas.c" 2>/dev/null
sign_app "$A" "$ENTS"
reject_case "plain BLAS import through libBLAS" "✗.*Accelerate imports.*_dgemm_" "$D"

# --- a JIT import (the sidecar lost its JIT entitlements on 1 Dec 2026) --------
D=$WORK/a3; mkdir -p "$D"; A=$(build_app "$D")
printf '#include <pthread.h>\nvoid f(void){pthread_jit_write_protect_np(0);}\n' > "$WORK/jit.c"
cc -dynamiclib -o "$A/Contents/Resources/bristlenose-sidecar/libjit_fixture.dylib" "$WORK/jit.c" 2>/dev/null
sign_app "$A" "$ENTS"
reject_case "JIT import" "✗.*Accelerate imports.*_pthread_jit_write_protect_np" "$D"

# --- nm cannot read the binaries: "could not run", never clean ----------------
# A broken toolchain used to pass the rejected 7297 archive. BN_NM points the
# check at a stub that fails the way nm does with a missing Xcode.
D=$WORK/a4; mkdir -p "$D"; A=$(build_app "$D"); sign_app "$A" "$ENTS"
printf '#!/bin/sh\necho "xcrun: error: invalid active developer path" >&2\nexit 1\n' > "$WORK/nm-broken"
chmod +x "$WORK/nm-broken"
export BN_NM="$WORK/nm-broken"
reject_case "nm fails → scan could not run" "✗.*Accelerate imports.*could not run" "$D"
unset BN_NM

# --- a migration edited after it shipped (R2, R14) ---------------------------
D=$WORK/a5; mkdir -p "$D"; A=$(build_app "$D")
printf '# edited after release\n' >> "$A/Contents/Resources/bristlenose-sidecar/_internal/bristlenose/server/alembic/versions/029_tag_overview_state.py"
sign_app "$A" "$ENTS"
reject_case "edited migration" "✗.*migrations frozen" "$D"

# --- positive controls: the intact fixture passes every row above ------------
# Without these, a row that always fails passes its negative case. The output is
# captured once and read with a herestring, not a pipe: under pipefail `grep -q`
# SIGPIPEs the gate, the pipeline reads false, and a pass is reported unchecked.
D=$WORK/c0; mkdir -p "$D"; A=$(build_app "$D"); sign_app "$A" "$ENTS"
if make_pkg "$A" "$D/t.pkg"; then
    INTACT_OUT=$("$GATE" "$D/t.pkg" 2>&1)
else
    INTACT_OUT=""; fail "intact fixture — pkgbuild failed, positive controls cannot pass"
fi
expect_row_passes "privacy manifests present → row passes" "✓.*privacy manifests"
expect_row_passes "export compliance present → row passes" "✓.*export compliance"
expect_row_passes "version + build agree with tree → row passes" "✓.*version.*agrees with tree"
expect_row_passes "bundle identifier right → row passes" "✓.*bundle identifier"
expect_row_passes "nested executables sandboxed → row passes" "✓.*nested app-sandbox"
expect_row_passes "hardened runtime on → row passes" "✓.*hardened runtime"
expect_row_passes "cloud sign-in IDs present → row passes" "✓.*Teams + Meet + Zoom client IDs baked"
expect_row_passes "no print entitlement → row passes" "✓.*host print.*absent"
expect_row_passes "no extension in today's build → row passes" "✓.*extensions.*none in this build"
expect_row_passes "no extension → BA adapter row passes" "✓.*BA adapter.*no extension"
expect_row_passes "no models folder → row passes" "✓.*bundled model.*no Resources/models"
expect_row_passes "no plain Accelerate import → row passes" "✓.*Accelerate imports.*no plain Accelerate import and no JIT"
expect_row_passes "every migration frozen → row passes" "✓.*migrations frozen"

# --- 9. usage: not a pkg ------------------------------------------------------
if "$GATE" "$WORK/nope.pkg" >/dev/null 2>&1; then
    fail "missing file — gate accepted a nonexistent path"
else
    [ $? -eq 2 ] && pass "missing file → exit 2 (usage)" || pass "missing file rejected"
fi

printf '\n  %d passed · %d failed · %d skipped\n\n' "$PASS" "$FAIL" "$SKIP"
[ "$FAIL" -eq 0 ] || exit 1
