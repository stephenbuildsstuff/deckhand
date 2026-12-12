# Deckhand

A console-style home screen and field toolkit for the ClockworkPi uConsole and other Linux cyberdecks. One D-pad
screen leads to eight tiles: **Navigate, Talk, Listen, Sense, Secure, Know, Power and Apps**. Between them they hold
the GPS and your waypoints, mesh messages, the radio receiver, what the radios hear around you, every Kali tool, an
offline library, the battery and the radios' power, and your apps. Press A to open, B to go back, Y for more.

![Deckhand's Home on a 1280x720 screen: a big seven-segment clock, battery, CPU, memory and storage gauges, eight tiles (Navigate, Talk, Listen, Sense, Secure, Know, Power, Apps) each with a live line, and a row of favourite apps, with what is playing along the top](docs/images/home.png)

Deckhand drives the other apps rather than repeating them. [Spectral](https://github.com/stephenbuildsstuff/spectral)'s
engines do the radio work (the receiver, the radar, the mesh), [Starfix](https://github.com/stephenbuildsstuff/starfix)
draws the map and [Orbiter](https://github.com/stephenbuildsstuff/orbiter) plays satellite radio; Deckhand shows them
on one screen and opens them. Its Add-ons install, update and remove those apps from their releases on GitHub. It was
made for the uConsole's 1280x720 screen, keypad and trackball, and it runs on any Linux desktop with X11.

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
<td width="50%" valign="top"><img src="docs/images/secure.png" alt="Secure: Kali's groups on the left, the tools of Reconnaissance in the middle, and masscan with its preset on the right"><br>Secure: every Kali tool, in Kali's own groups.</td>
<td width="50%" valign="top"><img src="docs/images/know.png" alt="Know: an article on water purification from an offline book, as text"><br>Know: an article from an offline book.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/power.png" alt="Power: the battery at 82 percent with about 3 hours 12 minutes left, the power drawn, CPU and storage; the AIO board's radios, brightness and speed, Wi-Fi, Bluetooth and screen off"><br>Power: the battery, the radios' power, brightness and speed.</td>
<td width="50%" valign="top"><img src="docs/images/addons.png" alt="Add-ons: Deckhand, Spectral, Orbiter and Starfix with what is installed and what GitHub has, the apps' own packages, and Deckhand's update with what is new in it"><br>Add-ons: the apps from their releases on GitHub.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/images/settings.png" alt="Quick settings over Home: Wi-Fi, Bluetooth, volume, brightness, Add-ons, screen off, restart, power off and quit"><br>Quick settings: Y on Home.</td>
<td width="50%" valign="top"><img src="docs/images/confirm.png" alt="Power asks before switching the LoRa radio off, because that cuts the mesh"><br>Anything that would cut a connection asks first.</td>
</tr>
</table>

The values in these screenshots are made up (`deckhand --demo`): the GPS route through Denver, the messages, the
receiver, the devices around, the Kali menu, the book, the releases and the apps come from the test stand-ins in
`tests/`.

## What it does

- **Home.** A seven-segment clock with the date, time zone and uptime; the battery with the time left, CPU temperature
  and load, memory and free storage; the eight tiles, each with a live line (the fix and grid square, new messages,
  what the receiver does, the tools, the books, the battery, the favourites); and your Favorites, the Xfce menu's
  own, where 1 to 9 open the first nine. Along the top: what is playing, the Wi-Fi network, Bluetooth, the volume and
  the battery.
- **Navigate**, through gpsd: the fix, coordinates, grid square, satellites, altitude, speed and heading; sunrise,
  sunset and the moon; Starfix's waypoints by distance and direction. A shows a waypoint on Starfix's map.
- **Talk**: MeshCore and Meshtastic conversations through Spectral's mesh engines, with the new messages counted. A
  replies with a quick reply ("Copy that", "On my way" and others) or one you type on the on-screen keyboard.
- **Listen**: Spectral's receiver. Its bands of channels (FM broadcast, NOAA weather, aviation, marine VHF, FRS/GMRS
  and more), scanning a band, tuning a frequency, the volume and the signal, and stopping the radio.
- **Sense**: what the radios hear around you, by kind: Bluetooth devices, Wi-Fi networks, trackers and trackers away
  from their owner, and how near the nearest one is. Counts and kinds only, never names or addresses; nothing is
  saved. A opens Spectral's radar for the details.
- **Secure**: every Kali tool, in the groups of Kali's own menu, with search. A tool opens the way Kali's menu opens
  it: in a terminal, with its help. A preset types a command at the prompt (for example, ports 1-1000 on your
  network, gently); nothing runs until you have read it and pressed Enter. Use them on systems you own or may test.
- **Know**: an offline library of Kiwix books (ZIM files: Wikipedia, WikiMed, survival and repair guides and many
  more). Search the titles, then a book's full text, and read an article as text in Deckhand. Pictures, documents and
  whole pages open in the browser through kiwix-serve, which Deckhand starts on this computer only (127.0.0.1). Books
  go in `~/.local/share/deckhand/library/`, `~/Library` or `/usr/share/kiwix`.
- **Power**: the battery and the time left, the power drawn, CPU, storage and uptime; the radios on the HackerGadgets
  AIO board (GPS, LoRa, SDR, the inside USB) on and off, through Spectral; brightness and CPU speed (Saver, Balanced,
  Full) with the power helper (see Install); Wi-Fi, Bluetooth and screen off.
- **Apps**: your Favorites first, then everything else in the menu. Y opens Add-ons.

**Deckhand asks first before anything that would cut a connection or end your session**: Wi-Fi off, Bluetooth off, a
radio off, restart and power off.

## What you need

- Linux with X11 and Python 3.9 or newer. On the uConsole, the stock Kali image works.
- For the tiles that use them (a tile without its part says what is missing):
  - [Spectral](https://github.com/stephenbuildsstuff/spectral), running, for Talk, Listen, Sense and the radio
    switches in Power;
  - gpsd for Navigate, and [Starfix](https://github.com/stephenbuildsstuff/starfix) for the waypoints and the map;
  - Kali's menu (the `kali-menu` package) for Secure;
  - `python3-libzim` and books for Know, and `kiwix-tools` for pictures and documents;
  - NetworkManager (`nmcli`) for Wi-Fi, PipeWire (`wpctl`) or PulseAudio (`pactl`) for the volume, `rfkill` for
    Bluetooth, and `playerctl` for media players other than Orbiter.

## Install

```sh
git clone https://github.com/stephenbuildsstuff/deckhand
cd deckhand
sudo ./install.sh
```

Or take the newest `deckhand-<version>.tar.gz` from [Releases](https://github.com/stephenbuildsstuff/deckhand/releases)
(check it against the release's `SHA256SUMS`), unpack it and run `sudo ./install.sh` in its folder.

The installer adds `python3-pygame`, `python3-venv` and `fonts-dejavu-core` from apt. It puts Deckhand in
`/opt/deckhand` with its own Python environment, and adds `deckhand` to `/usr/local/bin` and a menu entry. Update from
Deckhand's Add-ons (below), or with `git pull` and the same command. `sudo ./install.sh --uninstall` removes it.
`sudo ./install.sh --power-helper USER` also lets USER set the screen brightness and CPU speed from Deckhand: a small
root helper that accepts only those values, and a sudo rule for that one file. An update keeps a helper that is there.

Nothing starts at login. Open Deckhand from the menu or run `deckhand`. Opening it again while it runs brings the
running one to the front. If you want it as your start screen, copy its menu entry into your autostart folder:

```sh
mkdir -p ~/.config/autostart && cp /usr/local/share/applications/deckhand.desktop ~/.config/autostart/
```

**A Home button.** `deckhand --home` brings Deckhand to the front at Home from anywhere, closing whatever is open in
it, and starts it when it is not running. Give it a key in your desktop's keyboard shortcuts (in Xfce: Settings >
Keyboard > Application Shortcuts).

## Add-ons

Add-ons (quick settings, or Y on the Apps screen) installs, updates and removes the apps Deckhand is made to drive,
from their tagged releases on GitHub: [Spectral](https://github.com/stephenbuildsstuff/spectral),
[Orbiter](https://github.com/stephenbuildsstuff/orbiter), [Starfix](https://github.com/stephenbuildsstuff/starfix)
and Deckhand itself. It shows what is installed, the newest release (a full release before a pre-release) and what is
new in it.

- **Nothing is installed without a check.** A release must carry a `SHA256SUMS` file that lists its file, or GitHub's
  own digest of it, and the download must match every checksum there is. Otherwise nothing runs, and the screen says
  why. Archives are unpacked with Python's safe filter: nothing outside its folder, no links out, no devices.
- **The app's own installer does the work**, in a terminal, under sudo: you see each step, apt shows what it would add
  and asks, and sudo asks for your password if it needs one. Deckhand never runs anything as root and never sees a
  password. Removing lists what goes (the same files the app's `--uninstall` removes) and asks once more; each user's
  own files stay.
- **Spectral** is a Debian package; its own signed apt repository keeps it up to date once it is installed. A Spectral
  that was set up by hand, without the package, is shown as such and left alone.
- **The apps' own packages.** The system packages the installed apps use (pygame, mpv, kiwix-tools and so on), with
  the updates apt's lists have for them. Updating them refreshes apt's lists, then upgrades only those packages, with
  apt's own plan and question: never a full system upgrade.
- **Deckhand itself.** After an update, Deckhand offers to restart into the new version. It first checks that the new
  one starts; if it does not, the running one carries on.

GitHub is asked only when you open Add-ons (or ask again with Y), and an answer is kept for 15 minutes: GitHub allows
60 questions an hour without an account.

A release for Add-ons is `<app>-<version>.tar.gz` (one top folder with `install.sh` in it) and `SHA256SUMS`.
`packaging/make-release.sh [TREE]` builds both for Deckhand, Orbiter or Starfix; it publishes nothing and prints the
`gh release create` command to run when it is time.

## Controls

| uConsole keypad | Keyboard | What it does |
|---|---|---|
| D-pad | Arrow keys | Move |
| A | Enter | Open, choose |
| B | Esc | Back; on Home, hide Deckhand (open it again from the menu or the taskbar) |
| Y | Tab | More: what you can do with what is in focus; on Home, quick settings |
| | 1 to 9 | Open the first nine favourites |
| | Q | Quit |

The trackball works too: click a tile or a row, and scroll to move. Text, such as a search or a message, is typed on
the keyboard or on Deckhand's own on-screen keyboard.

## Settings

`~/.config/deckhand/settings.json` (create it if you want to change something):

```json
{
  "apps": ["spectral", "orbiter", "starfix", "org.xfce.mousepad"],
  "clock24": true,
  "units": "metric",
  "hide_after_launch": true,
  "gpsd": "127.0.0.1:2947"
}
```

- `apps`: desktop-file ids (the file names in `/usr/share/applications` without `.desktop`). Empty means the Xfce
  menu's Favorites, or a built-in list without Xfce.
- `clock24` and `units`: leave them out to follow your system's language settings.
- `hide_after_launch`: hide Deckhand when it opens an app.

## Privacy

Deckhand sends nothing over any network, except when you open Add-ons: then it asks GitHub for the apps' releases,
and downloads the one you choose to install. Everything else stays on the computer:

- Spectral's engines are asked on this computer only (127.0.0.1 and their own sockets). Sense shows kinds and counts,
  never a name or an address; Talk shows the messages Spectral's mesh engines hold.
- Orbiter's `now.json` gives the channel and the track, nothing about its login.
- The library server answers on 127.0.0.1 only, and nothing about what you search or read is written down.
- A Secure preset only types a command; you read it and press Enter.

Its log, `~/.local/state/deckhand/deckhand.log`, records events such as "launch: orbiter" and "gps: fix (3D)". It never
records a position, a network name, an address, a message, or what was searched. Its files are readable by you alone.

## Tests

`tests/shots.sh` runs the real Deckhand on a virtual screen through every tile, against stand-ins for gpsd, Spectral's
page server and mesh engines, an Orbiter that is playing, a small Kali menu, a made-up book and made-up apps. It
presses the uConsole keypad's key codes and clicks with the mouse. `tests/wm.sh` checks it under xfwm4, and
`tests/addons_check.py` and `tests/addons.sh` check Add-ons against a stand-in for GitHub. See
[tests/README.md](tests/README.md).

## Licence

Deckhand is free software: GPL-3.0-or-later. See [LICENSE](LICENSE). Copyright (C) 2026 Stephen Paul. Third-party
parts are listed in [THIRD_PARTY.md](THIRD_PARTY.md).
