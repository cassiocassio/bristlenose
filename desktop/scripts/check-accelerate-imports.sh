#!/bin/bash
# Fail if any Mach-O in an .app imports a plain BLAS/LAPACK name from Accelerate.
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
# Usage: check-accelerate-imports.sh <path/to/Bristlenose.app>
# Exit 0 clean, 1 on an offending import, 2 on a usage error. Prints one line per
# offending name with the file that imports it.
set -u

APP="${1:-}"
[ -n "$APP" ] && [ -d "$APP" ] || { echo "usage: $(basename "$0") <path-to-.app>" >&2; exit 2; }

ALLOWED='^_BNNSFilterApplyTwoInput$|^_BNNSFilterCreateLayerBroadcastMatMul$|^_BNNSFilterDestroy$'

scanned=0
hits=$(mktemp "${TMPDIR:-/tmp}/bn-accelerate.XXXXXX")
trap 'rm -f "$hits"' EXIT

# find -print0 + read, never xargs -I: bundle paths overflow its 255-byte limit.
while IFS= read -r -d '' f; do
    file -b "$f" | grep -q 'Mach-O' || continue
    scanned=$((scanned + 1))
    nm -m "$f" 2>/dev/null \
        | grep '(undefined).*(from Accelerate)' \
        | grep -v '\$' \
        | sed -E 's/.*external ([^ ]+) \(from Accelerate\).*/\1/' \
        | grep -Ev "$ALLOWED" \
        | while IFS= read -r name; do printf '%s\t%s\n' "$name" "${f#"$APP"/}"; done >>"$hits"
done < <(find "$APP" -type f \( -name '*.so' -o -name '*.dylib' -o -perm -u+x \) -print0)

[ "$scanned" -gt 0 ] || { echo "no Mach-O files found under $APP" >&2; exit 2; }

names=$(cut -f1 "$hits" | sort -u | grep -c . || true)
if [ "$names" -gt 0 ]; then
    echo "$names plain BLAS/LAPACK name(s) imported from Accelerate in $scanned Mach-O files:"
    sort -u "$hits" | sed 's/^/  /'
    exit 1
fi
echo "$scanned Mach-O files, no plain BLAS/LAPACK import from Accelerate (MLX's BNNS names allowed)"
exit 0
