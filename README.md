# Openseason

**A Kali control center for the ClockworkPi uConsole.** One D-pad screen runs the deck: every Kali tool in Kali's
own groups, the windows you have open with a live picture of each, the GPS and your waypoints, mesh messages and
your comms plan, the radio receiver with a weather-alert watch, what the radios hear around you, an offline
library, the battery and the radios' power, and your apps. Press A to open, B to go back, Y for more.

It is built to work with nothing behind it - no phone, no cell network, no internet. Home opens on a **SITREP**:
power, comms, weather, position and what is around you, each with a light. Under it the deck's eight tiles:
**Navigate, Talk, Listen, Sense, Kali, Know, Power and Apps**. It was made for the uConsole's 1280x720 screen,
keypad and trackball, and it runs on any Linux desktop with X11.

> **Alpha.** Openseason changes week to week and is proved on one machine: the author's uConsole running Kali.
> Expect rough edges, and read [Install](#install) before putting it on a deck you depend on.

![Openseason's Home on the author's uConsole: a seven-segment clock with the date and uptime, the SITREP panel, the deck's eight tiles each with a live line, and under them the four windows that are open - a terminal, Orbiter, Starfix and Spectral - each a card with a picture of what it is showing, how long it has been running and what it is costing the machine](docs/images/home.png)

Press Y on a card for every open window at once, as large as the screen allows - one fills it, two sit side by
side, four make quadrants:

![The Windows screen on the author's uConsole: four cards in quadrants, a terminal running a remote support session, Orbiter and Starfix hidden and showing their icons, and Spectral's own window with its grid of cards, each with the program's processor and memory use](docs/images/windows.png)

Those two are the real thing, on the machine this is written on. Everything below is the test stand-ins, so no
real position, network or message is in them.

![Home with a tornado warning in force: the SITREP says act now, the weather line and the top bar are red with the warning and when it ends](docs/images/alert.png)

The warning above is made up. A real one is read off NOAA Weather Radio by the weather watch: no internet involved.

Openseason was called Deckhand up to version 0.4. Installing it over Deckhand takes Deckhand's place: your settings,
favourites and comms plan move with it the first time you open it, and the old `deckhand` command still opens it.

Openseason drives the other apps rather than repeating them. [Spectral](https://github.com/stephenbuildsstuff/spectral)'s
engines do the radio work (the receiver, the radar, the mesh), [Starfix](https://github.com/stephenbuildsstuff/starfix)
draws the map and [Orbiter](https://github.com/stephenbuildsstuff/orbiter) plays satellite radio; Openseason shows them
on one screen, opens them, and switches between them. Its Add-ons install, update and remove those apps from their
releases on GitHub.

## Screenshots

<table>
<tr>
<td width="50%" valign="top"><img src="docs/images/navigate.png" alt="Navigate: a 3D fix with coordinates, grid square, satellites, altitude, speed and heading, sunrise, sunset and the moon on the left; waypoints by distance and direction on the right"><br>Navigate: the fix, the sun and moon, waypoints by distance.</td>
<td width="50%" valign="top"><img src="docs/images/talk.png" alt="Talk: three mesh conversations, Meshtastic LongFast with one new message and MeshCore Public with two, and the open conversation on the right"><br>Talk: MeshCore and Meshtastic conversations.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/listen.png" alt="Listen: bands on the left (FM broadcast, NOAA weather, aviation, marine VHF, FRS/GMRS), and the receiver on 162.400 MHz NFM, NOAA weather channel 1, with its signal meter"><br>Listen: Spectral's receiver, by band.</td>
<td width="50%" valign="top"><img src="docs/images/sense.png" alt="Sense: counts of Bluetooth devices, Wi-Fi networks, trackers and trackers away from their owner, the nearest tracker about 5 feet away, and the kinds of device heard"><br>Sense: what is around, by kind. No names, no addresses.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/weather.png" alt="Listen with the weather watch on: one alert in force, a tornado warning for two counties until 2:47 PM from the National Weather Service, and an older weekly test under Heard before"><br>The weather watch: alerts read off NOAA Weather Radio.</td>
<td width="50%" valign="top"><img src="docs/images/comms.png" alt="The comms plan: Primary, Alternate, Contingency and Emergency with check-in times, contacts and repeaters on the left, and the reference channel FRS 3 on 462.6125 MHz with who may transmit on the right"><br>The comms plan: PACE, contacts, repeaters, and the channels worth knowing.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/kali.png" alt="Kali: Kali's groups on the left, the tools of Reconnaissance in the middle, and masscan with its preset on the right"><br>Kali: every Kali tool, in Kali's own groups.</td>
<td width="50%" valign="top"><img src="docs/images/terminal.png" alt="Openseason's own terminal, opened from the Kali tile: a shell prompt with a masscan command typed and not yet run, and the hints A enter, B leave it running, Y more"><br>Kali's tools run in Openseason's own terminal. A preset is typed, never run for you.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/know.png" alt="Know: an article on water purification from an offline book, as text"><br>Know: an article from an offline book.</td>
<td width="50%" valign="top"><img src="docs/images/reader.png" alt="The reader: a page of a PDF out of an offline book, drawn to the screen, with the page number and the keys to turn pages"><br>Documents and EPUBs open in Openseason's own reader.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/power.png" alt="Power: the battery at 82 percent with about 3 hours 12 minutes left, the power drawn, CPU and storage; the AIO board's radios, brightness and speed, Wi-Fi, Bluetooth and screen off"><br>Power: the battery, the radios' power, brightness and speed.</td>
<td width="50%" valign="top"><img src="docs/images/addons.png" alt="Add-ons: Openseason, Spectral, Orbiter and Starfix with what is installed and what GitHub has, the apps' own packages, and Openseason's update with what is new in it"><br>Add-ons: the apps from their releases on GitHub.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/settings.png" alt="Quick settings over Home: Wi-Fi, Bluetooth, volume, brightness, Add-ons, screen off, restart, power off and quit"><br>Quick settings: Y on Home.</td>
<td width="50%" valign="top"><img src="docs/images/confirm.png" alt="Power asks before switching the LoRa radio off, because that cuts the mesh"><br>Anything that would cut a connection asks first.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/apps.png" alt="The Apps page: tiles with icons in sections - what you opened last, your Favorites, then everything else in the menu - with the first nine numbered"><br>Apps: everything you can start. What is already open says so, and A switches to it.</td>
<td width="50%" valign="top"><img src="docs/images/search.png" alt="The Apps page searching for term: three tiles found, Terminal, uxterm and xterm"><br>Y searches by name, by what it is for, or by its id.</td>
</tr>
</table>

Apart from the first two, the values in these screenshots are made up (`openseason --demo`): the GPS route through
Denver, the messages, the receiver, the devices around, the Kali menu, the book, the releases and the apps come from
the test stand-ins in `tests/`.

## What it does

- **Home.** A seven-segment clock with the date, time zone and uptime, and the **SITREP**: five lines, each with a
  light (green is fine, amber wants a look, red wants you now, hollow is not watching).
  - *Power*: the battery and the time left.
  - *Comms*: which mesh radios are on air, and new messages.
  - *Weather*: the weather watch, or the alert in force and when it ends.
  - *Position*: the fix and your grid square.
  - *Around*: trackers away from their owner, from Sense's last look.

  Then the **deck**: the eight tiles, each with a live line, as two rows of four while nothing is open and one row
  of eight when something is. And, while anything is open, **the windows**: one card each, filled by a picture of
  what it is showing. A switches to one and Openseason stands out of the way, 1 to 4 switch straight to a card, and
  Y is what else can be done with it. The cards share the line, so the fewer there are the larger they get, and
  where a card is a different shape from the window the room beside the picture is used for what the window is and
  what it is doing: its name, how long the program has been running, and either the app's own state - what Orbiter
  is playing, what Spectral is tuned to - or what it is costing the machine: the processor and memory of the
  program and everything it started, with the last minute of its load. Your apps are not on Home: they are behind
  the Apps tile, which is where they belong.
- **Apps**: everything you can start, as a page of tiles - what you opened last, then your Favorites, then the
  whole menu. An app that is already open says so, and A switches to it instead of starting a second copy. Y
  searches by name, by what it is for, or by its id; 1 to 9 open the first nine.
- **Windows**, from Y on a card or from the quick settings: every open window at once, as large as the screen
  allows. The arrangement follows how many there are - one fills the screen, two sit side by side, four make
  quadrants - so none of the screen is left empty. A switches, Y closes.
  The top bar shows an alert in force on every screen, else what is playing, with the Wi-Fi network, Bluetooth, the
  volume and the battery.
- **Navigate**, through gpsd: the fix, coordinates, grid square, satellites, altitude, speed and heading; sunrise,
  sunset and the moon; Starfix's waypoints by distance and direction. A shows a waypoint on Starfix's map.
- **Talk**: MeshCore and Meshtastic conversations through Spectral's mesh engines, with the new messages counted. A
  replies with a quick reply ("Copy that", "On my way" and others) or one you type on the on-screen keyboard.
  Openseason never sends a position.
  - **The comms plan** sits on top of the list. Your PACE plan (Primary, Alternate, Contingency, Emergency: four
    ways to reach each other, tried in that order), check-in times, contacts and your repeaters, written with the
    keyboard and kept in a file only you can read. And a reference of the channels worth knowing in the United
    States (NOAA weather, FRS, MURS, CB, GMRS, the ham calling frequencies and emergency nets, marine 16, the air
    emergency frequency) with who may transmit on each. A on a channel tunes the receiver to it: Openseason listens,
    it does not transmit.
- **Listen**: Spectral's receiver. Its bands of channels (FM broadcast, NOAA weather, aviation, marine VHF, FRS/GMRS
  and more), scanning a band, tuning a frequency, the volume and the signal, and stopping the radio.
  - **The weather watch.** Switched on, the receiver stays on a NOAA Weather Radio channel and the alert bursts in
    its sound are read (SAME, the code weather radios use): tornado, flood and winter storm warnings, watches,
    evacuations, and the weekly test that proves it is listening. An alert shows in the SITREP, on every screen's
    top bar and as a desktop notice over whatever app is open, with the counties' state, the station and when it
    ends. It is one receiver: tune it elsewhere and the watch waits, and says so. It needs Spectral 0.3 or newer.
- **Sense**: what the radios hear around you, by kind: Bluetooth devices, Wi-Fi networks, trackers and trackers away
  from their owner, and how near the nearest one is. Counts and kinds only, never names or addresses; nothing is
  saved. A opens Spectral's radar for the details.
- **Kali**: every Kali tool, in the groups of Kali's own menu, with search. A terminal tool opens here, in
  Openseason's own terminal, the way Kali's menu opens it: its help, then a shell. A preset types a command at the
  prompt (for example, ports 1-1000 on your network, gently); nothing runs until you have read it and pressed Enter.
  The keyboard is the program's; the keypad's A is Enter, B leaves the terminal with its program still running (up
  to four at once: Kali's tile counts them, Y in Kali lists them) and Y scrolls back, sends Ctrl+C or ends it.
  A sudo prompt appears in the box and you type the password there. Tools with windows of their own still open
  outside Openseason, and the list says which. Use them on systems you own or may test.
- **Know**: an offline library and a reader. Kiwix books (ZIM files: Wikipedia, WikiMed, survival and repair guides
  and many more): search the titles, then a book's full text, and read an article as text. **The reader** opens PDF
  documents page by page (Up and Down scroll and turn the page, A changes the zoom, Y has a dark page for the night
  and "go to page"), and EPUB, text and Markdown books as flowing text (A changes the text size, Y has the
  contents). It reads your own files, and the documents inside Kiwix's document libraries, which it lists by title
  and author. A book opens where you left it. Pictures and whole pages still open in the browser through
  kiwix-serve, which Openseason starts on this computer only (127.0.0.1). Books go in
  `~/.local/share/openseason/library/`, `~/Library`, `~/Books` or `/usr/share/kiwix`.
- **Power**: the battery and the time left, the power drawn, CPU, storage and uptime; the radios on the HackerGadgets
  AIO board (GPS, LoRa, SDR, the inside USB) on and off, through Spectral; brightness and CPU speed (Saver, Balanced,
  Full) with the power helper (see Install); Wi-Fi, Bluetooth and screen off.
- **Apps**: a page of tiles - what you opened last, your Favorites, then everything else in the menu. What is
  already open says so, and A switches to it. Y searches, and opens Add-ons.

**Openseason asks first before anything that would cut a connection or end your session**: Wi-Fi off, Bluetooth off, a
radio off, restart and power off.

## What you need

- Linux with X11 and Python 3.9 or newer. On the uConsole, the stock Kali image works.
- For the tiles that use them (a tile without its part says what is missing):
  - [Spectral](https://github.com/stephenbuildsstuff/spectral), running, for Talk, Listen, Sense and the radio
    switches in Power (0.3 or newer for the weather watch);
  - gpsd for Navigate, and [Starfix](https://github.com/stephenbuildsstuff/starfix) for the waypoints and the map;
  - Kali's menu (the `kali-menu` package) for Kali;
  - `python3-libzim` and books for Know, `poppler-utils` for PDF pages in the reader, and `kiwix-tools` for
    pictures and whole pages in the browser;
  - NetworkManager (`nmcli`) for Wi-Fi, PipeWire (`wpctl`) or PulseAudio (`pactl`) for the volume, `rfkill` for
    Bluetooth, and `playerctl` for media players other than Orbiter.

## Install

```sh
git clone https://github.com/stephenbuildsstuff/openseason
cd openseason
sudo ./install.sh
```

Or take the newest `openseason-<version>.tar.gz` from [Releases](https://github.com/stephenbuildsstuff/openseason/releases)
(check it against the release's `SHA256SUMS`), unpack it and run `sudo ./install.sh` in its folder.

The installer adds `python3-pygame`, `python3-venv` and `fonts-dejavu-core` from apt. It puts Openseason in
`/opt/openseason` with its own Python environment, and adds `openseason` to `/usr/local/bin` and a menu entry. Update from
Openseason's Add-ons (below), or with `git pull` and the same command. `sudo ./install.sh --uninstall` removes it.
`sudo ./install.sh --power-helper USER` also lets USER set the screen brightness and CPU speed from Openseason: a small
root helper that accepts only those values, and a sudo rule for that one file. An update keeps a helper that is there.

Nothing starts at login. Open Openseason from the menu or run `openseason`. Opening it again while it runs brings the
running one to the front. If you want it as your start screen, copy its menu entry into your autostart folder:

```sh
mkdir -p ~/.config/autostart && cp /usr/local/share/applications/openseason.desktop ~/.config/autostart/
```

**A Home button.** `openseason --home` brings Openseason to the front at Home from anywhere, closing whatever is open in
it, and starts it when it is not running. Give it a key in your desktop's keyboard shortcuts (in Xfce: Settings >
Keyboard > Application Shortcuts).

## Add-ons

Add-ons (quick settings, or Y on the Apps screen) installs, updates and removes the apps Openseason is made to drive,
from their tagged releases on GitHub: [Spectral](https://github.com/stephenbuildsstuff/spectral),
[Orbiter](https://github.com/stephenbuildsstuff/orbiter), [Starfix](https://github.com/stephenbuildsstuff/starfix)
and Openseason itself. It shows what is installed, the newest release (a full release before a pre-release) and what is
new in it.

- **Nothing is installed without a check.** A release must carry a `SHA256SUMS` file that lists its file, or GitHub's
  own digest of it, and the download must match every checksum there is. Otherwise nothing runs, and the screen says
  why. Archives are unpacked with Python's safe filter: nothing outside its folder, no links out, no devices.
- **The app's own installer does the work**, in a terminal, under sudo: you see each step, apt shows what it would add
  and asks, and sudo asks for your password if it needs one. Openseason never runs anything as root and never sees a
  password. Removing lists what goes (the same files the app's `--uninstall` removes) and asks once more; each user's
  own files stay.
- **Spectral** is a Debian package; its own signed apt repository keeps it up to date once it is installed. A Spectral
  that was set up by hand, without the package, is shown as such and left alone.
- **The apps' own packages.** The system packages the installed apps use (pygame, mpv, kiwix-tools and so on), with
  the updates apt's lists have for them. Updating them refreshes apt's lists, then upgrades only those packages, with
  apt's own plan and question: never a full system upgrade.
- **Openseason itself.** After an update, Openseason offers to restart into the new version. It first checks that the new
  one starts; if it does not, the running one carries on.

GitHub is asked only when you open Add-ons (or ask again with Y), and an answer is kept for 15 minutes: GitHub allows
60 questions an hour without an account.

A release for Add-ons is `<app>-<version>.tar.gz` (one top folder with `install.sh` in it) and `SHA256SUMS`.
`packaging/make-release.sh [TREE]` builds both for Openseason, Orbiter or Starfix; it publishes nothing and prints the
`gh release create` command to run when it is time.

## Controls

| uConsole keypad | Keyboard | What it does |
|---|---|---|
| D-pad | Arrow keys | Move |
| A | Enter | Open, choose |
| B | Esc | Back; on Home, hide Openseason |
| Y | Tab | More: what you can do with what is in focus; on Home, quick settings |
| | Esc, from any program | Come back to Openseason |
| | 1 to 4 | Switch to that open window |
| | Q | Quit |

The trackball works too: click a tile or a row, and scroll to move. Text, such as a search or a message, is typed on
the keyboard or on Openseason's own on-screen keyboard.

## Settings

`~/.config/openseason/settings.json` (create it if you want to change something):

```json
{
  "apps": ["spectral", "orbiter", "starfix", "org.xfce.mousepad"],
  "clock24": true,
  "units": "metric",
  "hide_after_launch": true,
  "gpsd": "127.0.0.1:2947"
}
```

- `apps`: desktop-file ids (the file names in `/usr/share/applications` without `.desktop`), the Favorites the
  Apps page offers first. Empty means the Xfce menu's Favorites, or a built-in list without Xfce.
- `clock24` and `units`: leave them out to follow your system's language settings.
- `hide_after_launch`: hide Openseason when it opens an app.
- `escape_home`: Escape, pressed in any program, comes back to Openseason. It is taken on the whole desktop, so
  while Openseason is out of the way that key does not reach the program you are using (the keypad's own B sends
  Cancel, not Escape, so it still does). Set it to `false` to leave Escape alone.
- `kali_terminal`: `"desktop"` opens Kali's tools in the desktop's terminal window instead of Openseason's own.
- `reader_remember`: `false` and the reader keeps no place in any book.
- `text_scale`: how large the text is. Leave it out and Openseason follows your desktop's DPI (the X resource
  `Xft.dpi`, which Xfce, GNOME and KDE set from their "DPI" or "scale" setting): at 144 DPI the text is one and a
  half times as large, as in the programs beside it, and lists show fewer, taller rows. Or give a number from 1
  to 2. `OPENSEASON_TEXT_SCALE` in the environment overrides both.

## Privacy

Openseason sends nothing over any network, except when you open Add-ons: then it asks GitHub for the apps' releases,
and downloads the one you choose to install. Everything else stays on the computer:

- Spectral's engines are asked on this computer only (127.0.0.1 and their own sockets). Sense shows kinds and counts,
  never a name or an address; Talk shows the messages Spectral's mesh engines hold.
- Orbiter's `now.json` gives the channel and the track, nothing about its login.
- Your comms plan (`~/.config/openseason/comms.json`) is readable by you alone and never written to the log.
- A weather alert is public: its event code goes in the log ("alert: TOR"), and a desktop notice is shown.
- The library server answers on 127.0.0.1 only, and nothing about what you search is written down.
- The reader keeps one thing: your place in each book (a page or a part, under a code made from the file's
  location, with no title), in `~/.local/state/openseason/reading.json`, readable by you alone, so a book opens where
  you left it. `"reader_remember": false` in the settings keeps nothing, and Y in the reader forgets them all.
  A document read out of a Kiwix book is copied to `~/.cache/openseason/reader/` (yours alone, the oldest cleared
  past 400 MB). None of it goes in the log.
- A Kali preset only types a command; you read it and press Enter.
- Openseason's terminal keeps what it shows in memory only, for as long as it is open. Nothing typed into it and
  nothing a program prints there is ever written to the log or to a file by Openseason; the log has only "secure:
  opened nmap". Quitting Openseason hangs up its terminals, as closing a terminal window does.

Its log, `~/.local/state/openseason/openseason.log`, records events such as "launch: orbiter" and "gps: fix (3D)". It never
records a position, a network name, an address, a message, or what was searched. Its files are readable by you alone.

## A helper at the controls

If you let someone operate Openseason from afar (a "drive"), your own helper program says so by writing
`/run/digitalis/deck-drive/flag` as `{"until": <seconds>, "by": "<name>"}`. While that file is in force Openseason:

- shows "\* NAME IS OPERATING UNTIL HH:MM" on every screen's top line;
- keeps the things with consequences in your hands: opening apps, Kali's tools, sending on the mesh, the radios'
  power, Wi-Fi and Bluetooth, the screen, restart and power off, Add-ons, and quitting;
- lets you end it at once: Y on Home, first row.

Openseason ships no such helper and opens no way in: without the file nothing changes, and the file is gone at restart.

## Tests

`tests/shots.sh` runs the real Openseason on a virtual screen through every tile, against stand-ins for gpsd, Spectral's
page server and mesh engines, an Orbiter that is playing, a small Kali menu, a made-up book and made-up apps. It
presses the uConsole keypad's key codes and clicks with the mouse. `tests/wm.sh` checks it under xfwm4, and
`tests/comms_check.py` checks the comms plan's file and channels, `tests/reader_check.py` checks the reader's files (PDF pages, EPUB, text, the documents in a Kiwix book, the
places kept), `tests/term_check.py` checks Openseason's own
terminal (programs on a pseudo-terminal: colours, keys, a curses program, a flood, a clean end), `tests/drive.sh` checks what is held while a
helper operates it, and `tests/addons_check.py` and `tests/addons.sh`
check Add-ons against a stand-in for GitHub. See
[tests/README.md](tests/README.md).

## Names

Kali Linux is a trademark of OffSec Services Limited. Openseason is not made, endorsed or supported by OffSec: its
Kali tile only lists and opens the tools that Kali's own menu already has on your system.

## Licence

Openseason is free software: GPL-3.0-or-later. See [LICENSE](LICENSE). Copyright (C) 2026 Stephen Paul. Third-party
parts are listed in [THIRD_PARTY.md](THIRD_PARTY.md).
