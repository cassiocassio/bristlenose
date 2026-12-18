#!/bin/bash
# Give a branch worktree its own copies of main's trial studies, so nothing the branch
# does (a migration, a fresh analysis, a deleted bristlenose-output) reaches a study main,
# a release or another branch reads. docs/design-branch-studies.md has the why.
#
#   scripts/branch-studies.sh make    <branch> <worktree>   clone main's trial-runs for it
#   scripts/branch-studies.sh convert <branch> <worktree>   swap shared links for clones
#   scripts/branch-studies.sh remove  <branch>              move the clones to the Trash
#   scripts/branch-studies.sh where   <branch>              print the clones' folder
#
# The copies are APFS clones (cp -c): they share the recordings' blocks with main's, so
# they cost nothing until the branch writes, and each side changes alone. They live in
# ~/bn-branch-studies/<branch>-<hash>/, OUTSIDE ~/Code, because the code backup mirrors
# ~/Code to iCloud Drive file by file and would store every clone in full (about 43 GB a
# branch, on a disk with 20 GB free, 18 Dec 2026). The worktree's trial-runs entries are
# symlinks to the clones, so a study's usual path still works and the backup sees links.
#
# An entry is skipped, and named, when it is on another volume (a clone works only within
# one), when a database in it is open, when it is itself a link, or when a link inside it
# leads to a folder outside it (a clone keeps links as links, so it would reach the
# original). On a filesystem that can't clone, cp -c copies in full: this Mac's volumes are
# APFS, and the free space is printed before and after. Overrides for tests:
# BN_BRANCH_STUDIES_ROOT, BN_MAIN_TRIAL_RUNS, BN_TRASH_DIR (move there, not to the Trash).
set -u
export PATH="/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:$PATH"

HERE="$(cd "$(dirname "$0")/.." && pwd)"
STUDIES_ROOT="${BN_BRANCH_STUDIES_ROOT:-$HOME/bn-branch-studies}"
# Main's checkout is the first worktree git lists, wherever this script is run from.
MAIN_CHECKOUT="$(git -C "$HERE" worktree list --porcelain 2>/dev/null | /usr/bin/sed -n '1s/^worktree //p')"
MAIN_TRIAL="${BN_MAIN_TRIAL_RUNS:-${MAIN_CHECKOUT:-$HERE}/trial-runs}"
# The mark bristlenose's upgrade check reads (db.BRANCH_COPY_MARKER). It holds the path of
# the folder it sits in, and counts only there, so a copy of a clone made elsewhere is a
# real study again.
MARKER=".bristlenose-branch-copy"

die() { echo "branch-studies: $*" >&2; exit 1; }
usage() { sed -n '6,9p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }

slug_of() {  # a folder name for a branch: claude/foo -> claude-foo-<6 hex of the name>
    # The hash keeps claude/foo, claude-foo and Claude-Foo apart (APFS ignores case), as
    # SidebarScope.slug does for the sidebar.
    local stem hash
    stem="$(printf '%s' "$1" | /usr/bin/tr 'A-Z' 'a-z' \
        | /usr/bin/sed -E 's#[^a-z0-9]+#-#g; s#^-+##; s#-+$##' | /usr/bin/cut -c1-40)"
    stem="${stem%-}"
    hash="$(printf '%s' "$1" | /usr/bin/shasum -a 256 | /usr/bin/cut -c1-6)"
    printf '%s-%s' "${stem:-branch}" "$hash"
}

free_space() { /bin/df -h "$1" 2>/dev/null | /usr/bin/awk 'NR==2 {print $4}'; }

held() {  # held <src>: 0 when some process has a database inside it open
    local src="$1" db found=1 dbs=()
    while IFS= read -r -d '' db; do dbs+=("$db"); done \
        < <(/usr/bin/find "$src" -path '*/.bristlenose/bristlenose.db*' -type f -print0 2>/dev/null)
    [ "${#dbs[@]}" -gt 0 ] || return 1
    /usr/sbin/lsof "${dbs[@]}" 2>/dev/null | /usr/bin/tail -n +2 | /usr/bin/grep -q . && found=0
    return "$found"
}

reaches_out() {  # reaches_out <src>: prints, and returns 0 for, a link a clone would follow out
    # A link inside a study is cloned as a link. One that stays inside the study lands
    # inside the clone. A file link that leads out (a recording in ~/Documents) is only
    # read. A folder link that leads out, or any link into main's studies or into an
    # output folder, would let the branch write somewhere else after all. Fails closed.
    local src="$1" real_src real_main link target
    real_src="$(/bin/realpath "$src")" || { echo "(could not resolve $src)"; return 0; }
    real_main="$(/bin/realpath "$MAIN_TRIAL")" || { echo "(could not resolve $MAIN_TRIAL)"; return 0; }
    while IFS= read -r -d '' link; do
        target="$(/bin/realpath "$link" 2>/dev/null)" || continue   # dangling: reaches nothing
        case "$target/" in "$real_src"/*) continue ;; esac
        if [ -d "$target" ]; then echo "${link#"$src"/}"; return 0; fi
        case "$target/" in "$real_main"/*|*/bristlenose-output/*|*/.bristlenose/*)
            echo "${link#"$src"/}"; return 0 ;; esac
    done < <(/usr/bin/find "$src" -type l -print0)
    return 1
}

write_readme() {
    local dir="$1" branch="$2"
    [ -f "$dir/README.md" ] && return 0
    /bin/cat > "$dir/README.md" <<EOF
# Studies for the $branch branch

APFS clones of main's trial-runs, made by scripts/branch-studies.sh for the $branch
worktree (its trial-runs entries link here). They share disk blocks with main's studies,
so they cost only what the branch has written since.

Disposable: /close-branch moves this folder to the Trash after showing what is in it.
Deleting it by hand is fine; main's studies are not affected. It lives outside ~/Code so
the code backup doesn't store every clone in full. Why: docs/design-branch-studies.md.
EOF
}

mark_clone() {  # mark_clone <partial> <final>: a mark in the entry, every output folder and its parent
    local partial="$1" final="$2" bn tree folder
    if [ -d "$partial" ] && [ ! -L "$partial" ]; then
        printf '%s\n' "$final" > "$partial/$MARKER" || return 1
    fi
    while IFS= read -r -d '' bn; do
        tree="${bn%/.bristlenose}"
        for folder in "$tree" "${tree%/*}"; do
            case "$folder/" in "$partial"/*) ;; *) continue ;; esac
            [ -L "$folder" ] && continue
            printf '%s\n' "$final${folder#"$partial"}" > "$folder/$MARKER" || return 1
        done
    done < <(/usr/bin/find "$partial" -type d -name .bristlenose -print0 2>/dev/null)
}

clone_entry() {  # clone_entry <src> <dest> -> 0 cloned, 1 skipped (said why)
    local src="$1" dest="$2" name escape err
    name="${src##*/}"
    if [ -L "$src" ]; then
        echo "  skipped $name: it is a link, and a clone of a link reaches the original"
        return 1
    fi
    if [ "$(/usr/bin/stat -f %d "$src")" != "$(/usr/bin/stat -f %d "${dest%/*}")" ]; then
        echo "  skipped $name: on another drive, and a plain copy would take real space"
        return 1
    fi
    if held "$src"; then
        echo "  skipped $name: a database in it is open (quit Bristlenose and stop any serve, then run again)"
        return 1
    fi
    if escape="$(reaches_out "$src")"; then
        echo "  skipped $name: its link $escape leads outside it, so the branch could write there"
        return 1
    fi
    /bin/rm -rf "$dest.partial" || { echo "  skipped $name: could not clear $dest.partial"; return 1; }
    if ! err="$(/bin/cp -c -R -p "$src" "$dest.partial" 2>&1)"; then
        /bin/rm -rf "$dest.partial"
        echo "  skipped $name: the clone failed (${err##*$'\n'})"
        return 1
    fi
    if ! mark_clone "$dest.partial" "$dest"; then
        /bin/rm -rf "$dest.partial"; echo "  skipped $name: could not mark the clone"; return 1
    fi
    /bin/mv "$dest.partial" "$dest" || { echo "  skipped $name: could not move the clone into place"; return 1; }
}

link_studies() {  # link_studies <mode> <branch> <worktree>
    local mode="$1" branch="$2" wt="$3" dir trial made=0 kept=0 skipped=0 src name dst
    [ -n "$branch" ] && [ -n "$wt" ] || usage
    [ -d "$wt" ] || die "no worktree at $wt"
    [ -d "$MAIN_TRIAL" ] || die "no trial-runs at $MAIN_TRIAL"
    [ "$(cd "$wt" && pwd -P)" != "$(cd "$MAIN_TRIAL/.." && pwd -P)" ] \
        || die "that is main's own checkout; branch studies are for a branch worktree"
    dir="$STUDIES_ROOT/$(slug_of "$branch")"
    trial="$wt/trial-runs"
    /bin/mkdir -p "$dir" "$trial" || die "could not make $dir or $trial"
    [ "$(cd "$trial" && pwd -P)" != "$(cd "$MAIN_TRIAL" && pwd -P)" ] \
        || die "$trial is main's trial-runs itself (a link to it?): make it a real folder first"
    write_readme "$dir" "$branch"
    echo "branch studies for $branch: $dir (free before: $(free_space "$dir"))"
    for src in "$MAIN_TRIAL"/*; do
        [ -e "$src" ] || [ -L "$src" ] || continue
        name="${src##*/}"
        dst="$trial/$name"
        if [ -L "$dst" ]; then
            if [ "$(/usr/bin/readlink "$dst")" = "$dir/$name" ] && [ -e "$dir/$name" ]; then
                kept=$((kept+1)); continue          # already this branch's clone
            fi
            if [ "$mode" = make ]; then
                echo "  left $name as it was, a link to $(/usr/bin/readlink "$dst") (run 'convert' to give the branch its own)"
                skipped=$((skipped+1)); continue
            fi
        elif [ -e "$dst" ]; then
            kept=$((kept+1)); continue              # a real folder: tracked, or the branch's own
        fi
        if [ ! -e "$dir/$name" ]; then
            clone_entry "$src" "$dir/$name" || { skipped=$((skipped+1)); continue; }
        fi
        # Make the new link beside the old, then swap: a failure leaves the old one.
        /bin/rm -f "$dst.bn-new"
        if ! { /bin/ln -s "$dir/$name" "$dst.bn-new" && /bin/mv -h -f "$dst.bn-new" "$dst"; }; then
            /bin/rm -f "$dst.bn-new"; echo "  could not link $name"; skipped=$((skipped+1)); continue
        fi
        made=$((made+1))
    done
    # A link to a study main has since deleted reaches nothing today, and would reach main's
    # again if main ever re-made that name. Removing a dead link loses nothing.
    local dead=0 shared=0 target
    for dst in "$trial"/*; do
        [ -L "$dst" ] || continue
        target="$(/usr/bin/readlink "$dst")"
        case "$target" in "$MAIN_TRIAL"/*) ;; *) continue ;; esac
        if [ -e "$dst" ]; then
            shared=$((shared+1))
        elif /bin/rm "$dst"; then
            dead=$((dead+1))
        else
            echo "  could not remove the dead link ${dst##*/}"; skipped=$((skipped+1))
        fi
    done
    [ "$dead" -eq 0 ] || echo "  removed $dead dead links to studies main no longer has"
    [ "$shared" -eq 0 ] || echo "  $shared still shared with main: the ones skipped above"
    echo "branch studies: $made cloned and linked, $kept already in place, $skipped skipped (free after: $(free_space "$dir"))"
    [ "$skipped" -eq 0 ]
}

remove_studies() {
    local branch="$1" dir
    [ -n "$branch" ] || usage
    dir="$STUDIES_ROOT/$(slug_of "$branch")"
    [ -d "$dir" ] || { echo "branch studies: none for $branch"; return 0; }
    if [ -n "${BN_TRASH_DIR:-}" ]; then
        /bin/mkdir -p "$BN_TRASH_DIR" && /bin/mv "$dir" "$BN_TRASH_DIR/" || die "could not move $dir"
    else
        # The path goes in as an argument, never into the script's text.
        /usr/bin/osascript -e 'on run argv' \
            -e 'tell application "Finder" to delete (POSIX file (item 1 of argv) as alias)' \
            -e 'end run' "$dir" >/dev/null || die "the Finder could not move $dir to the Trash"
    fi
    echo "branch studies: moved $dir to the Trash"
}

case "${1:-}" in
    make|convert) link_studies "$1" "${2:-}" "${3:-}" ;;
    remove) remove_studies "${2:-}" ;;
    where) [ -n "${2:-}" ] || usage; echo "$STUDIES_ROOT/$(slug_of "$2")" ;;
    *) usage ;;
esac
