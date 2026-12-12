#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Drive Deckhand on a virtual 1280x720 screen with the uConsole keypad's key codes (A = XF86Open, B = Cancel,
# Y = SunProps), the keyboard and the mouse, through every pillar, against stand-ins: gpsd, Spectral's page server
# and mesh engines, an Orbiter that is playing, a small Kali menu, made-up apps that only write down that they
# were started, and a terminal that records what it was given and runs nothing. System values are made up
# (--demo), so no real switch is touched. Screenshots go to shots/. Then check what it sent, typed and wrote.
#   tests/shots.sh            DEPTH=16 tests/shots.sh imitates the uConsole's 16-bit screen
#   FIXTURE_ICONS=DIR         use the .png/.svg icons in DIR for the made-up apps (named after their ids)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY=${PYTHON:-$ROOT/venv/bin/python}
OUT=$ROOT/shots
rm -rf "$OUT"; mkdir -p "$OUT"
TMP=$(mktemp -d)
export HOME=$TMP/home
unset XDG_CONFIG_HOME XDG_STATE_HOME XDG_DATA_HOME XDG_CACHE_HOME DECKHAND_DEMO DECKHAND_GPSD
export XDG_RUNTIME_DIR=$TMP/run XDG_DATA_DIRS=$TMP/share:/usr/share LANG=en_US.UTF-8 TZ=${TZ:-America/Denver}
mkdir -p "$HOME/.config/deckhand" "$HOME/.local/state/orbiter" "$TMP/sock" "$TMP/fake" "$TMP/bin" "$XDG_RUNTIME_DIR"
chmod 700 "$XDG_RUNTIME_DIR"
"$PY" "$ROOT/tests/make_fixtures.py" "$TMP/share" "$ROOT/tests/fake_app.sh" "$TMP/kali.menu" "$HOME" > "$OUT/fixtures.out" 2>&1
ln -s "$ROOT/tests/fake_terminal.sh" "$TMP/bin/x-terminal-emulator"
printf '#!/bin/sh\necho "$*" >> "%s/opened.txt"\n' "$OUT" > "$TMP/bin/xdg-open"; chmod 755 "$TMP/bin/xdg-open"
sed -e "s|@PREFIX@/venv/bin/python|$PY|" -e "s|@PREFIX@/app/deckhand.py|$ROOT/app/deckhand.py|" "$ROOT/packaging/deckhand" > "$TMP/bin/deckhand"
chmod 755 "$TMP/bin/deckhand"
export PATH=$TMP/bin:$PATH DECKHAND_KALI_MENU=$TMP/kali.menu DECKHAND_LIBRARY_PORT=18098
cat > "$HOME/.config/deckhand/settings.json" <<EOF
{"apps": ["spectral", "orbiter", "starfix", "terminal", "gnuradio", "files", "browser", "editor", "taskmanager",
          "notes", "hidden", "deckhand", "not-installed"],
 "gpsd": "127.0.0.1:2949", "clock24": false, "units": "imperial"}
EOF
printf 'import time\ntime.sleep(900)\n' > "$TMP/fake/orbiter.py"
"$PY" "$TMP/fake/orbiter.py" & ORB=$!
printf '{"v": 1, "running": true, "state": "playing", "link": "up", "num": 34, "name": "Night Signal", "artist": "Static Bloom", "title": "Afterglow Protocol", "t": %d}\n' \
  "$(date +%s)" > "$HOME/.local/state/orbiter/now.json"
chmod 600 "$HOME/.local/state/orbiter/now.json"
export DISPLAY=:97
Xvfb :97 -screen 0 1280x720x${DEPTH:-24} -nolisten tcp >/dev/null 2>&1 & XV=$!
"$PY" "$ROOT/tests/fake_gpsd.py" 2949 >/dev/null 2>&1 & G=$!
"$PY" "$ROOT/tests/fake_spectral_mesh.py" "$TMP/sock" "$OUT/mesh-record.json" >/dev/null 2>&1 & M=$!
"$PY" "$ROOT/tests/fake_hub.py" 18090 "$OUT/hub-record.json" >/dev/null 2>&1 & HB=$!
sleep 1.5
export DECKHAND_SPECTRAL_SOCKETS=$TMP/sock DECKHAND_HUB_PORT=18090 DECKHAND_SHOT_DIR=$OUT DECKHAND_PERF=1
export DECKHAND_TEST_LAUNCHED=$OUT/launched.txt DECKHAND_TEST_TERM=$OUT/terminal.txt
"$PY" "$ROOT/app/deckhand.py" --windowed --demo > "$OUT/app.out" 2>&1 & APP=$!
sleep 6
xdotool mousemove 1279 0
shot() { kill -USR1 $APP; sleep 0.8; echo "shot: $1"; }
k() { xdotool key "$@"; sleep 0.45; }
cpu() { awk '{print $14 + $15}' "/proc/$APP/stat"; }

shot "01 home: the pillars, Navigate in focus"
C0=$(cpu); sleep 10; C1=$(cpu)
k XF86Open; sleep 1.5
shot "02 Navigate: the fix, sun and moon, waypoints by distance"
k Cancel; k Right; k XF86Open; sleep 2.5
shot "03 Talk: conversations and messages"
k XF86Open; sleep 0.4
shot "04 Talk: quick replies"
k Down; k Down; k Down; k Down; k XF86Open; sleep 2
k Cancel; k Right; k XF86Open; sleep 2
k Down; k XF86Open; sleep 2.5
shot "05 Listen: NOAA weather on the receiver"
k Right; sleep 1; k Up; sleep 1
k Cancel; k Cancel; k Right; k XF86Open; sleep 3
shot "06 Sense: what is around, by kind"
k Cancel; k Right; k XF86Open; sleep 2
shot "07 Secure: Kali's groups"
k Right; sleep 0.3
shot "08 Secure: the tools of a group"
S0=$(cpu); sleep 10; S1=$(cpu)
k Right; k Down; k XF86Open; sleep 0.6
shot "09 Secure: which network for the preset"
k XF86Open; sleep 1
k SunProps; k XF86Open; sleep 0.4; xdotool type --delay 60 "crack"; k Return; sleep 0.8
shot "10 Secure: search"
k Cancel; k Cancel; k Right; k XF86Open; sleep 1.5
k XF86Open; sleep 0.4; xdotool type --delay 60 "water"; k Return; sleep 1.5; k XF86Open; sleep 1.5
shot "11 Know: an article from the offline book"
k SunProps; k XF86Open; sleep 2.5          # Y, "Open this page in the browser": kiwix-serve on 127.0.0.1, then the browser
k Cancel; k Left; k XF86Open; sleep 0.4; xdotool type --delay 60 "boiling"; k Return; sleep 1.5
shot "12 Know: a document in the results (PDF)"
k XF86Open; sleep 2                        # a PDF opens in the browser, not in the reader
for u in $(cat "$OUT/opened.txt" 2>/dev/null); do curl -s -o /dev/null -w "%{http_code} %{content_type} $u\n" "$u"; done > "$OUT/served.txt"
k SunProps; k Down; k XF86Open; sleep 1    # Y, "Stop the library server"
k Cancel; k Cancel; k Right; k XF86Open; sleep 3.5
k Down; k XF86Open; sleep 0.5
shot "13 Power: switching LoRa off asks first"
k XF86Open; sleep 1                       # No is chosen until you choose Yes: nothing may happen here
k XF86Open; k Up; k XF86Open; sleep 2.5   # asked again, and Yes this time
k Down; k Down; k Down; k Right; k Right; sleep 1.5      # brightness, two steps up (made-up values)
k Down; k XF86Open; k Down; k XF86Open; sleep 1.5          # Speed: Full
shot "14 Power: brightness and speed"
k Cancel; k Right; k XF86Open; sleep 1.5
shot "15 Apps"
k Cancel; k Down; k Right; k XF86Open; sleep 1
k Up; k SunProps; sleep 0.4
shot "16 quick settings over Home: brightness next to the volume"
k Cancel; k XF86Open; sleep 1.5          # a pillar screen open, then the Home button (the launcher with --home)
deckhand --home; sleep 1.5
shot "17 after the Home button"
"$PY" "$ROOT/app/deckhand.py" --windowed > "$OUT/second.out" 2>&1; echo "second start: exit $?, said: $(cat "$OUT/second.out")"
sleep 1
k q; sleep 2
echo "app exit: $(wait $APP; echo $?)"
kill $G $M $HB $ORB 2>/dev/null
pkill -f "kiwix-serve --address=127.0.0.1 --port=18098" && echo "kiwix-serve was still running: stopped"
echo "== idle CPU over 10 s on Home (clock ticks of 1/100 s; want a few) =="; echo $((C1 - C0))
echo "== idle CPU over 10 s on Secure, a screen with nothing changing (want fewer than Home) =="; echo $((S1 - S0))
echo "== processes left (want none) =="; pgrep -af "^$PY $ROOT/app/deckhand.py" || echo none
echo "== apps started (want orbiter from the Favorites row; wmclass unset; cwd ~) =="
sed "s|$HOME|~|g" "$OUT/launched.txt" 2>/dev/null || echo "none"
echo "== mesh: ops asked and texts sent (want state/msgs/read/send; one send 'On my way'; no position key) =="
"$PY" -c "import json;r=json.load(open('$OUT/mesh-record.json'));print('asked:',r['asked']);print('sent:',r['sent'])"
echo "== Spectral: actions posted with the token (want listen noaa, next, vol, and ONE rail: LORA off) =="
"$PY" -c "import json;print(json.load(open('$OUT/hub-record.json')))" 2>/dev/null || echo "none"
echo "== library: pages opened in the browser and what kiwix-serve gave (want an article as text/html, the PDF as application/pdf, both 200; then stopped) =="
cat "$OUT/served.txt" 2>/dev/null | sed "s|http://127.0.0.1:18098||" || echo none
ss -ltn 2>/dev/null | grep -q ":18098 " && echo "kiwix-serve still listening" || echo "kiwix-serve stopped"
echo "== terminal: what was typed (want the masscan preset typed, not run) =="
grep -E "^argv|history -s|print -z|nmap" "$OUT/terminal.txt" | sed "s|$TMP|TMP|g" | head -8
echo "== file modes =="; stat -c '%a %n' "$HOME/.config/deckhand" "$HOME/.local/state/deckhand" \
  "$HOME/.local/state/deckhand/deckhand.log" "$HOME/.local/state/deckhand/lock" "$HOME/.local/state/deckhand/recent.json" \
  "$XDG_RUNTIME_DIR/deckhand" 2>&1 | sed "s|$HOME|~|; s|$TMP|TMP|"
echo "== coordinates, network names, addresses, message text, searches or pages read in the log? (want none) =="
grep -E -i -- "-?1?[0-9]{1,2}\.[0-9]{3,}|deck-net|192\.168|DM79|On my way|Water at|[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+|boiling|purification|/content/" "$HOME/.local/state/deckhand/deckhand.log" || echo none
echo "== app output =="; tail -5 "$OUT/app.out"
echo "== deckhand.log =="; cat "$HOME/.local/state/deckhand/deckhand.log"
kill $XV 2>/dev/null
rm -rf "$TMP"
