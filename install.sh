#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
#
# Install Deckhand on Kali or Debian. Made for the ClockworkPi uConsole; any Linux desktop on X11 should do.
#   sudo ./install.sh              install, or update after a git pull (into /opt/deckhand)
#   sudo ./install.sh --yes        the same, without apt's question
#   sudo ./install.sh --no-apt     skip apt: you provide pygame and the fonts yourself
#   sudo ./install.sh --uninstall  remove it (each user's settings stay in ~/.config/deckhand)
#   sudo ./install.sh --power-helper USER   also let USER set brightness and CPU speed from Deckhand (a root
#                                  helper that accepts only those values, and a sudo rule for that one file)
# Nothing starts at login: open Deckhand from the menu when you want it. An update keeps a power helper that is
# there (its file is refreshed; its sudo rule stays as it is).
set -euo pipefail
export PYGAME_HIDE_SUPPORT_PROMPT=1

PREFIX=${PREFIX:-/opt/deckhand}
BINDIR=${BINDIR:-/usr/local/bin}
APPDIR=${APPDIR:-/usr/local/share/applications}
SBIN=${SBIN:-/usr/local/sbin}
SUDOERS_D=${SUDOERS_D:-/etc/sudoers.d}
HERE=$(cd "$(dirname "$0")" && pwd)
APT=1; YES=""; UNINSTALL=0; POWER_USER=""
while [ $# -gt 0 ]; do
    case "$1" in
        --no-apt) APT=0 ;;
        --yes|-y) YES=-y ;;
        --uninstall) UNINSTALL=1 ;;
        --power-helper) POWER_USER=${2:-}; shift
            id -u "$POWER_USER" >/dev/null 2>&1 || { echo "--power-helper needs a user name" >&2; exit 2; } ;;
        -h|--help) sed -n '5,13p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
    esac
    shift
done
[ "$(id -u)" = 0 ] || { echo "Run it with sudo." >&2; exit 1; }

if [ "$UNINSTALL" = 1 ]; then
    rm -rf "$PREFIX" "$BINDIR/deckhand" "$APPDIR/deckhand.desktop" "$SBIN/deckhand-power" "$SUDOERS_D/deckhand-power"
    echo "Deckhand is removed. Each user's settings stay in ~/.config/deckhand."
    exit 0
fi

python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || { echo "Deckhand needs Python 3.9 or newer." >&2; exit 1; }

if [ "$APT" = 1 ]; then
    echo "== Packages from apt"
    apt-get install --no-install-recommends $YES python3-venv python3-pygame fonts-dejavu-core
fi

echo "== Deckhand into $PREFIX"
install -d -m 755 "$PREFIX" "$PREFIX/app" "$PREFIX/bin"
for f in addons apps engine feeds gps kalicat keys library look presets screens store sysinfo ui; do
    install -m 644 "$HERE/app/$f.py" "$PREFIX/app/"
done
install -m 755 "$HERE/app/deckhand.py" "$PREFIX/app/"
install -m 644 "$HERE/requirements.txt" "$PREFIX/requirements.txt"

echo "== Python environment"
[ -x "$PREFIX/venv/bin/python" ] || python3 -m venv --system-site-packages "$PREFIX/venv"
PIP=("$PREFIX/venv/bin/python" -m pip install -q --disable-pip-version-check --no-input --root-user-action=ignore)
"${PIP[@]}" -r "$PREFIX/requirements.txt"
"$PREFIX/venv/bin/python" -c "import pygame" 2>/dev/null || { echo "pygame is not on the system: adding it to the venv"; "${PIP[@]}" "pygame>=2.5"; }
"$PREFIX/venv/bin/python" -c "import pygame, Xlib; print('everything Deckhand needs loads (pygame %s)' % pygame.version.ver)"

echo "== Launcher and menu entry"
sed "s|@PREFIX@|$PREFIX|g" "$HERE/packaging/deckhand" > "$PREFIX/bin/deckhand"
chmod 755 "$PREFIX/bin/deckhand"
install -d -m 755 "$BINDIR"
ln -sfn "$PREFIX/bin/deckhand" "$BINDIR/deckhand"
"$PREFIX/venv/bin/python" "$PREFIX/app/deckhand.py" --write-icon "$PREFIX/deckhand.png"
install -d -m 755 "$APPDIR"
sed -e "s|@PREFIX@|$PREFIX|g" -e "s|@BINDIR@|$BINDIR|g" "$HERE/packaging/deckhand.desktop" > "$APPDIR/deckhand.desktop"
chmod 644 "$APPDIR/deckhand.desktop" "$PREFIX/deckhand.png"
if command -v update-desktop-database >/dev/null; then update-desktop-database "$APPDIR" 2>/dev/null || true; fi

if [ -n "$POWER_USER" ]; then
    echo "== Power helper for $POWER_USER (brightness and CPU speed only)"
    install -d -m 755 "$SBIN"
    install -o root -g root -m 755 "$HERE/packaging/deckhand-power" "$SBIN/deckhand-power"
    TMPS=$(mktemp)
    sed "s|@USER@|$POWER_USER|" "$HERE/packaging/deckhand-power.sudoers" > "$TMPS"
    if visudo -cqf "$TMPS"; then install -o root -g root -m 440 "$TMPS" "$SUDOERS_D/deckhand-power"
    else echo "the sudo rule did not check out: not installed" >&2; fi
    rm -f "$TMPS"
elif [ -e "$SBIN/deckhand-power" ]; then
    echo "== Power helper: refreshed (its sudo rule stays as it is)"
    install -o root -g root -m 755 "$HERE/packaging/deckhand-power" "$SBIN/deckhand-power"
fi

echo
echo "$("$BINDIR/deckhand" --version) is installed. Open it from the menu (Accessories > Deckhand) or run: deckhand"
echo "Its apps row follows your Xfce menu's Favorites; Settings are in ~/.config/deckhand/settings.json."
for t in nmcli wpctl playerctl kiwix-serve; do
    command -v "$t" >/dev/null || echo "Optional: $t is not installed (Deckhand shows less without it; see the README)."
done
