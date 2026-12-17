#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Openseason was Deckhand: a user's files move over once, and the installer takes Deckhand's place. Run as root (the
# installer needs it); everything happens under a temporary folder, with --no-apt.
#   sudo tests/migrate_check.sh
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY=${PYTHON:-$ROOT/venv/bin/python}
T=$(mktemp -d); bad=0
want() { if eval "$2"; then echo "ok: $1"; else echo "FAIL: $1"; bad=1; fi; }
export HOME=$T/home SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1
unset XDG_CONFIG_HOME XDG_STATE_HOME XDG_DATA_HOME
mkdir -p "$HOME/.config/deckhand" "$HOME/.local/state/deckhand"
echo '{"clock24": true, "apps": ["terminal"]}' > "$HOME/.config/deckhand/settings.json"
echo '{"pace": {"primary": "kept"}}' > "$HOME/.config/deckhand/comms.json"
echo "2026-01-01 00:00:00 start: Deckhand 0.4.0" > "$HOME/.local/state/deckhand/deckhand.log"
mkdir -p "$HOME/.local/share/deckhand/library"; echo book > "$HOME/.local/share/deckhand/library/guide.zim"
"$PY" -c "import sys; sys.path.insert(0, '$ROOT/app'); import store; p = store.Paths(); print(p.config)" >/dev/null
want "the settings and the comms plan moved" "grep -q clock24 '$HOME/.config/openseason/settings.json' && grep -q kept '$HOME/.config/openseason/comms.json'"
want "the log moved under its new name" "grep -q 'Deckhand 0.4.0' '$HOME/.local/state/openseason/openseason.log'"
want "the library's books moved" "[ -f '$HOME/.local/share/openseason/library/guide.zim' ] && [ ! -e '$HOME/.local/share/deckhand' ]"
want "the old folders are gone" "[ ! -e '$HOME/.config/deckhand' ] && [ ! -e '$HOME/.local/state/deckhand' ]"
want "the folders are this user's alone" "[ \"\$(stat -c %a '$HOME/.config/openseason')\" = 700 ]"
mkdir -p "$HOME/.config/deckhand"; echo '{"clock24": false}' > "$HOME/.config/deckhand/settings.json"
"$PY" -c "import sys; sys.path.insert(0, '$ROOT/app'); import store; store.Paths()" >/dev/null
want "a second, later Deckhand folder never overwrites Openseason's" "grep -q 'clock24\": true' '$HOME/.config/openseason/settings.json'"

if [ "$(id -u)" = 0 ]; then
    P=$T/sys; mkdir -p "$P/opt/deckhand/app" "$P/bin" "$P/apps" "$P/sbin" "$P/sudoers"
    echo "old" > "$P/opt/deckhand/app/deckhand.py"; ln -s "$P/opt/deckhand/bin/deckhand" "$P/bin/deckhand"
    echo "[Desktop Entry]" > "$P/apps/deckhand.desktop"; echo "#!/bin/sh" > "$P/sbin/deckhand-power"
    U=$(id -un); printf '# Deckhand\n%s ALL=(root) NOPASSWD: %s/sbin/deckhand-power\n' "$U" "$P" > "$P/sudoers/deckhand-power"
    PREFIX=$P/opt/openseason OLD_PREFIX=$P/opt/deckhand BINDIR=$P/bin APPDIR=$P/apps SBIN=$P/sbin SUDOERS_D=$P/sudoers \
        "$ROOT/install.sh" --no-apt > "$T/install.out" 2>&1
    want "the installer finished" "grep -q 'is installed' '$T/install.out'"
    want "Openseason is in place and answers" "'$P/bin/openseason' --version 2>/dev/null | grep -q '^Openseason '"
    want "Deckhand's folder, menu entry and helper are gone" "[ ! -e '$P/opt/deckhand' ] && [ ! -e '$P/apps/deckhand.desktop' ] && [ ! -e '$P/sbin/deckhand-power' ] && [ ! -e '$P/sudoers/deckhand-power' ]"
    want "the old command opens Openseason" "[ ! -L '$P/bin/deckhand' ] && '$P/bin/deckhand' --version 2>/dev/null | grep -q '^Openseason '"
    want "the power helper came along for the same user" "[ -x '$P/sbin/openseason-power' ] && grep -q \"^$U \" '$P/sudoers/openseason-power'"
    PREFIX=$P/opt/openseason OLD_PREFIX=$P/opt/deckhand BINDIR=$P/bin APPDIR=$P/apps SBIN=$P/sbin SUDOERS_D=$P/sudoers \
        "$ROOT/install.sh" --uninstall > /dev/null 2>&1
    want "uninstall removes both names" "[ -z \"\$(find '$P/bin' '$P/apps' '$P/sbin' '$P/sudoers' '$P/opt' -mindepth 1)\" ]"
    [ $bad = 0 ] || tail -15 "$T/install.out"
else
    echo "(not root: the installer half is skipped)"
fi
rm -rf "$T"
[ $bad = 0 ] && echo "ALL PASS"
exit $bad
