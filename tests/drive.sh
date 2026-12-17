#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# A drive: while the flag file says a helper operates Openseason, the top line names them, Kali's tools stay shut,
# and the owner ends it from quick settings (Y on Home). Runs on a virtual screen with made-up system values.
#   tests/drive.sh
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY=${PYTHON:-$ROOT/venv/bin/python}
TMP=$(mktemp -d); OUT=$TMP/out; mkdir -p "$OUT"
export HOME=$TMP/home XDG_RUNTIME_DIR=$TMP/run LANG=en_US.UTF-8
unset XDG_CONFIG_HOME XDG_STATE_HOME XDG_DATA_HOME XDG_CACHE_HOME
mkdir -p "$HOME/.config/openseason" "$XDG_RUNTIME_DIR"; chmod 700 "$XDG_RUNTIME_DIR"
export OPENSEASON_DRIVE_FLAG=$TMP/flag OPENSEASON_HUB_PORT=18091 OPENSEASON_SPECTRAL_SOCKETS=$TMP/none OPENSEASON_SHOT_DIR=$OUT
export DISPLAY=:96
Xvfb :96 -screen 0 1280x720x24 -nolisten tcp >/dev/null 2>&1 & XV=$!
sleep 1
"$PY" "$ROOT/app/openseason.py" --windowed --demo > "$OUT/app.out" 2>&1 & APP=$!
sleep 5
LOG=$HOME/.local/state/openseason/openseason.log
k() { xdotool key "$@"; sleep 0.5; }
bad=0
want() { if eval "$2"; then echo "ok: $1"; else echo "FAIL: $1"; bad=1; fi; }
secure() { k XF86Open; sleep 1.5; }       # A on the pillar in focus

"$PY" -c "import json,time;json.dump({'until':time.time()+600,'by':'Te<s>t/er; rm'},open('$OPENSEASON_DRIVE_FLAG','w'))"
sleep 2.5
kill -USR1 $APP; sleep 0.8                 # a picture of Home with the notice, for the eye
k Right; k Right; k Right; k Right        # Home: the fifth pillar is Kali
secure
want "Kali's tools are held during a drive" "grep -q \"drive: Kali's tools held\" '$LOG'"
k SunProps; sleep 0.6; k XF86Open; sleep 1.5      # Y on Home, first row: end the drive
want "the owner ended the drive from quick settings" "grep -q 'drive: ended here' '$LOG'"
want "the flag is gone" "[ ! -e '$OPENSEASON_DRIVE_FLAG' ]"
n=$(grep -c "held" "$LOG")
k Cancel; secure
want "nothing is held after the drive" "[ \$(grep -c held '$LOG') = $n ]"
k Cancel
"$PY" -c "import json,time;json.dump({'until':time.time()-5,'by':'x'},open('$OPENSEASON_DRIVE_FLAG','w'))"
sleep 2.5; secure
want "a flag that has run out holds nothing" "[ \$(grep -c held '$LOG') = $n ]"
want "Kali opened once the drive was over" "grep -q 'pillar: secure' '$LOG'"
want "the helper's name is not in the log" "! grep -qi 'tester' '$LOG'"
echo "== openseason.log =="; cat "$LOG"
ls "$OUT"
[ -n "${KEEP:-}" ] && cp "$OUT"/*.png "$ROOT/shots/" 2>/dev/null
kill $APP $XV 2>/dev/null; wait 2>/dev/null
rm -rf "$TMP"
exit $bad
