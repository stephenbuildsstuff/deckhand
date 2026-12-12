# Tests

`tests/shots.sh` runs the real Deckhand on a virtual 1280x720 screen with made-up system values (`--demo`, so no real
switch is touched) and these stand-ins:

- `fake_gpsd.py`: speaks gpsd's JSON and walks a made-up route through central Denver;
- `fake_hub.py`: answers like Spectral's page server on its own port (the same Host and token rules), with made-up
  bands, a receiver that tunes, the AIO board's power switches and a radar of made-up devices, and writes down every
  action it was sent;
- `fake_spectral_mesh.py`: answers like Spectral's MeshCore and Meshtastic engines with made-up conversations, and
  writes down which questions it was asked and what was sent;
- an Orbiter that is playing: a process named `orbiter.py` and the `now.json` file Orbiter writes;
- `make_fixtures.py`: ten made-up apps whose command is `fake_app.sh`, which only writes down that it was started,
  a small Kali menu, and a tiny offline book (`field_guide.zim`, when python's libzim is installed) with a one-page
  PDF in it. There is also a hidden entry, an entry for Deckhand itself and an id that does not exist: none of them
  may appear;
- `fake_terminal.sh`, in place of the terminal: it writes down what it was given and runs nothing.

The script presses the uConsole keypad's real key codes with xdotool (A = XF86Open, B = Cancel, Y = SunProps),
keyboard keys and mouse clicks. It goes through Home and every tile (Navigate, Talk and a quick reply, Listen, Sense,
Secure with a preset and a search, Know with an article and a document, Power with a switch that asks first and the
brightness and speed, Apps), the quick settings and the Home button, takes 17 screenshots into `shots/` and then
checks:

- the app quits cleanly, and a second start brings the first one to the front instead of opening another;
- the right apps started, in the home folder, without Deckhand's own SDL settings in their environment;
- what the stand-ins for Spectral were asked and sent, and what the terminal was given;
- every file Deckhand writes is private (0600 in 0700 folders);
- no coordinate, network name or address appears in the log;
- how much CPU it uses while it sits still.

`tests/wm.sh` runs Deckhand full screen under xfwm4 (the uConsole's window manager) on a virtual 16-bit screen. It
checks that B hides it, that it stops drawing while hidden, and that a second start brings it back to the front.
It uses `xcheck.py`, which reads the window's state and presses a key with XTEST only while Deckhand is the active
window.

`tests/addons_check.py` checks Add-ons against `fake_github.py`, a stand-in for GitHub's releases API and its
downloads that serves releases described in a folder and writes down every request. Under a made-up root for `/opt`,
`/usr/local` and `/etc`, with a sudo that only writes down what it ran and a `dpkg-query` and `apt-get` that pretend,
it checks:

- which release is chosen: a full one before a newer pre-release, never a draft; "no release yet"; "not on GitHub
  yet"; offline; and that an answer is kept for 15 minutes unless you ask again;
- that a download is checked before anything runs, and refused when it does not match its `SHA256SUMS` or GitHub's
  digest, has no checksum, is too large, has an odd file name, or comes over plain http from GitHub itself;
- that archives reaching outside their folder, or with no `install.sh`, are refused;
- a real install: Deckhand's own release, built with `packaging/make-release.sh`, installed by the terminal's script
  (with `--no-apt`); then removed, after a No and a Yes;
- Spectral set up by hand, Spectral's package installed by apt, and the apps' own packages asked of apt as a
  simulation and updated with `--only-upgrade` only.

`tests/addons.sh` drives the Add-ons screen on a virtual screen against the same stand-ins: what is here and what
GitHub has, Spectral left alone, an Orbiter download that does not match (refused), the apps' own packages, then an
update of Deckhand itself that is checked, installed and restarted into. It takes nine screenshots into
`shots/addons/` and lists what GitHub was asked, what the terminal was given, what sudo ran and what apt was asked.

## Setting up

You need Xvfb, xdotool and Python 3.9+ (`apt install xvfb xdotool`; xfwm4 too for `wm.sh`). Then, from the repository:

```sh
python3 -m venv venv
venv/bin/pip install pygame python-xlib
tests/shots.sh                 # DEPTH=16 tests/shots.sh imitates the uConsole's 16-bit screen
tests/wm.sh
venv/bin/python tests/addons_check.py
tests/addons.sh
```

`FIXTURE_ICONS=DIR tests/shots.sh` gives the made-up apps the icons in DIR (`<app id>.png` or `.svg`); without it they
get Deckhand's monograms. `PYTHON=/path/to/python tests/shots.sh` uses another interpreter.
