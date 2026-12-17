# Third-party software

Openseason's own code is GPL-3.0-or-later. It uses the following. None of it is copied into this repository.

| What | Licence | How Openseason gets it |
|---|---|---|
| [pygame](https://www.pygame.org) | LGPL-2.1 | apt (`python3-pygame`), or pip if the system has none |
| [python-xlib](https://github.com/python-xlib/python-xlib) | LGPL-2.1-or-later | pip (`requirements.txt`) |
| DejaVu Sans Mono | DejaVu Fonts licence (free, based on the Bitstream Vera licence) | apt (`fonts-dejavu-core`); read from the system |
| [gpsd](https://gpsd.io) | BSD-2-Clause | your system, optional; Openseason reads it over its socket |
| [python-libzim](https://github.com/openzim/python-libzim) | GPL-3.0-or-later | apt (`python3-libzim`), optional: Know reads the books with it |
| [kiwix-tools](https://github.com/kiwix/kiwix-tools) (`kiwix-serve`) | GPL-3.0-or-later | apt, optional: Know runs it on 127.0.0.1 for pictures and documents |
| NetworkManager (`nmcli`), PipeWire (`wpctl`) or PulseAudio (`pactl`), util-linux (`rfkill`), BlueZ (`bluetoothctl`), [playerctl](https://github.com/altdesktop/playerctl), xfconf (`xfconf-query`), xset, Kali's menu (`kali-menu`) | each under its own licence | your system, optional; Openseason runs them as programs |

App icons come from the icon theme installed on your system. Openseason draws its own icon, its clock and its gauges in
code.
