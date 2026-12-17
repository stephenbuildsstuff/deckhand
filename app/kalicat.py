# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Every Kali tool, as Kali's own menu arranges them.

Read from the menu Kali installs (kali-menu): the tree in /etc/xdg/menus/applications-merged/kali-applications.menu,
the group names in /usr/share/desktop-directories/kali-*.directory and the tools' own .desktop entries (Categories
kali-...). A tool opens the way Kali's menu opens it: in a terminal, through Kali's exec-in-shell, which shows the
tool's help and leaves a shell. A preset only TYPES a command at the prompt (see presets.py): nothing runs until the
person reads it and presses Enter.
"""

import configparser
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

import apps as A

MENU_FILE = os.environ.get("OPENSEASON_KALI_MENU") or "/etc/xdg/menus/applications-merged/kali-applications.menu"
EXEC_IN_SHELL = "/usr/share/kali-menu/exec-in-shell"
# words in front of the program a menu command runs: "pkexec legion" runs legion (its summary is legion's, not pkexec's)
WRAPPERS = {"sudo", "pkexec", "gksu", "gksudo", "kdesu", "kdesudo", "su-to-root", "env", "sh", "bash", "zsh", "exec",
            "nohup", "-c"}
ROOT_WORDS = {"sudo", "pkexec", "gksu", "gksudo", "kdesu", "kdesudo", "su-to-root"}


class Tool:
    __slots__ = ("id", "name", "cmd", "binary", "icon", "cats", "desc", "terminal", "path", "installer", "root")

    def __init__(self, id_, name, cmd, binary, icon, cats, terminal, path, installer="", root=False):
        self.id, self.name, self.cmd, self.binary, self.icon = id_, name, cmd, binary, icon
        self.cats, self.terminal, self.path, self.desc = cats, terminal, path, ""
        self.installer = installer        # Kali's "(installer)" entries: the packages its installer would add
        self.root = root                  # it starts through sudo or pkexec: it asks for the password


def binary_of(cmd):
    """The program a menu command runs, past sudo, pkexec, env and the like: 'pkexec legion' -> 'legion'."""
    for w in cmd.replace("&&", " ").replace(";", " ").split():
        w = w.strip("'\"")
        if not w or w in WRAPPERS or w.startswith("-") or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", w):
            continue
        return os.path.basename(w)
    return ""


class Group:
    def __init__(self, key, name):
        self.key, self.name = key, name
        self.cats = []            # the menu categories that put a tool in this group itself
        self.subs = []            # (name, [category, ...]) of its sub-groups
        self.sections = []        # [(heading or None, [Tool, ...])], filled once the tools are known

    def count(self):
        return len({t.id for _h, ts in self.sections for t in ts})


def _directory_name(fname):
    for d in A.data_dirs():
        p = os.path.join(d, "desktop-directories", fname)
        if os.path.isfile(p):
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    m = re.search(r"^Name=(.+)$", f.read(), re.M)
                if m:
                    return m.group(1).strip()
            except OSError:
                pass
    return re.sub(r"^kali-|\.directory$", "", fname).replace("-", " ").title()


def _clean(name):
    """'01 - Reconnaissance' -> ('01', 'Reconnaissance'); '• WiFi' -> ('', 'WiFi')."""
    name = name.lstrip("•· ").strip()
    m = re.match(r"^(\d{2,3})\s*-\s*(.+)$", name)
    return (m.group(1), m.group(2)) if m else ("", name)


def _cats(menu_el):
    return [c.text.strip() for c in menu_el.iter("Category") if c.text]


def read_menu(path=MENU_FILE):
    """The groups of Kali's menu, in its order: [Group] with their own categories and their sub-groups'."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return []
    # the Kali menus sit inside <Menu><Name>Applications</Name> ...: find the menu that holds the numbered groups
    holder = None
    for m in root.iter("Menu"):
        kids = [k for k in m.findall("Menu") if (k.findtext("Directory") or "").startswith("kali-")]
        if len(kids) >= 3:
            holder = m
            break
    if holder is None:
        return []
    groups = []
    for m in holder.findall("Menu"):
        dfile = (m.findtext("Directory") or "").strip()
        if not dfile.startswith("kali-"):
            continue
        num, name = _clean(_directory_name(dfile))
        g = Group(dfile[5:-10] if dfile.endswith(".directory") else dfile[5:], (num + "  " if num else "") + name)
        inc = m.find("Include")
        g.cats = _cats(inc) if inc is not None else []
        for sub in m.findall("Menu"):
            sfile = (sub.findtext("Directory") or "").strip()
            g.subs.append((_clean(_directory_name(sfile))[1], _cats(sub)))
        groups.append(g)
    return groups


def read_tools():
    """Every .desktop entry with a kali-* category: {id: Tool}."""
    tools = {}
    for d in reversed(A.data_dirs()):          # later directories first, so the user's own entries win
        for p in glob.glob(os.path.join(d, "applications", "*.desktop")):
            cp = configparser.RawConfigParser(strict=False, interpolation=None)
            cp.optionxform = str
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    cp.read_file(f)
                e = cp["Desktop Entry"]
            except (OSError, KeyError, configparser.Error):
                continue
            cats = [c for c in (e.get("Categories") or "").split(";") if c.startswith("kali-")]
            if not cats or e.get("Hidden", "").lower() == "true" or not e.get("Exec"):
                continue
            ex = e.get("Exec")
            cmd = ex
            try:
                parts = shlex.split(ex)
            except ValueError:
                parts = ex.split()
            if parts and parts[0].endswith("exec-in-shell") and len(parts) > 1:
                cmd = " ".join(parts[1:])
            binary = binary_of(cmd)
            words = cmd.split()
            installer = ""
            if binary == "install-packages":            # Kali's entry for a tool that is not installed yet
                installer = " ".join(w.strip("'\"") for w in words[1:] if not w.startswith("-"))
                binary = installer.split()[0] if installer else ""
            root = any(w.strip("'\"") in ROOT_WORDS for w in words[:3])
            tid = os.path.basename(p)[:-8]
            tools[tid] = Tool(tid, e.get("Name") or tid, cmd, binary, e.get("Icon"), cats,
                              e.get("Terminal", "").lower() == "true", p, installer, root)
    return tools


class Catalogue:
    def __init__(self, cache_dir):
        self.cache = os.path.join(cache_dir, "kali-whatis.json")
        self.groups = read_menu()
        self.tools = read_tools()
        bycat = {}
        for t in self.tools.values():
            for c in t.cats:
                bycat.setdefault(c, []).append(t)
        for g in self.groups:
            own = sorted({t.id: t for c in g.cats for t in bycat.get(c, [])}.values(), key=lambda t: t.name.lower())
            if own:
                g.sections.append((None, own))
            for name, cats in g.subs:
                ts = sorted({t.id: t for c in cats for t in bycat.get(c, [])}.values(), key=lambda t: t.name.lower())
                if ts:
                    g.sections.append((name, ts))
        self.groups = [g for g in self.groups if g.sections]
        placed = {t.id for g in self.groups for _h, ts in g.sections for t in ts}
        rest = sorted((t for t in self.tools.values() if t.id not in placed), key=lambda t: t.name.lower())
        if rest:
            g = Group("other", "Other Kali tools")
            g.sections.append((None, rest))
            self.groups.append(g)
        self._descs()

    def _descs(self):
        """One-line descriptions from the manual pages (one whatis call for all, cached by the set of names)."""
        names = sorted({t.binary for t in self.tools.values() if t.binary and not t.installer})
        key = "|".join(names)
        try:
            with open(self.cache) as f:
                c = json.load(f)
            if c.get("key") == key:
                self._apply(c.get("d") or {})
                return
        except (OSError, ValueError):
            pass
        d = {}
        if names and shutil.which("whatis"):
            try:
                r = subprocess.run(["whatis", "-l"] + names, capture_output=True, text=True, timeout=20)
                for ln in r.stdout.splitlines():
                    m = re.match(r"^(\S+)\s+\([^)]*\)\s+-\s+(.+)$", ln)
                    if m and m.group(1) not in d:
                        d[m.group(1)] = m.group(2).strip()
            except (OSError, subprocess.SubprocessError):
                pass
        try:
            os.makedirs(os.path.dirname(self.cache), mode=0o700, exist_ok=True)
            with open(self.cache, "w") as f:
                json.dump({"key": key, "d": d}, f)
        except OSError:
            pass
        self._apply(d)

    def _apply(self, d):
        for t in self.tools.values():
            t.desc = ("Not installed yet. Kali's installer can add it (%s)." % t.installer) if t.installer \
                else d.get(t.binary, "")

    def search(self, text):
        q = text.lower().split()
        if not q:
            return []
        hits = []
        for t in self.tools.values():
            hay = " ".join((t.name, t.binary, t.desc, " ".join(t.cats))).lower()
            if all(w in hay for w in q):
                hits.append(t)
        return sorted(hits, key=lambda t: (not t.name.lower().startswith(q[0]), t.name.lower()))


# --------------------------------------------------------------------------- terminals
def _terminal():
    return shutil.which("x-terminal-emulator") or shutil.which("qterminal") or shutil.which("xfce4-terminal") or \
        shutil.which("alacritty") or shutil.which("xterm")


def _script(body, rundir):
    os.makedirs(rundir, mode=0o700, exist_ok=True)
    fd, path = tempfile.mkstemp(dir=rundir, prefix="term-", suffix=".sh")
    with os.fdopen(fd, "w") as f:
        f.write("#!/bin/bash\nrm -f -- \"$0\"\n" + body)
    os.chmod(path, 0o700)
    return path


def open_tool(tool, rundir, env=None):
    """Open a tool as Kali's menu does: its help in a terminal, then a shell."""
    term = _terminal()
    if not term:
        return False
    if os.path.exists(EXEC_IN_SHELL):
        body = "exec %s %s\n" % (shlex.quote(EXEC_IN_SHELL), shlex.quote(tool.cmd))
    else:
        body = "%s\nexec \"${SHELL:-/bin/bash}\" -i\n" % tool.cmd
    return _spawn([term, "-e", _script(body, rundir)], env)


def tool_argv(tool, rundir):
    """What Openseason's own terminal runs for a tool: as Kali's menu does, its help, then a shell."""
    if os.path.exists(EXEC_IN_SHELL):
        body = "exec %s %s\n" % (shlex.quote(EXEC_IN_SHELL), shlex.quote(tool.cmd))
    else:
        body = "%s\nexec \"${SHELL:-/bin/bash}\" -i\n" % tool.cmd
    return ["/bin/bash", _script(body, rundir)]


def shell_argv():
    """An interactive shell, for a command Openseason types at its prompt and does not run."""
    sh = os.environ.get("SHELL") or ""
    return [sh if (sh and os.access(sh, os.X_OK)) else "/bin/bash", "-i"]


def type_command(cmd, rundir, env=None):
    """A terminal with CMD already typed at the prompt and NOT run: the person reads it, edits it, presses Enter.
    zsh (Kali's shell) puts it on the line itself; bash puts it in the history (press Up)."""
    term = _terminal()
    if not term:
        return False
    shell = os.path.basename(os.environ.get("SHELL") or "/bin/bash")
    q = shlex.quote(cmd)
    if shell == "zsh" and shutil.which("zsh"):
        zd = tempfile.mkdtemp(dir=rundir, prefix="zdot-")
        with open(os.path.join(zd, ".zshrc"), "w") as f:
            f.write('ZDOTDIR="$HOME"\n[ -f "$HOME/.zshrc" ] && source "$HOME/.zshrc"\n'
                    'rm -rf -- %s\nprint -z -- %s\n' % (shlex.quote(zd), q))
        body = "exec env ZDOTDIR=%s zsh -i\n" % shlex.quote(zd)
    else:
        rc = ('[ -f ~/.bashrc ] && source ~/.bashrc; history -s %s; '
              'echo "Openseason typed the command into the history: press Up, check it, then Enter."' % q)
        body = "exec bash --rcfile <(printf '%%s\\n' %s) -i\n" % shlex.quote(rc)
    return _spawn([term, "-e", _script(body, rundir)], env)


def run_script(body, rundir, env=None):
    """A terminal running BODY (a bash script, deleted as it starts): for steps the person watches and answers."""
    term = _terminal()
    return bool(term) and _spawn([term, "-e", _script(body, rundir)], env)


def _spawn(argv, env):
    try:
        subprocess.Popen(argv, cwd=os.path.expanduser("~"), env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False
