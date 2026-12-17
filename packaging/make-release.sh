#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
#
# Build a release of an app for Openseason's add-ons: OUT/<id>-<version>.tar.gz (one top folder, <id>-<version>/,
# with install.sh in it) and OUT/SHA256SUMS. Works for Openseason, Orbiter and Starfix, whose installers all take
# PREFIX, BINDIR and APPDIR. Nothing is published: the gh command to publish it is printed, to run by hand.
#   packaging/make-release.sh [TREE] [OUT]    TREE: an app's folder (default: this one); OUT: default TREE/dist
#   ALLOW_DIRTY=1                             build a git tree that has uncommitted changes (a test build)
# The id is the folder install.sh puts the app in (/opt/<id>); the version is VERSION in app/<id>.py.
# A git tree gives exactly its committed files (git archive); any other folder, everything but caches, venvs,
# screenshots and builds.
set -euo pipefail
TREE=$(cd "${1:-$(dirname "$0")/..}" && pwd)
OUT=${2:-$TREE/dist}
[ -f "$TREE/install.sh" ] || { echo "no install.sh in $TREE" >&2; exit 1; }
# shellcheck disable=SC2016  # the pattern is install.sh's own text, ${...} and all
id=$(sed -n 's|^PREFIX=\${PREFIX:-/opt/\([a-z0-9-]*\)}$|\1|p' "$TREE/install.sh")
[ -n "$id" ] || { echo "install.sh does not say PREFIX=\${PREFIX:-/opt/<id>}" >&2; exit 1; }
ver=$(sed -n 's/^VERSION = "\([0-9][0-9.]*\)"$/\1/p' "$TREE/app/$id.py")
[ -n "$ver" ] || { echo "app/$id.py has no VERSION = \"x.y.z\"" >&2; exit 1; }
name=$id-$ver
mkdir -p "$OUT"
rm -f "$OUT/$name.tar.gz" "$OUT/SHA256SUMS"

if git -C "$TREE" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    if [ -n "$(git -C "$TREE" status --porcelain)" ] && [ "${ALLOW_DIRTY:-0}" != 1 ]; then
        echo "$TREE has uncommitted changes: commit them first (or ALLOW_DIRTY=1 for a test build)" >&2; exit 1
    fi
    git -C "$TREE" archive --format=tar --prefix="$name/" HEAD | gzip -n -9 > "$OUT/$name.tar.gz"
    from="git $(git -C "$TREE" rev-parse --short HEAD)"
else
    mtime=$(stat -c %Y "$TREE/app/$id.py")
    tar --exclude-vcs --exclude=./venv --exclude=./shots --exclude=./dist --exclude=__pycache__ --exclude='*.pyc' \
        --exclude=.pytest_cache --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$mtime" \
        --transform "s|^\\.|$name|" -C "$TREE" -cf - . | gzip -n -9 > "$OUT/$name.tar.gz"
    from="the folder (not a git tree)"
fi

# what an installer needs, and nothing that must not travel
list=$(tar -tzf "$OUT/$name.tar.gz")
grep -qx "$name/install.sh" <<< "$list" || { echo "the archive has no $name/install.sh" >&2; exit 1; }
grep -qx "$name/app/$id.py" <<< "$list" || { echo "the archive has no $name/app/$id.py" >&2; exit 1; }
if grep -E '(^|/)(\.env|.*\.pem|.*\.key|id_rsa.*|secrets?\..*|credentials.*)$' <<< "$list"; then
    echo "the archive holds files like secrets (above): not built" >&2; rm -f "$OUT/$name.tar.gz"; exit 1
fi
bad=$(grep -v "^$name\(/\|$\)" <<< "$list" || true)
[ -z "$bad" ] || { echo "files outside $name/ in the archive" >&2; exit 1; }

(cd "$OUT" && sha256sum "$name.tar.gz" > SHA256SUMS)
echo "built $OUT/$name.tar.gz from $from: $(wc -l <<< "$list") entries, $(stat -c %s "$OUT/$name.tar.gz") bytes"
echo "sha256 $(cut -d' ' -f1 "$OUT/SHA256SUMS")"
echo
echo "Nothing is published. To publish it (only when it is time):"
echo "  gh release create v$ver --repo stephenbuildsstuff/$id --title \"$ver\" --notes-file NOTES.md \\"
echo "     $OUT/$name.tar.gz $OUT/SHA256SUMS"
