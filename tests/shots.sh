#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Drive Openseason on a virtual 1280x720 screen with the uConsole keypad's key codes (A = XF86Open, B = Cancel,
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
unset XDG_CONFIG_HOME XDG_STATE_HOME XDG_DATA_HOME XDG_CACHE_HOME OPENSEASON_DEMO OPENSEASON_GPSD
export XDG_RUNTIME_DIR=$TMP/run XDG_DATA_DIRS=$TMP/share:/usr/share LANG=en_US.UTF-8 TZ=${TZ:-America/Denver}
mkdir -p "$HOME/.config/openseason" "$HOME/.local/state/orbiter" "$TMP/sock" "$TMP/fake" "$TMP/bin" "$XDG_RUNTIME_DIR"
chmod 700 "$XDG_RUNTIME_DIR"
"$PY" "$ROOT/tests/make_fixtures.py" "$TMP/share" "$ROOT/tests/fake_app.sh" "$TMP/kali.menu" "$HOME" > "$OUT/fixtures.out" 2>&1
"$PY" "$ROOT/tests/make_books.py" "$HOME/Library" >> "$OUT/fixtures.out" 2>&1
ln -s "$ROOT/tests/fake_terminal.sh" "$TMP/bin/x-terminal-emulator"
printf '#!/bin/sh\necho "$*" >> "%s/opened.txt"\n' "$OUT" > "$TMP/bin/xdg-open"; chmod 755 "$TMP/bin/xdg-open"
printf '#!/bin/sh\necho "sudo $*" >> "%s/ran.txt"\n' "$OUT" > "$TMP/bin/sudo"; chmod 755 "$TMP/bin/sudo"
export SHELL=/bin/bash
sed -e "s|@PREFIX@/venv/bin/python|$PY|" -e "s|@PREFIX@/app/openseason.py|$ROOT/app/openseason.py|" "$ROOT/packaging/openseason" > "$TMP/bin/openseason"
chmod 755 "$TMP/bin/openseason"
export PATH=$TMP/bin:$PATH OPENSEASON_KALI_MENU=$TMP/kali.menu OPENSEASON_LIBRARY_PORT=18098
cat > "$HOME/.config/openseason/settings.json" <<EOF
{"apps": ["spectral", "orbiter", "starfix", "terminal", "gnuradio", "files", "browser", "editor", "taskmanager",
          "notes", "hidden", "openseason", "not-installed"],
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
export OPENSEASON_SPECTRAL_SOCKETS=$TMP/sock OPENSEASON_HUB_PORT=18090 OPENSEASON_SHOT_DIR=$OUT OPENSEASON_PERF=1
export OPENSEASON_TEST_LAUNCHED=$OUT/launched.txt OPENSEASON_TEST_TERM=$OUT/terminal.txt
"$PY" "$ROOT/app/openseason.py" --windowed --demo > "$OUT/app.out" 2>&1 & APP=$!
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
shot "Talk: the comms plan first, at a glance"
k XF86Open; sleep 0.8                      # the plan opens; Primary is written with the keyboard
k XF86Open; sleep 0.4; xdotool type --delay 40 "Meshtastic, channel LongFast"; k Return; sleep 0.6
k Down; k XF86Open; sleep 0.4; xdotool type --delay 40 "GMRS 20 with our tone"; k Return; sleep 0.6
k Up; sleep 0.3
shot "Comms plan: PACE, written with the keyboard"
k Right; k Down; sleep 0.4               # a page down: the reference channels
shot "Comms plan: a reference channel"
k XF86Open; sleep 1.5                      # A listens there (Spectral's receiver is tuned; nothing is sent)
k Cancel; sleep 0.5; k Down; sleep 2.5
shot "03 Talk: conversations and messages"
k XF86Open; sleep 0.4
shot "04 Talk: quick replies"
k Down; k Down; k Down; k Down; k XF86Open; sleep 2
k Cancel; k Right; k XF86Open; sleep 2.5
shot "Listen: the weather watch, off"
k XF86Open; sleep 3                        # the watch on: the receiver goes to NOAA weather
shot "Listen: the weather watch, watching"
: > "$OUT/hub-record.json.alert"; sleep 3  # the stand-in hears a made-up tornado warning
shot "Listen: a warning in force"
k Cancel; sleep 5
shot "Home: the SITREP with a warning in force"
rm -f "$OUT/hub-record.json.alert"; sleep 5
shot "Home: the SITREP, watching"
k XF86Open; sleep 2
k Down; k Down; k XF86Open; sleep 2.5
shot "05 Listen: NOAA weather on the receiver"
k Right; sleep 1; k Up; sleep 1
k Cancel; k Cancel; k Right; k XF86Open; sleep 3
shot "06 Sense: what is around, by kind"
k Cancel; k Right; k XF86Open; sleep 2
shot "07 Kali: Kali's groups"
k Right; sleep 0.3
shot "08 Kali: the tools of a group"
S0=$(cpu); sleep 10; S1=$(cpu)
k Right; k Down; k XF86Open; sleep 0.6
shot "09 Kali: which network for the preset"
k XF86Open; sleep 2.5                      # the network chosen: Openseason's own terminal, the preset typed at its prompt
shot "Kali: a preset typed in Openseason's terminal, not run"
RAN0=$(cat "$OUT/ran.txt" 2>/dev/null | wc -l)
xdotool key Return; sleep 1.2              # the keyboard's Enter runs it (sudo is a stand-in that writes down its words)
RAN1=$(cat "$OUT/ran.txt" 2>/dev/null | wc -l)
xdotool type --delay 40 "echo deck-\$((6*7))"; k XF86Open; sleep 0.8      # the keyboard types; the keypad's A is Enter
shot "Kali: the terminal after Enter"
k Cancel; sleep 0.8                        # B leaves it; the shell runs on
SH1=$(pgrep -f "^/bin/bash -i$" | wc -l)
k SunProps; k XF86Open; sleep 0.4; xdotool type --delay 60 "crack"; k Return; sleep 0.8
shot "10 Kali: search"
k Cancel; k Cancel; k Right; k XF86Open; sleep 1.5
k XF86Open; sleep 0.4; xdotool type --delay 60 "water"; k Return; sleep 1.5; k XF86Open; sleep 1.5
shot "11 Know: an article from the offline book"
k SunProps; k XF86Open; sleep 2.5          # Y, "Open this page in the browser": kiwix-serve on 127.0.0.1, then the browser
k Cancel; k Left; k XF86Open; sleep 0.4; xdotool type --delay 60 "boiling"; k Return; sleep 1.5
shot "12 Know: a document in the results (PDF)"
k XF86Open; sleep 3.5                      # a PDF opens in the reader: its page drawn by pdftoppm
shot "Know: a PDF out of a book, in the reader"
k SunProps; k Down; k Down; k XF86Open; sleep 2.5      # Y, "Open it in the browser instead": the browser still has it
for u in $(cat "$OUT/opened.txt" 2>/dev/null); do curl -s -o /dev/null -w "%{http_code} %{content_type} $u\n" "$u"; done > "$OUT/served.txt"
k Cancel; sleep 0.8                        # back in Know, on the results
k SunProps; k Down; k Down; k XF86Open; sleep 1    # Y, "Stop the library server"
k Cancel; k Down; k XF86Open; sleep 1.5    # the books again; a documents book lists its documents
shot "Know: the documents inside a Kiwix book"
k XF86Open; sleep 3.5; k Right; sleep 2.5  # the first one, and its second page
shot "Know: a document, page two"
k Cancel; k Cancel; k Down; k XF86Open; sleep 2; k Right; sleep 1       # a loose EPUB, a page on
shot "Know: an EPUB, flowing text"
k Cancel; sleep 0.8
k Cancel; k Right; k XF86Open; sleep 3.5
k Down; k XF86Open; sleep 0.5
shot "13 Power: switching LoRa off asks first"
k XF86Open; sleep 1                       # No is chosen until you choose Yes: nothing may happen here
k XF86Open; k Up; k XF86Open; sleep 2.5   # asked again, and Yes this time
k Down; k Down; k Down; k Right; k Right; sleep 1.5      # brightness, two steps up (made-up values)
k Down; k XF86Open; k Down; k XF86Open; sleep 1.5          # Speed: Full
shot "14 Power: brightness and speed"
k Cancel; k Right; k XF86Open; sleep 1.5
shot "15 Apps: everything you can start, your Favorites first"
k SunProps; k XF86Open; sleep 0.8        # Y, then Search: typed on the on-screen keyboard
xdotool type --delay 40 "term"; k Return; sleep 1.2
shot "Apps: a search"
k Cancel; sleep 0.6                      # B leaves the search and shows everything again
k Right; k XF86Open; sleep 1             # the second tile is Orbiter: A starts it and Openseason stands aside
openseason --home; sleep 1.5
k SunProps; sleep 0.4
shot "16 quick settings over Home: brightness next to the volume"
k Cancel; k XF86Open; sleep 1.5          # a pillar screen open, then the Home button (the launcher with --home)
openseason --home; sleep 1.5
shot "17 after the Home button"
"$PY" "$ROOT/app/openseason.py" --windowed > "$OUT/second.out" 2>&1; echo "second start: exit $?, said: $(cat "$OUT/second.out")"
sleep 1
k q; sleep 2
echo "app exit: $(wait $APP; echo $?)"
kill $G $M $HB $ORB 2>/dev/null
pkill -f "kiwix-serve --address=127.0.0.1 --port=18098" && echo "kiwix-serve was still running: stopped"
echo "== idle CPU over 10 s on Home (clock ticks of 1/100 s; want a few) =="; echo $((C1 - C0))
echo "== idle CPU over 10 s on Kali, a screen with nothing changing (want fewer than Home) =="; echo $((S1 - S0))
echo "== processes left (want none) =="; pgrep -af "^$PY $ROOT/app/openseason.py" || echo none
echo "== apps started (want orbiter from the Apps page; wmclass unset; cwd ~) =="
sed "s|$HOME|~|g" "$OUT/launched.txt" 2>/dev/null || echo "none"
echo "== mesh: ops asked and texts sent (want state/msgs/read/send; one send 'On my way'; no position key) =="
"$PY" -c "import json;r=json.load(open('$OUT/mesh-record.json'));print('asked:',r['asked']);print('sent:',r['sent'])"
echo "== Spectral: actions posted with the token (want a tune to 462.6125 from the comms plan, wx_on, listen noaa, next, vol, and ONE rail: LORA off) =="
"$PY" -c "import json;print(json.load(open('$OUT/hub-record.json')))" 2>/dev/null || echo "none"
echo "== library: pages opened in the browser and what kiwix-serve gave (want an article as text/html, the PDF as application/pdf, both 200; then stopped) =="
cat "$OUT/served.txt" 2>/dev/null | sed "s|http://127.0.0.1:18098||" || echo none
ss -ltn 2>/dev/null | grep -q ":18098 " && echo "kiwix-serve still listening" || echo "kiwix-serve stopped"
echo "== Openseason's terminal: the preset before Enter (want 0 runs), after Enter (want 1: the masscan preset) =="
echo "before Enter: $RAN0   after: $RAN1"; cat "$OUT/ran.txt" 2>/dev/null
echo "== its shell after B left the terminal (want 1 running), and after Openseason quit (want 0) =="
echo "left running: $SH1   after quit: $(pgrep -f "^/bin/bash -i$" | wc -l)"
echo "== the desktop's terminal (want nothing: Kali did not need it) =="
grep -E "^argv" "$OUT/terminal.txt" 2>/dev/null | sed "s|$TMP|TMP|g" | head -4 || true
echo "== the reader: places kept (want the two documents and the EPUB: pages or parts, no titles, no paths), mode 600 =="
"$PY" -c "import json;v=json.load(open('$HOME/.local/state/openseason/reading.json'));print(sorted((tuple(sorted(k for k in x if k!='t')) for x in v.values())))" 2>&1
stat -c '%a' "$HOME/.local/state/openseason/reading.json" 2>&1; ls "$HOME/.cache/openseason/reader" 2>/dev/null | sed 's/[0-9a-f]\{20\}/HASH/' | sort | uniq -c
echo "== file modes =="; stat -c '%a %n' "$HOME/.config/openseason" "$HOME/.local/state/openseason" \
  "$HOME/.local/state/openseason/openseason.log" "$HOME/.local/state/openseason/lock" "$HOME/.local/state/openseason/recent.json" \
  "$HOME/.config/openseason/comms.json" \
  "$XDG_RUNTIME_DIR/openseason" 2>&1 | sed "s|$HOME|~|; s|$TMP|TMP|"
echo "== the comms plan as saved (want Primary and Alternate as typed) =="
"$PY" -c "import json;p=json.load(open('$HOME/.config/openseason/comms.json'));print(p['pace'])" 2>&1
echo "== coordinates, network names, addresses, message text, the comms plan, searches or pages read in the log? (want none) =="
grep -E -i -- "-?1?[0-9]{1,2}\.[0-9]{3,}|deck-net|192\.168|DM79|On my way|Water at|[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+|boiling|purification|/content/|LongFast|our tone|deck-42|rate 500|Purifying|Field.notes|Shelter|\\.pdf|\\.epub" "$HOME/.local/state/openseason/openseason.log" || echo none
echo "== app output =="; tail -5 "$OUT/app.out"
echo "== openseason.log =="; cat "$HOME/.local/state/openseason/openseason.log"
kill $XV 2>/dev/null
rm -rf "$TMP"
