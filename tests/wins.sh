#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The OPEN row: real windows under a real window manager, each with a picture of itself on Home, and A switching to
# one. Three stand-in apps are started with the window classes of fixture apps, so each card finds its icon and name.
#   tests/wins.sh                 openbox, no compositor: pictures are taken while Openseason is out of the way
#   COMPOSITE=1 tests/wins.sh     with xcompmgr: pictures are live, with Openseason in front
# Needs Xvfb, openbox, xterm, xdotool (and xcompmgr for COMPOSITE=1).
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY=${PYTHON:-$ROOT/venv/bin/python}
OUT=$ROOT/shots-wins
rm -rf "$OUT"; mkdir -p "$OUT"
TMP=$(mktemp -d)
export HOME=$TMP/home
unset XDG_CONFIG_HOME XDG_STATE_HOME XDG_DATA_HOME XDG_CACHE_HOME OPENSEASON_DEMO OPENSEASON_GPSD
export XDG_RUNTIME_DIR=$TMP/run XDG_DATA_DIRS=$TMP/share:/usr/share LANG=en_US.UTF-8 TZ=${TZ:-America/Denver}
mkdir -p "$HOME/.config/openseason" "$HOME/.local/state/orbiter" "$TMP/sock" "$TMP/bin" "$XDG_RUNTIME_DIR"
chmod 700 "$XDG_RUNTIME_DIR"
"$PY" "$ROOT/tests/make_fixtures.py" "$TMP/share" "$ROOT/tests/fake_app.sh" "$TMP/kali.menu" "$HOME" > "$OUT/fixtures.out" 2>&1
export PATH=$TMP/bin:$PATH OPENSEASON_KALI_MENU=$TMP/kali.menu
cat > "$HOME/.config/openseason/settings.json" <<EOF
{"apps": ["spectral", "orbiter", "starfix", "terminal", "gnuradio", "files", "browser", "editor"],
 "gpsd": "127.0.0.1:2949", "clock24": false, "units": "imperial"}
EOF
printf '{"v": 1, "running": true, "state": "playing", "link": "up", "num": 34, "name": "Night Signal", "artist": "Static Bloom", "title": "Afterglow Protocol", "t": %d}\n' \
  "$(date +%s)" > "$HOME/.local/state/orbiter/now.json"
chmod 600 "$HOME/.local/state/orbiter/now.json"
mkdir -p "$TMP/fake"; printf 'import time\ntime.sleep(900)\n' > "$TMP/fake/orbiter.py"   # Orbiter is open, so its
"$PY" "$TMP/fake/orbiter.py" & ORB=$!                                                   # now.json counts
export DISPLAY=:96
Xvfb :96 -screen 0 1280x720x${DEPTH:-24} -nolisten tcp >/dev/null 2>&1 & XV=$!
sleep 1
openbox >/dev/null 2>&1 & WM=$!
[ "${COMPOSITE:-0}" = 1 ] && { xcompmgr >/dev/null 2>&1 & CM=$!; }
sleep 2
"$PY" "$ROOT/tests/fake_gpsd.py" 2949 >/dev/null 2>&1 & G=$!
"$PY" "$ROOT/tests/fake_spectral_mesh.py" "$TMP/sock" "$OUT/mesh-record.json" >/dev/null 2>&1 & M=$!
"$PY" "$ROOT/tests/fake_hub.py" 18092 "$OUT/hub-record.json" >/dev/null 2>&1 & HB=$!
# Three windows to switch between, with the classes of three fixture apps. They all start AFTER Openseason, so the
# moment the first one appears - when the Open row arrives and the rows below it move - is covered too.
spectral_window() {
  xterm -class Spectral -T Spectral -geometry 90x28+40+40 -bg '#04121a' -fg '#68ffe0' -e \
    bash -c 'while :; do printf "\n  SPECTRAL  104.1 MHz WFM   S9+10dB\n"; for i in $(seq 1 14); do printf "  %s\n" "$(head -c 60 /dev/urandom | tr -dc "#:.|_ " | head -c 56)"; done; sleep 1; done' >/dev/null 2>&1 & A1=$!
}
orbiter_window() {
  xterm -class Orbiter -T Orbiter -geometry 70x20+120+140 -bg '#160a20' -fg '#ba78ff' -e \
    bash -c 'while :; do clear; printf "\n   ORBITER\n\n   Night Signal\n   Static Bloom - Afterglow Protocol\n\n   [|||||||||||.........]  %s\n" "$(date +%M:%S)"; sleep 1; done' >/dev/null 2>&1 & A2=$!
}
starfix_window() {
  xterm -class Starfix -T Starfix -geometry 80x24+200+240 -bg '#0a1408' -fg '#8fe36a' -e top >/dev/null 2>&1 & A3=$!
}
terminal_window() {
  xterm -class Terminal -T Terminal -geometry 76x22+260+300 -bg '#0b0f14' -fg '#cfe8ff' -e \
    bash -c 'while :; do printf "kali@uconsole:~$ "; sleep 1; printf "\n"; done' >/dev/null 2>&1 & A4=$!
}
export OPENSEASON_SPECTRAL_SOCKETS=$TMP/sock OPENSEASON_HUB_PORT=18092 OPENSEASON_SHOT_DIR=$OUT OPENSEASON_DEBUG=1
OPENSEASON_TEXT_SCALE=${SCALE:-1} "$PY" "$ROOT/app/openseason.py" --windowed --demo > "$OUT/app.out" 2>&1 & APP=$!
sleep 7
shot() { kill -USR1 $APP; sleep 1.0; echo "shot: $1"; }
k() { xdotool key "$@"; sleep 0.5; }
focus() { xdotool search --class -- openseason | head -1 | xargs -r xdotool windowactivate 2>/dev/null; sleep 0.5; }

focus
shot "01 home with nothing open: two rows, and the room spent on them"
orbiter_window; sleep 5                 # the first window appears while Home is up: every row below it moves
focus; sleep 2
shot "02 one window: the card fills the line, the room its picture does not want saying what it is"
k Down; k SunProps; sleep 0.6           # on the OPEN row, Y is what can be done with the window in focus
shot "03 Y on a window"
k XF86Open; sleep 2                     # the first of them: see every window
shot "04 the windows screen: one window, the whole screen"
k Cancel; sleep 1
starfix_window; sleep 5
focus; sleep 2
shot "05 two windows on Home"
k SunProps; k XF86Open; sleep 2
shot "06 the windows screen: two, side by side"
k Cancel; sleep 1
spectral_window; sleep 5
focus; sleep 2
shot "07 three windows on Home"
k SunProps; k XF86Open; sleep 2
shot "08 the windows screen: three"
k Cancel; sleep 1
terminal_window; sleep 5
focus; sleep 2
shot "09 four windows on Home"
k SunProps; k XF86Open; sleep 2
shot "10 the windows screen: four, in quadrants"
k Right; k Down; sleep 0.5
shot "11 moving about the quadrants"
k SunProps; sleep 0.8
shot "12 Y on the windows screen"
k Cancel; sleep 0.5
k XF86Open; sleep 3                     # A switches to the window in focus and stands out of the way
echo "== active window after A (want the one in focus) =="; xdotool getactivewindow getwindowname 2>&1
focus; sleep 3
k Cancel; sleep 1                       # back to Home
shot "13 home after coming back"
k Cancel; sleep 4                       # B hides Openseason: without a compositor, pictures are taken now
xdotool key --window "$(xdotool search --class -- xterm | head -1)" Escape 2>/dev/null || xdotool key Escape
sleep 3                                 # Escape, pressed in another program, brings Openseason back
echo "== after Escape (want openseason in front) =="; xdotool getactivewindow getwindowname 2>&1
xdotool key Escape; sleep 2             # Escape again, with Openseason in front: its own key, so it hides
echo "== after a second Escape (want anything but openseason) =="; xdotool getactivewindow getwindowname 2>&1
xdotool key Escape; sleep 2
focus; sleep 3
shot "14 home again: the pictures"
kill -TERM $APP; sleep 2
echo "app exit: $(wait $APP; echo $?)"
echo "== what the app saw =="; grep -E "windows:|switch:|hide|apps:|show:|keys:" "$HOME/.local/state/openseason/openseason.log" || true
echo "== names, titles or classes in the log? (want none) =="
grep -E -i "Night Signal|Afterglow|xterm|104\.1" "$HOME/.local/state/openseason/openseason.log" || echo none
echo "== app output =="; tail -5 "$OUT/app.out"
kill $A1 $A2 $A3 ${A4:-} $G $M $HB $ORB ${CM:-} $WM 2>/dev/null
pkill -f "xterm -class" 2>/dev/null
kill $XV 2>/dev/null
rm -rf "$TMP"
