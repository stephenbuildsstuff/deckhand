# Tests

`tests/shots.sh` runs the real Openseason on a virtual 1280x720 screen with made-up system values (`--demo`, so no real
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
  PDF in it. There is also a hidden entry, an entry for Openseason itself and an id that does not exist: none of them
  may appear;
- `fake_terminal.sh`, in place of the terminal: it writes down what it was given and runs nothing.

The script presses the uConsole keypad's real key codes with xdotool (A = XF86Open, B = Cancel, Y = SunProps),
keyboard keys and mouse clicks. It goes through Home and every tile (Navigate; Talk with the comms plan written by
keyboard, a reference channel listened to, and a quick reply; Listen with the weather watch switched on and a
made-up tornado warning that the stand-in hub "hears", then Home's SITREP with the warning and without; Sense;
Kali with a preset and a search; Know with an article and a document; Power with a switch that asks first and
the brightness and speed; Apps), the quick settings and the Home button, takes 31 screenshots into `shots/` and
then checks:

- the app quits cleanly, and a second start brings the first one to the front instead of opening another;
- the right apps started, in the home folder, without Openseason's own SDL settings in their environment;
- what the stand-ins for Spectral were asked and sent, and what the terminal was given;
- every file Openseason writes is private (0600 in 0700 folders);
- the comms plan was saved as typed, in a private file;
- no coordinate, network name, address, message or line of the comms plan appears in the log;
- how much CPU it uses while it sits still.

`tests/wm.sh` runs Openseason full screen under xfwm4 (the uConsole's window manager) on a virtual 16-bit screen. It
checks that B hides it, that it stops drawing while hidden, and that a second start brings it back to the front.
It uses `xcheck.py`, which reads the window's state and presses a key with XTEST only while Openseason is the active
window.

`OPENSEASON_TEXT_SCALE=1.5 tests/shots.sh` runs the same path with the text at one and a half times its size (a
144 DPI desktop, the uConsole's): the same checks must pass, and the pictures show whether anything overlaps.

`tests/reader_check.py` checks the reader without a screen, on made-up books (`tests/make_books.py`): loose files
found by kind; the documents of a Kiwix documents book from its own list, and of a book without one; a document
copied out once to a private cache; a PDF's page count and a page drawn at a width; an EPUB's title and chapters
(scripts left out), a text file's parts; places kept in a 0600 file, capped, and forgotten; a damaged file refused
with a reason. In `shots.sh` a PDF out of a book, a documents book's list, a second page and an EPUB are read, the
places file is checked (no titles, no paths) and the log holds none of it.

`tests/term_check.py` runs Openseason's own terminal without a screen: a program's output, colours and exit status;
a command typed at a shell's prompt and not run until Enter; Ctrl+C, the arrow keys in both modes, Alt and UTF-8;
the size a program is told, and a resize; a curses program on the alternate screen; xterm's private sequences;
30000 lines going by and scrolling back; and that closing it ends the shell and what it started. In `shots.sh` the
masscan preset is typed in that terminal with a stand-in `sudo` that only writes down its words: nothing before
Enter, one line after, the shell still running after B, and gone when Openseason quits.

`tests/drive.sh` writes the flag of a drive (a helper at the controls) with an odd name in it, and checks that the
top line shows the cleaned name, that Kali's tools stay shut, that Y on Home ends the drive and removes the flag,
that Kali opens afterwards, and that a flag that has run out holds nothing.

`tests/comms_check.py` checks the comms plan without a screen: the file read back, an odd or broken file, what a
typed contact or repeater becomes, and the reference channels.

`tests/addons_check.py` checks Add-ons against `fake_github.py`, a stand-in for GitHub's releases API and its
downloads that serves releases described in a folder and writes down every request. Under a made-up root for `/opt`,
`/usr/local` and `/etc`, with a sudo that only writes down what it ran and a `dpkg-query` and `apt-get` that pretend,
it checks:

- which release is chosen: a full one before a newer pre-release, never a draft; "no release yet"; "not on GitHub
  yet"; offline; and that an answer is kept for 15 minutes unless you ask again;
- that a download is checked before anything runs, and refused when it does not match its `SHA256SUMS` or GitHub's
  digest, has no checksum, is too large, has an odd file name, or comes over plain http from GitHub itself;
- that archives reaching outside their folder, or with no `install.sh`, are refused;
- a real install: Openseason's own release, built with `packaging/make-release.sh`, installed by the terminal's script
  (with `--no-apt`); then removed, after a No and a Yes;
- Spectral set up by hand, Spectral's package installed by apt, and the apps' own packages asked of apt as a
  simulation and updated with `--only-upgrade` only.

`tests/addons.sh` drives the Add-ons screen on a virtual screen against the same stand-ins: what is here and what
GitHub has, Spectral left alone, an Orbiter download that does not match (refused), the apps' own packages, then an
update of Openseason itself that is checked, installed and restarted into. It takes nine screenshots into
`shots/addons/` and lists what GitHub was asked, what the terminal was given, what sudo ran and what apt was asked.

`tests/wins.sh` is the Open row and the Windows screen: four stand-in apps with the window classes of fixture apps,
started one at a time under a real window manager while Home is up, so the row's cards are seen at every count and the
moment the first window appears - when every row below it moves - is covered. It takes fourteen screenshots into
`shots-wins/`: Home with none, one, two, three and four windows, the Y menu on a card, the Windows screen at each of
those counts including the quadrants, and Home after switching. Then it switches with A and says which window the
desktop made active afterwards. `COMPOSITE=1 tests/wins.sh` runs a compositor as well, so the pictures are live with
Openseason in front; without one they are taken while Openseason is out of the way, which is what the cards fall back
to. `SCALE=1.5 tests/wins.sh` draws at the uConsole's text size. It also checks that no window name or title reaches
the log.

## Setting up

You need Xvfb, xdotool and Python 3.9+ (`apt install xvfb xdotool`; xfwm4 too for `wm.sh`, and openbox, xterm and
xcompmgr for `wins.sh`). Then, from the repository:

```sh
python3 -m venv venv
venv/bin/pip install pygame python-xlib pyte
tests/shots.sh                 # DEPTH=16 tests/shots.sh imitates the uConsole's 16-bit screen
tests/wm.sh
tests/wins.sh                  # COMPOSITE=1 for live pictures, SCALE=1.5 for the kit's text size
tests/drive.sh
venv/bin/python tests/comms_check.py
venv/bin/python tests/term_check.py
venv/bin/python tests/reader_check.py
venv/bin/python tests/addons_check.py
tests/addons.sh
```

`FIXTURE_ICONS=DIR tests/shots.sh` gives the made-up apps the icons in DIR (`<app id>.png` or `.svg`); without it they
get Openseason's monograms. `PYTHON=/path/to/python tests/shots.sh` uses another interpreter.
