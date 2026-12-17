# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The apps on the deck: .desktop entries (the freedesktop.org standard every Linux menu uses), their icons, and
starting them. The row follows the Xfce menu's Favorites when there are any, else Openseason's own list."""

import configparser
import glob
import os
import re
import shlex
import shutil
import subprocess

DEFAULT_IDS = ["spectral", "orbiter", "starfix", "xfce4-terminal-emulator", "qterminal", "kali-terminal",
               "org.gnome.Terminal", "xfce4-file-manager", "thunar", "org.gnome.Nautilus", "xfce4-web-browser",
               "firefox-esr", "firefox", "chromium", "org.xfce.mousepad", "xfce4-taskmanager", "htop"]
SELF_IDS = {"openseason"}
FIELD_CODES = {"%f", "%F", "%u", "%U", "%d", "%D", "%n", "%N", "%i", "%c", "%k", "%v", "%m"}
THEMES = ["Flat-Remix-Blue-Dark", "Papirus-Dark", "Papirus", "Adwaita", "breeze", "Humanity", "hicolor"]


def data_dirs():
    home = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    sys_dirs = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    return list(dict.fromkeys([home] + [d for d in sys_dirs if d]))


class Entry:
    __slots__ = ("id", "name", "exec", "icon", "terminal", "path", "comment", "workdir")

    def __init__(self, id_, name, exe, icon, terminal, path, comment, workdir=None):
        self.id, self.name, self.exec, self.icon = id_, name, exe, icon
        self.terminal, self.path, self.comment, self.workdir = terminal, path, comment, workdir


def find_desktop(desktop_id):
    if not desktop_id.endswith(".desktop"):
        desktop_id += ".desktop"
    for d in data_dirs():
        p = os.path.join(d, "applications", desktop_id)
        if os.path.isfile(p):
            return p
    return None


def load(desktop_id):
    path = find_desktop(desktop_id)
    if not path:
        return None
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            cp.read_file(f)
        e = cp["Desktop Entry"]
    except (OSError, KeyError, configparser.Error):
        return None
    if e.get("Type", "Application") != "Application" or e.get("Hidden", "").lower() == "true" or not e.get("Exec"):
        return None
    try_exec = e.get("TryExec")
    if try_exec and not (shutil.which(try_exec) or os.access(try_exec, os.X_OK)):
        return None
    name = e.get("Name") or os.path.basename(path)[:-8]
    return Entry(os.path.basename(path)[:-8], name, e.get("Exec"), e.get("Icon"),
                 e.get("Terminal", "").lower() == "true", path, e.get("Comment") or e.get("GenericName") or "",
                 e.get("Path") or None)


def _xfconf(channel, prop):
    if not shutil.which("xfconf-query"):
        return None
    try:
        r = subprocess.run(["xfconf-query", "-c", channel, "-p", prop], capture_output=True, text=True, timeout=3)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def xfce_favorites():
    """The whisker menu's Favorites, in order (Xfce only)."""
    if not shutil.which("xfconf-query"):
        return []
    try:
        r = subprocess.run(["xfconf-query", "-c", "xfce4-panel", "-l", "-v"], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return []
    plugin = None
    for ln in r.stdout.splitlines():
        parts = ln.split()
        if len(parts) >= 2 and parts[1] == "whiskermenu" and parts[0].startswith("/plugins/plugin-"):
            plugin = parts[0]
            break
    if not plugin:
        return []
    out = _xfconf("xfce4-panel", plugin + "/favorites") or ""
    return [ln.strip()[:-8] for ln in out.splitlines() if ln.strip().endswith(".desktop")]


def app_list(configured):
    ids = list(configured or []) or xfce_favorites()
    if not ids:
        ids = DEFAULT_IDS
    out, seen = [], set()
    for i in ids:
        if i in SELF_IDS:
            continue
        e = load(i)
        if e and e.path not in seen and e.id not in SELF_IDS:
            seen.add(e.path)
            out.append(e)
    return out


def argv_of(entry):
    try:
        parts = shlex.split(entry.exec)
    except ValueError:
        return None
    argv = []
    for p in parts:
        if p in FIELD_CODES:
            continue
        argv.append(p.replace("%%", "%"))
    if not argv:
        return None
    if entry.terminal:
        term = shutil.which("x-terminal-emulator") or shutil.which("xfce4-terminal") or shutil.which("xterm")
        if term:
            argv = [term, "-e"] + argv
    return argv


def launch(entry, env=None):
    argv = argv_of(entry)
    if not argv:
        return False
    cwd = entry.workdir if entry.workdir and os.path.isdir(entry.workdir) else os.path.expanduser("~")
    try:
        subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


# --------------------------------------------------------------------------- icons
_themes = []


def themes():
    """The desktop's icon theme first (Xfce's setting) and what it inherits, then common themes, then hicolor."""
    if not _themes:
        first = (_xfconf("xsettings", "/Net/IconThemeName") or "").strip()
        names = [first] if first else []
        i = 0
        while i < len(names) and i < 8:          # follow Inherits= from the desktop's theme
            for d in data_dirs():
                idx = os.path.join(d, "icons", names[i], "index.theme")
                if os.path.isfile(idx):
                    try:
                        with open(idx, encoding="utf-8", errors="replace") as f:
                            m = re.search(r"^Inherits\s*=\s*(.+)$", f.read(), re.M)
                        if m:
                            names += [x.strip() for x in m.group(1).split(",") if x.strip()]
                    except OSError:
                        pass
                    break
            i += 1
        _themes.extend(dict.fromkeys(names + THEMES))
    return _themes


def _score(path):
    if path.endswith(".svg"):
        return 0 if "symbolic" in path else 1000
    sizes = [int(x) for x in re.findall(r"/(\d+)(?:x\d+)?(?:@\d+x?)?/", path)] or [48]
    s = max(sizes)
    return s if s >= 48 else s // 2


def icon_path(name):
    """A file for an icon name (absolute paths are used as they are): the best match in the first theme that has
    it, scalable SVG before the largest PNG."""
    if not name:
        return None
    if os.path.isabs(name):
        return name if os.path.isfile(name) else None
    name = re.sub(r"\.(png|svg|xpm)$", "", name)
    for theme in themes():
        hits = []
        for d in data_dirs():
            base = os.path.join(d, "icons", theme)
            if not os.path.isdir(base):
                continue
            for pat in ("*/apps/%s.svg", "*/apps/%s.png", "apps/*/%s.svg", "apps/*/%s.png"):
                hits += glob.glob(os.path.join(glob.escape(base), pat % glob.escape(name)))
        hits = [h for h in hits if _score(h) > 0]
        if hits:
            return max(hits, key=_score)
    for d in data_dirs():
        for ext in (".svg", ".png"):
            p = os.path.join(d, "pixmaps", name + ext)
            if os.path.isfile(p):
                return p
    return None
