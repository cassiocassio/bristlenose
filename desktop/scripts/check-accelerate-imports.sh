#!/bin/bash
# Fail if any Mach-O in an .app imports a plain Accelerate name, or anything JIT.
#
# WHY: App Review's automated scan rejected build 7297 (0.49.0, 1 Dec 2026) under
# guideline 2.5.1 for non-public API use: scipy's cython_blas, cython_lapack and
# _superlu imported 43 BLAS/LAPACK symbols from Accelerate by their plain names
# (`_dgemm_`, `_cblas_sgemm`, …). Accelerate's public interface for those is the
# `$NEWLAPACK` set, whose names carry a `$`; the plain ones are what the scan
# flags. scipy left the sidecar in bf997b4e7, and the only thing that kept it out
# was the spec's `excludes`. This is the check that a dependency cannot bring it
# back quietly.
#
# Allowed: MLX's three BNNS names, which are public API with plain names (7324
# shipped them; the scan did not object).
#
# Also checked, from the same nm pass (review, 1 Dec 2026):
#   - the libraries inside Accelerate. A library linked with `-lblas` / `-llapack`
#     records "(from libBLAS)" / "(from libLAPACK)", not "(from Accelerate)", and is
#     the same non-public use. `-lblas` is the usual fallback for a Fortran build.
#   - JIT. The sidecar lost allow-jit and allow-unsigned-executable-memory on 1 Dec
#     2026 when numba left. A dependency that imports pthread_jit_write_* or bundles
#     libllvmlite would be killed at first use on a user's Mac, not at build time.
#
# nm reads every architecture (`-arch all`): a universal binary's other slice is
# what a reviewer's scan reads too. A file nm cannot read is "could not check"
# (exit 2), never clean: with a broken toolchain the rejected 7297 archive passed.
#
# Usage: check-accelerate-imports.sh <path/to/Bristlenose.app>
# Exit 0 clean, 1 on an offending import, 2 when the scan could not run (usage, no
# Mach-O found, nm failed on a file). Prints one line per offending name with the
# file that imports it.
set -u

APP="${1:-}"
[ -n "$APP" ] && [ -d "$APP" ] || { echo "usage: $(basename "$0") <path-to-.app>" >&2; exit 2; }
APP="${APP%/}"

ALLOWED='^_BNNSFilterApplyTwoInput$|^_BNNSFilterCreateLayerBroadcastMatMul$|^_BNNSFilterDestroy$'
ACCEL_LIBS='Accelerate|vecLib|libBLAS|libLAPACK'
JIT_NAMES='^_pthread_jit_write_(protect_np|with_callback_np)$'
NM="${BN_NM:-nm}"   # the harness points this at a failing stub

scanned=0
hits=$(mktemp "${TMPDIR:-/tmp}/bn-accelerate.XXXXXX")
syms=$(mktemp "${TMPDIR:-/tmp}/bn-accelerate-nm.XXXXXX")
trap 'rm -f "$hits" "$syms"' EXIT

# find -print0 + read, never xargs -I: bundle paths overflow its 255-byte limit.
while IFS= read -r -d '' f; do
    file -b "$f" | grep -q 'Mach-O' || continue
    scanned=$((scanned + 1))
    rel="${f#"$APP"/}"
    case "$(basename "$f")" in
        libllvmlite*) printf '%s\t%s\n' "libllvmlite (a JIT compiler; the sidecar has no JIT entitlement)" "$rel" >>"$hits" ;;
    esac
    if ! "$NM" -m -arch all "$f" >"$syms" 2>&1; then
        echo "nm could not read $rel, nothing was checked: $(head -1 "$syms")"
        exit 2
    fi
    grep -E "\(undefined\).*\(from ($ACCEL_LIBS)\)" "$syms" \
        | grep -v '\$' \
        | sed -E 's/.*external ([^ ]+) \(from [^)]*\).*/\1/' \
        | grep -Ev "$ALLOWED" \
        | while IFS= read -r name; do printf '%s\t%s\n' "$name" "$rel"; done >>"$hits"
    grep '(undefined)' "$syms" \
        | sed -nE 's/.*external ([^ ]+) \(from [^)]*\).*/\1/p' \
        | grep -E "$JIT_NAMES" \
        | while IFS= read -r name; do printf '%s\t%s\n' "$name (JIT; the sidecar has no JIT entitlement)" "$rel"; done >>"$hits"
done < <(find "$APP" -type f \( -name '*.so' -o -name '*.dylib' -o -perm -u+x \) -print0)

[ "$scanned" -gt 0 ] || { echo "no Mach-O files found under $APP, nothing was checked"; exit 2; }

names=$(cut -f1 "$hits" | sort -u | grep -c . || true)
if [ "$names" -gt 0 ]; then
    echo "$names forbidden import(s) in $scanned Mach-O files (plain Accelerate names, or JIT):"
    sort -u "$hits" | sed 's/^/  /'
    exit 1
fi
echo "$scanned Mach-O files, no plain Accelerate import and no JIT (MLX's BNNS names allowed)"
exit 0
