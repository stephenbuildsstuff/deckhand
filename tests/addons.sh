#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
#
# The Add-ons screen on a virtual 1280x720 screen, against a stand-in for GitHub (fake_github.py) and a made-up
# root for /opt, /usr/local and /etc: what is here and what GitHub has; Spectral set up by hand left alone; a
# download that does not match its checksum refused; the apps' own packages; then an update of Openseason itself,
# checked, installed (the terminal's script is run here as the person would, with a sudo that only writes down
# what it ran) and restarted into. The terminal records what it is given and runs nothing; dpkg-query and apt-get
# only pretend. Screenshots go to shots/addons/.
#   tests/addons.sh            DEPTH=16 tests/addons.sh imitates the uConsole's 16-bit screen
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY=${PYTHON:-$ROOT/venv/bin/python}
OUT=$ROOT/shots/addons
rm -rf "$OUT"; mkdir -p "$OUT"
TMP=$(mktemp -d)
SYS=$TMP/root
export HOME=$TMP/home
unset XDG_CONFIG_HOME XDG_STATE_HOME XDG_DATA_HOME XDG_CACHE_HOME OPENSEASON_DEMO
export XDG_RUNTIME_DIR=$TMP/run XDG_DATA_DIRS=$TMP/share LANG=en_US.UTF-8 TZ=${TZ:-America/Denver}
mkdir -p "$HOME/.config/openseason" "$TMP/bin" "$TMP/gh" "$XDG_RUNTIME_DIR" "$SYS/opt/openseason/app" "$SYS/opt/orbiter/app" \
         "$SYS/usr/local/share/digi-radio"
chmod 700 "$XDG_RUNTIME_DIR"

# what is "installed" before: Openseason 0.4.0 and Orbiter 1.0.2 (their version lines only), Spectral by hand
echo 'VERSION = "0.4.0"' > "$SYS/opt/openseason/app/openseason.py"
echo 'VERSION = "1.0.2"' > "$SYS/opt/orbiter/app/orbiter.py"
: > "$SYS/usr/local/share/digi-radio/radio_hub.py"

# stand-ins: a terminal that records, a sudo that writes down and runs, dpkg-query and apt-get that pretend
ln -s "$ROOT/tests/fake_terminal.sh" "$TMP/bin/x-terminal-emulator"
cat > "$TMP/bin/sudo" <<'EOF'
#!/bin/sh
[ "$1" = "-n" ] && shift
echo "$*" >> "$FAKE_SUDO_LOG"
exec "$@"
EOF
cat > "$TMP/bin/dpkg-query" <<'EOF'
#!/bin/sh
pkg=$(eval echo \${$#})
for e in $FAKE_DPKG; do [ "${e%%=*}" = "$pkg" ] && { printf "install ok installed|%s" "${e#*=}"; exit 0; }; done
echo "dpkg-query: no packages found matching $pkg" >&2; exit 1
EOF
cat > "$TMP/bin/apt-get" <<'EOF'
#!/bin/sh
echo "$*" >> "$FAKE_APT_LOG"
case " $* " in *" -s "*) cat "$FAKE_APT_SIM" 2>/dev/null ;; *) echo "(apt-get, pretending) $*" ;; esac
EOF
chmod 755 "$TMP/bin/"*
cat > "$TMP/apt-sim.txt" <<'EOF'
NOTE: This is only a simulation!
Inst python3-minimal [3.14.7-3] (3.14.8-1 Kali:kali-rolling [arm64])
Inst python3 [3.14.7-3] (3.14.8-1 Kali:kali-rolling [arm64])
Inst python3-venv [3.14.7-3] (3.14.8-1 Kali:kali-rolling [arm64])
Inst python3-pygame [2.5.2-1] (2.6.1-1 Kali:kali-rolling [arm64])
Inst libsdl2-3.0-0 (3.2.20-1 Kali:kali-rolling [arm64])
EOF
export PATH=$TMP/bin:$PATH FAKE_SUDO_LOG=$OUT/sudo.txt FAKE_APT_LOG=$OUT/apt.txt FAKE_APT_SIM=$TMP/apt-sim.txt \
       FAKE_DPKG="python3-venv=3.13.5-1 python3-pygame=2.5.2-1 fonts-dejavu-core=2.37-8 mpv=0.40.0-3 python3-aiohttp=3.11.16-1" \
       PIP_CACHE_DIR=${PIP_CACHE_DIR:-/root/.cache/pip}

# GitHub's side: Openseason 0.4.1 built from this tree; Orbiter 1.0.3 whose SHA256SUMS does not match; Spectral's
# pre-release package; Starfix with no release yet
"$PY" - "$ROOT" "$TMP" <<'EOF'
import json, os, shutil, subprocess, sys
repo, tmp = sys.argv[1:]
gh = os.path.join(tmp, "gh")
def make(app_id, tree, version, tag):
    out = os.path.join(gh, app_id, tag)
    subprocess.run([os.path.join(repo, "packaging", "make-release.sh"), tree, out], check=True, stdout=subprocess.DEVNULL)
    return out
dh = os.path.join(tmp, "src", "openseason")
shutil.copytree(repo, dh, ignore=shutil.ignore_patterns("venv", "shots", "dist", "__pycache__", ".git"))
p = os.path.join(dh, "app", "openseason.py")
s = open(p).read()
v = s.split('VERSION = "', 1)[1].split('"', 1)[0]
open(p, "w").write(s.replace('VERSION = "%s"' % v, 'VERSION = "0.4.1"', 1))
make("openseason", dh, "0.4.1", "v0.4.1")
orb = os.path.join(tmp, "src", "orbiter")
os.makedirs(os.path.join(orb, "app"))
open(os.path.join(orb, "install.sh"), "w").write("#!/bin/sh\nPREFIX=${PREFIX:-/opt/orbiter}\nexit 0\n")
open(os.path.join(orb, "app", "orbiter.py"), "w").write('VERSION = "1.0.3"\n')
o = make("orbiter", orb, "1.0.3", "v1.0.3")
good = open(os.path.join(o, "SHA256SUMS")).read()
open(os.path.join(o, "SHA256SUMS"), "w").write(("1" if good[0] == "0" else "0") + good[1:])
os.makedirs(os.path.join(gh, "spectral", "v0.1.0"))
open(os.path.join(gh, "spectral", "v0.1.0", "spectral_0.1.0_all.deb"), "wb").write(b"!<arch>\nnot a real package")
def rel(tag, files, pre=False, body=""):
    return {"tag_name": tag, "prerelease": pre, "draft": False, "body": body, "published_at": "2026-12-12T08:00:00Z",
            "assets": [dict({"name": f}, **({} if f == "SHA256SUMS" else {"digest": "auto"})) for f in files]}
json.dump({"openseason": [rel("v0.4.1", ["openseason-0.4.1.tar.gz", "SHA256SUMS"],
                            body="## Add-ons\n* Install, update or remove Openseason's apps from their releases on GitHub.\n"
                                 "* The apps' own packages, updated with apt (never a full upgrade).")],
           "orbiter": [dict(rel("v1.0.3", ["orbiter-1.0.3.tar.gz", "SHA256SUMS"], body="Steadier playback."),
                            assets=[{"name": "orbiter-1.0.3.tar.gz"}, {"name": "SHA256SUMS"}])],
           "spectral": [rel("v0.1.0", ["spectral_0.1.0_all.deb"], pre=True, body="First package.")],
           "starfix": []}, open(os.path.join(gh, "scenario.json"), "w"))
EOF

export DISPLAY=:96
Xvfb :96 -screen 0 1280x720x${DEPTH:-24} -nolisten tcp >/dev/null 2>&1 & XV=$!
PORT=18711
"$PY" "$ROOT/tests/fake_github.py" $PORT "$TMP/gh" "$OUT/github-asked.txt" & GHS=$!
sleep 1.5
export OPENSEASON_GITHUB_API=http://127.0.0.1:$PORT OPENSEASON_ADDONS_ROOT=$SYS OPENSEASON_ADDONS_INSTALL_ARGS=--no-apt \
       OPENSEASON_SHOT_DIR=$OUT OPENSEASON_TEST_TERM=$OUT/terminal.txt OPENSEASON_HUB_PORT=18791
"$PY" "$ROOT/app/openseason.py" --windowed --demo > "$OUT/app.out" 2>&1 & APP=$!
sleep 6
xdotool mousemove 1279 0
shot() { kill -USR1 "$1"; sleep 0.9; f=$(ls -t "$OUT"/shot-*.png 2>/dev/null | head -1); [ -n "$f" ] && mv "$f" "$OUT/$2.png"; echo "shot: $2"; }
k() { xdotool key "$@"; sleep 0.45; }
lastscript() { sed -n 's/^argv: -e //p' "$OUT/terminal.txt" | tail -1; }

for _ in 1 2 3 4 5 6 7; do k Right; done
k XF86Open; sleep 1.5; k SunProps; sleep 0.5
shot $APP "01 Apps: Y offers Add-ons"
k Cancel; k Cancel; k Left; k Left; k Left; k Left; k Left; k Left; k Left
k SunProps; k Down; k Down; k Down; k Down; sleep 0.3
shot $APP "02 quick settings: ADD-ONS"
k XF86Open; sleep 4
shot $APP "03 Add-ons: what is here and what GitHub has"
k Down; sleep 0.3
shot $APP "04 Add-ons: Spectral set up by hand is left alone"
k Down; k XF86Open; k XF86Open; sleep 0.4
shot $APP "05 Add-ons: Orbiter's update asks first"
k Up; k XF86Open; sleep 2.5
shot $APP "06 Add-ons: a download that does not match is refused"
k Cancel; k Down; k Down; sleep 0.3
shot $APP "07 Add-ons: the apps' own packages"
k XF86Open; k XF86Open; sleep 1                       # "Update them": the terminal gets apt's steps (and runs nothing)
PKG_SCRIPT=$(lastscript)
k Cancel; k Up; k Up; k Up; k Up; k XF86Open; k XF86Open; k Up; k XF86Open; sleep 4    # Openseason: Update to 0.4.1, Yes
INSTALL_SCRIPT=$(lastscript)
echo "== the person runs the terminal's install script (Enter at the end) =="
if [ -n "$INSTALL_SCRIPT" ] && [ "$INSTALL_SCRIPT" != "$PKG_SCRIPT" ] && [ -f "$INSTALL_SCRIPT" ]; then
    printf '\n' | bash "$INSTALL_SCRIPT" > "$OUT/install-run.txt" 2>&1; echo "exit $?"
    grep -E "^== |checked:|is installed|stopped" "$OUT/install-run.txt" | sed "s|$TMP|TMP|g"
else
    echo "no install script was given to the terminal"
fi
sleep 7
shot $APP "08 Add-ons: Openseason 0.4.1 is installed, restart into it"
k XF86Open; sleep 10                                  # "Restart into Openseason 0.4.1" is chosen for you once
echo "old Openseason: $(kill -0 $APP 2>/dev/null && echo 'still running' || echo "quit (exit $(wait $APP; echo $?))")"
NEW=$(pgrep -f "^$SYS/opt/openseason/venv/bin/python $SYS/opt/openseason/app/openseason.py" | head -1)
if [ -n "$NEW" ]; then echo "new Openseason: running from the made-up /opt/openseason"; else echo "new Openseason: not running"; fi
if [ -n "$NEW" ]; then
    xdotool mousemove 1279 0
    shot "$NEW" "09 after the restart: the new Openseason at Home"
    k q; sleep 2
fi
kill $GHS 2>/dev/null

echo "== GitHub was asked (want 4 release lists when Add-ons opened, then each checked download: 2 for Orbiter, 2 for Openseason) =="
sed 's/?.*//' "$OUT/github-asked.txt"
echo "== the terminal was given (want apt's steps for the packages, and Openseason's checked installer) =="
grep -E "^(echo|sudo|cd|rm|cd ~)" "$OUT/terminal.txt" | sed "s|$TMP|TMP|g; s|$HOME|~|g" | cut -c1-200
echo "== sudo ran (want the installer only: env PREFIX=... ./install.sh --no-apt) =="
sed "s|$TMP|TMP|g" "$OUT/sudo.txt" 2>/dev/null | cut -c1-200 || echo nothing
echo "== apt was asked (want simulations only: -s ... --only-upgrade) =="
sort -u "$OUT/apt.txt" 2>/dev/null || echo nothing
echo "== download folders left (want none) =="
ls -A "$HOME/.cache/openseason/add-ons" 2>/dev/null | head; stat -c '%a %n' "$HOME/.cache/openseason/add-ons" 2>/dev/null | sed "s|$HOME|~|"
echo "== processes left (want none) =="; pgrep -af "openseason.py" | grep -v pgrep || echo none
echo "== openseason.log =="
grep -E "start:|add-ons:|restart:|quit" "$HOME/.local/state/openseason/openseason.log" | sed "s|$TMP|TMP|g; s|$HOME|~|g"
echo "== app output =="; tail -3 "$OUT/app.out"
kill $XV 2>/dev/null
rm -rf "$TMP"
