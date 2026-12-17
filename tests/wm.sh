#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Openseason full screen under a real window manager (xfwm4, as on the uConsole) on a virtual 16-bit screen:
# B hides it, it stops drawing while hidden, and a second start brings it back to the front.
#   tests/wm.sh        needs Xvfb and xfwm4 (apt install xvfb xfwm4)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY=${PYTHON:-$ROOT/venv/bin/python}
TMP=$(mktemp -d); export HOME=$TMP/home; mkdir -p "$HOME"; export DISPLAY=:95
unset XDG_CONFIG_HOME XDG_STATE_HOME XDG_DATA_HOME XDG_RUNTIME_DIR
Xvfb :95 -screen 0 1280x720x${DEPTH:-16} -nolisten tcp >/dev/null 2>&1 & XV=$!
sleep 1
(command -v dbus-run-session >/dev/null && dbus-run-session -- xfwm4 --compositor=off || xfwm4 --compositor=off) >/dev/null 2>&1 & WM=$!
sleep 3
OPENSEASON_DEBUG=1 OPENSEASON_GPSD=127.0.0.1:1 "$PY" "$ROOT/app/openseason.py" --demo > "$TMP/out" 2>&1 & APP=$!
sleep 6
X() { "$PY" "$ROOT/tests/xcheck.py" "$@"; }
cpu() { awk '{print $14 + $15}' "/proc/$APP/stat"; }
echo "== shown (want normal, fullscreen, active)"; X state
C0=$(cpu); sleep 10; C1=$(cpu); echo "CPU while shown: $((C1 - C0)) ticks in 10 s"
X key Cancel; sleep 2
echo "== after B (want hidden)"; X state
C0=$(cpu); sleep 10; C1=$(cpu); echo "CPU while hidden: $((C1 - C0)) ticks in 10 s (want about 0)"
echo "== second start: $("$PY" "$ROOT/app/openseason.py" 2>&1)"; sleep 3
echo "== after the second start (want normal, active)"; X state
kill -TERM $APP; sleep 2
echo "app exit: $(wait $APP; echo $?)"
echo "== openseason.log"; cat "$HOME/.local/state/openseason/openseason.log"
kill $WM $XV 2>/dev/null; rm -rf "$TMP"
