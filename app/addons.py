# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Openseason's add-ons: the apps it is made to drive (Spectral, Orbiter, Starfix) and Openseason itself, installed,
updated and removed from their tagged releases on GitHub, and the system packages those apps use.

Nothing is checked for or downloaded until the person opens the Add-ons screen. Every download is checked before
anything runs: the release must carry a SHA256SUMS file listing it, or GitHub's own digest of it, and the file must
match every checksum there is. Installing then runs the app's own installer in a terminal under sudo, where apt shows
what it will add and asks first; Openseason itself never runs anything as root.

Spectral is a Debian package (its own signed apt repository keeps it up to date once it is installed). A Spectral
that was set up by hand, without the package, is left alone."""

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

OWNER = "stephenbuildsstuff"
API = (os.environ.get("OPENSEASON_GITHUB_API") or "https://api.github.com").rstrip("/")
ROOT = os.environ.get("OPENSEASON_ADDONS_ROOT", "").rstrip("/")     # tests only: every system path under one folder
OPT = ROOT + "/opt"                                                # where the installers put each app
BINDIR = ROOT + "/usr/local/bin"
APPDIR = ROOT + "/usr/local/share/applications"
SBIN = ROOT + "/usr/local/sbin"
SUDOERS_D = ROOT + "/etc/sudoers.d"
BY_HAND = ROOT + "/usr/local/share/digi-radio/radio_hub.py"       # Spectral's hub, when it was set up without its package
DPKG_STATUS = "/var/lib/dpkg/status"
INSTALL_ARGS = os.environ.get("OPENSEASON_ADDONS_INSTALL_ARGS", "")   # tests only: e.g. --no-apt
MAX_DOWNLOAD = 300 * 1024 * 1024
TIMEOUT = 12
CACHE_SECS = 900                     # GitHub is asked again after this (or on request): 60 questions an hour is its limit


class AppInfo:
    def __init__(self, id_, name, about, kind, main=None, apt=(), optional_apt=(), extra=(), repo=None):
        self.id, self.name, self.about, self.kind, self.main = id_, name, about, kind, main
        self._repo = repo
        self.apt, self.optional_apt, self.extra = tuple(apt), tuple(optional_apt), tuple(extra)

    @property
    def repo(self):
        return "%s/%s" % (OWNER, self._repo or self.id)

    @property
    def prefix(self):
        return os.path.join(OPT, self.id)

    def paths(self):
        """What its installer puts in place: the same list its own --uninstall takes away. Each user's files stay."""
        return [self.prefix, os.path.join(BINDIR, self.id), os.path.join(APPDIR, self.id + ".desktop")] + \
            [p % {"BINDIR": BINDIR, "SBIN": SBIN, "SUDOERS_D": SUDOERS_D} for p in self.extra]


CATALOG = [
    AppInfo("openseason", "Openseason", "This home screen: the pillars, Kali's tools, the library", "installer",
            "app/openseason.py", apt=("python3-venv", "python3-pygame", "python3-pyte", "fonts-dejavu-core"),
            optional_apt=("python3-libzim", "kiwix-tools", "poppler-utils", "aria2"),
            extra=("%(SBIN)s/openseason-power", "%(SUDOERS_D)s/openseason-power")),
    AppInfo("spectral", "Spectral", "Radio and wireless toolkit: listen, scan, radar, mesh, Wi-Fi", "deb",
            apt=("spectral",)),
    AppInfo("orbiter", "Orbiter", "SiriusXM receiver for your own subscription, live", "installer", "app/orbiter.py",
            apt=("mpv", "python3-venv", "python3-pygame", "python3-aiohttp", "python3-httpx", "python3-pydantic",
                 "python3-tenacity", "fonts-dejavu-core")),
    AppInfo("starfix", "Starfix", "Offline field map: GPS, waypoints, tracks, TAK and mesh peers", "installer",
            "app/starfix.py", apt=("python3-venv", "python3-pygame", "fonts-dejavu-core"),
            extra=("%(BINDIR)s/starfix-get-map",)),
]
BY_ID = {a.id: a for a in CATALOG}


class Problem(Exception):
    """Something the person should read: why nothing was installed. short: the same in a few words (for a toast)."""

    def __init__(self, msg, short=None):
        super().__init__(msg)
        self.short = short or msg


def plain_notes(md, limit=700):
    """A release's notes (Markdown) as plain lines: headings as they are, list items with a bullet."""
    out = []
    for ln in (md or "").replace("\r", "").split("\n"):
        ln = ln.strip()
        if not ln or set(ln) <= set("-=*_ "):
            continue
        bullet = re.match(r"^([*+-]|\d+[.)])\s+", ln)
        ln = re.sub(r"^#+\s*|^([*+-]|\d+[.)])\s+", "", ln)
        ln = re.sub(r"\*\*|__|`|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", ln)
        out.append(("\u2022 " if bullet else "") + ln)
    text = "\n".join(out)
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "..."


# --------------------------------------------------------------------------- what is installed
def vkey(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")) or (0,)


def dpkg_version(pkg):
    try:
        r = subprocess.run(["dpkg-query", "-W", "-f", "${Status}|${Version}", pkg], capture_output=True, text=True,
                           timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    st, _, ver = r.stdout.partition("|")
    return ver.strip() if r.returncode == 0 and st.endswith(" installed") else None


def installed(app):
    """(version or None, how): how is "installer", "package", "by hand" or None when it is not here."""
    if app.kind == "deb":
        v = dpkg_version(app.id)
        if v:
            return v, "package"
        return (None, "by hand") if os.path.exists(BY_HAND) else (None, None)
    path = os.path.join(app.prefix, app.main)
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            m = re.search(r'^VERSION\s*=\s*"([^"]+)"', f.read(), re.M)
        return (m.group(1) if m else "?"), "installer"
    except OSError:
        return None, None


def local_state():
    """What is installed now, and when dpkg and apt's lists last changed (apt is asked again only then)."""
    try:
        dpkg = os.path.getmtime(DPKG_STATUS)
    except OSError:
        dpkg = 0
    return {"apps": {a.id: installed(a) for a in CATALOG}, "stamp": (dpkg, lists_date() or 0)}


# --------------------------------------------------------------------------- GitHub
class Release:
    def __init__(self, r):
        self.tag = r.get("tag_name") or ""
        m = re.match(r"^v?(\d+(?:\.\d+)*)", self.tag)
        self.version = m.group(1) if m else ""
        self.name = r.get("name") or self.tag
        self.notes = (r.get("body") or "").strip()
        self.date = (r.get("published_at") or "")[:10]
        self.pre = bool(r.get("prerelease"))
        self.page = r.get("html_url") or ""
        self.assets = {a.get("name"): a for a in r.get("assets") or [] if a.get("name")}


def _open(url, accept=None):
    req = urllib.request.Request(url, headers={"User-Agent": "Openseason add-ons", "Accept": accept or "*/*"})
    return urllib.request.urlopen(req, timeout=TIMEOUT)


_CACHE = {}


def newest_release(app, fresh=False):
    """The newest tagged release (a full one before a pre-release); None when there is none yet.
    Raises Problem("not on GitHub yet") for a repository that does not exist (yet), Problem("offline") with no
    network. An answer is kept for CACHE_SECS unless fresh is asked for (being offline is never kept)."""
    hit = _CACHE.get(app.id)
    if hit and not fresh and time.time() - hit[0] < CACHE_SECS:
        if isinstance(hit[1], Exception):
            raise hit[1]
        return hit[1]
    try:
        r = _newest_release(app)
    except Problem as e:
        if str(e) != "offline":
            _CACHE[app.id] = (time.time(), e)
        raise
    _CACHE[app.id] = (time.time(), r)
    return r


def _newest_release(app):
    url = "%s/repos/%s/releases?per_page=20" % (API, app.repo)
    try:
        with _open(url, "application/vnd.github+json") as r:
            data = json.loads(r.read(4 * 1024 * 1024).decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise Problem("not on GitHub yet")
        if e.code == 429 or (e.code == 403 and (e.headers or {}).get("X-RateLimit-Remaining") == "0"):
            raise Problem("GitHub asks to wait: too many questions this hour (try again later)")
        raise Problem("GitHub refused the question (%d)" % e.code)
    except (urllib.error.URLError, OSError, ValueError):
        raise Problem("offline")
    rels = [Release(r) for r in data if isinstance(r, dict) and not r.get("draft")]
    rels = [r for r in rels if r.version]
    if not rels:
        return None
    full = [r for r in rels if not r.pre]
    return max(full or rels, key=lambda r: vkey(r.version))


def asset_for(app, rel):
    if app.kind == "deb":
        arch = _arch()
        for want in ("_%s.deb" % arch, "_all.deb"):
            for name in rel.assets:
                if name.startswith(app.id + "_") and name.endswith(want):
                    return name
        return None
    name = "%s-%s.tar.gz" % (app.id, rel.version)
    return name if name in rel.assets else None


def _arch():
    try:
        return subprocess.run(["dpkg", "--print-architecture"], capture_output=True, text=True, timeout=5).stdout.strip() or "all"
    except (OSError, subprocess.SubprocessError):
        return "all"


SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+~-]*$")


def _download(url, dest, limit=MAX_DOWNLOAD):
    if API.startswith("https://") and not str(url).startswith("https://"):
        raise Problem("the download address is not https: not installed", "NOT A SAFE ADDRESS")
    h = hashlib.sha256()
    n = 0
    try:
        with _open(url) as r, open(dest, "wb") as f:
            while True:
                b = r.read(1 << 16)
                if not b:
                    break
                n += len(b)
                if n > limit:
                    raise Problem("the download is larger than expected", "THE DOWNLOAD IS TOO LARGE")
                h.update(b)
                f.write(b)
    except urllib.error.HTTPError as e:
        raise Problem("the download failed (GitHub answered %d)" % e.code, "THE DOWNLOAD FAILED")
    except (urllib.error.URLError, OSError):
        raise Problem("the download failed (offline?)", "THE DOWNLOAD FAILED")
    return h.hexdigest(), n


def workdir(app):
    """A new folder for one download, in the user's cache (a release can be larger than the runtime folder allows).
    The terminal removes it when it is done; folders left by a terminal closed early go a day later."""
    base = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "openseason", "add-ons")
    os.makedirs(base, mode=0o700, exist_ok=True)
    for n in os.listdir(base):
        p = os.path.join(base, n)
        try:
            if time.time() - os.path.getmtime(p) > 86400:
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass
    return tempfile.mkdtemp(prefix=app.id + "-", dir=base)


def fetch(app, rel, workdir):
    """Download the release's file for app into workdir and check it. Returns (path, sha256, how it was checked)."""
    name = asset_for(app, rel)
    if not name:
        raise Problem("release %s has no file for this computer" % rel.tag, "NO FILE FOR THIS COMPUTER")
    if not SAFE_NAME.match(name) or ".." in name:
        raise Problem("release %s names its file oddly: not installed" % rel.tag, "AN ODD FILE NAME")
    a = rel.assets[name]
    size = int(a.get("size") or 0)
    if size > MAX_DOWNLOAD:
        raise Problem("%s is larger than expected: not installed" % name, "THE DOWNLOAD IS TOO LARGE")
    if shutil.disk_usage(workdir).free < 3 * size + 64 * 1024 * 1024:
        raise Problem("not enough free room to unpack %s" % name, "NOT ENOUGH FREE ROOM")
    sums = {}
    if "SHA256SUMS" in rel.assets:
        p = os.path.join(workdir, "SHA256SUMS")
        _download(rel.assets["SHA256SUMS"]["browser_download_url"], p, 1024 * 1024)
        with open(p, encoding="utf-8", errors="replace") as f:
            for ln in f:
                m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(\S+)\s*$", ln)
                if m:
                    sums[m.group(2)] = m.group(1).lower()
    digest = (a.get("digest") or "").lower()
    digest = digest[7:] if digest.startswith("sha256:") else ""
    if name not in sums and not digest:
        raise Problem("release %s has no checksum for %s: not installed" % (rel.tag, name), "THE RELEASE HAS NO CHECKSUM")
    path = os.path.join(workdir, name)
    sha, _n = _download(a["browser_download_url"], path)
    how = []
    for label, said, want in (("SHA256SUMS", "its SHA256SUMS", sums.get(name)),
                              ("GitHub's digest", "GitHub's digest of it", digest)):
        if want:
            if want != sha:
                raise Problem("%s does not match %s: not installed" % (name, said), "IT DOES NOT MATCH ITS CHECKSUM")
            how.append(label)
    return path, sha, " and ".join(how)


def unpack(path, workdir):
    """The release's tree, extracted safely (no paths outside workdir, no links out, no devices); its folder."""
    dest = os.path.join(workdir, "src")
    os.makedirs(dest, mode=0o700)
    try:
        with tarfile.open(path, "r:gz") as t:
            if hasattr(tarfile, "data_filter"):
                t.extractall(dest, filter="data")    # refuses paths outside dest, links out of it, devices
            else:                                    # an older Python: plain files and folders inside dest only
                for m in t.getmembers():
                    p = os.path.normpath(m.name)
                    if p.startswith(("/", "..")) or not (m.isfile() or m.isdir()):
                        raise Problem("the download holds something unsafe: not installed", "NOT SAFE TO UNPACK")
                t.extractall(dest)
    except (tarfile.TarError, OSError) as e:
        raise Problem("the download could not be unpacked safely (%s): not installed" % e.__class__.__name__,
                      "NOT SAFE TO UNPACK")
    tops = [d for d in os.listdir(dest) if os.path.isdir(os.path.join(dest, d))]
    root = os.path.join(dest, tops[0]) if len(tops) == 1 else dest
    if not os.path.isfile(os.path.join(root, "install.sh")):
        raise Problem("the download has no install.sh: not installed", "IT HAS NO INSTALLER")
    return root


# --------------------------------------------------------------------------- the terminal steps (run by the person)
def _overrides(app):
    """The installers' own folder settings, given only when the paths are moved (tests)."""
    if not ROOT:
        return []
    return ["%s=%s" % (k, shlex.quote(v)) for k, v in (("PREFIX", app.prefix), ("BINDIR", BINDIR), ("APPDIR", APPDIR),
                                                       ("SBIN", SBIN), ("SUDOERS_D", SUDOERS_D))]


def _close(ok_msg, bad_msg):
    return ('rc=$?\necho\nif [ "$rc" = 0 ]; then echo %s; else echo %s" (exit $rc)"; fi\n'
            'read -r -p "Press Enter to close this window. " _\n' % (shlex.quote(ok_msg), shlex.quote(bad_msg)))


def install_script(app, rel, path, sha, how, workdir):
    """The terminal's script: the checked download, the app's own installer under sudo (apt shows its plan and
    asks), then the downloaded files are removed."""
    head = ('echo %s\necho %s\necho\n' % (
        shlex.quote("== Openseason add-ons: %s %s from github.com/%s (release %s)" % (app.name, rel.version, app.repo, rel.tag)),
        shlex.quote("   checked: sha256 %s… matches %s" % (sha[:16], how))))
    w = shlex.quote(workdir)
    tail = "cd ~ 2>/dev/null; rm -rf -- %s 2>/dev/null || sudo -n rm -rf -- %s 2>/dev/null\n" % (w, w)
    if app.kind == "deb":
        body = "sudo apt-get install %s\n" % shlex.quote(path)
    else:
        src = unpack(path, workdir)
        env = _overrides(app)
        args = " ".join(shlex.quote(a) for a in shlex.split(INSTALL_ARGS))
        body = "cd %s || exit 1\nsudo %s./install.sh %s\n" % (shlex.quote(src), ("env " + " ".join(env) + " ") if env else "", args)
    return head + "echo 'The installer runs now; apt shows what it would add and asks first.'\n" + body + \
        _close("%s %s is installed." % (app.name, rel.version), "The installer stopped: see above.") + tail


def remove_script(app):
    if app.kind == "deb":
        return ('echo %s\nsudo apt-get remove spectral\n' % shlex.quote("== Openseason add-ons: remove Spectral (apt shows what goes, and asks)")) + \
            _close("Spectral is removed.", "Nothing was removed.")
    paths = " ".join(shlex.quote(p) for p in app.paths())
    return ('echo %s\nfor p in %s; do [ -e "$p" ] && echo "   $p"; done\necho %s\n'
            'read -r -p "Remove these? [y/N] " a\ncase "$a" in y|Y|yes) ;; *) echo "Left as it was."; '
            'read -r -p "Press Enter to close this window. " _; exit 0 ;; esac\nsudo rm -rf -- %s\n' % (
                shlex.quote("== Openseason add-ons: remove %s. These go:" % app.name), paths,
                shlex.quote("Each user's own files (settings, maps, logins) stay."), paths)) + \
        _close("%s is removed." % app.name, "Something was not removed: see above.")


# --------------------------------------------------------------------------- the apps' own packages
def lists_date():
    """When apt's package lists were last refreshed (None if never)."""
    newest = 0
    d = "/var/lib/apt/lists"
    try:
        for n in os.listdir(d):
            if n.endswith(("InRelease", "_Release")):
                newest = max(newest, os.path.getmtime(os.path.join(d, n)))
    except OSError:
        pass
    return newest or None


def packages(app_ids):
    """The installed system packages the given apps use, and apt's plan (from its current lists) for updating only
    those: (packages, [(name, from, to)]), where from is None for a package apt would add and to is None for one it
    would remove. Nothing is changed: apt only simulates."""
    want = []
    for i in app_ids:
        a = BY_ID.get(i)
        if a:
            want += list(a.apt) + list(a.optional_apt)
    have = [p for p in dict.fromkeys(want) if dpkg_version(p)]
    if not have:
        return [], []
    try:
        r = subprocess.run(["apt-get", "-s", "-o", "Debug::NoLocking=1", "install", "--only-upgrade"] + have,
                           capture_output=True, text=True, timeout=60, env=dict(os.environ, LC_ALL="C"))
    except (OSError, subprocess.SubprocessError):
        return have, None
    ups = []
    for ln in r.stdout.splitlines():
        m = re.match(r"^Inst (\S+)(?: \[([^\]]+)\])? \((\S+)", ln)
        if m:
            ups.append((m.group(1), m.group(2), m.group(3)))
        m = re.match(r"^Remv (\S+)(?: \[([^\]]+)\])?", ln)
        if m:
            ups.append((m.group(1), m.group(2), None))
    return have, ups


def split_plan(have, ups):
    """apt's plan in four parts: updates of the apps' own packages, other packages it would upgrade for them,
    packages it would add, packages it would remove."""
    own = [u for u in ups if u[0] in have and u[1] and u[2]]
    also = [u for u in ups if u[0] not in have and u[1] and u[2]]
    return own, also, [u for u in ups if not u[1]], [u for u in ups if not u[2]]


def packages_script(pkgs):
    q = " ".join(shlex.quote(p) for p in pkgs)
    return ('echo %s\necho %s\nsudo apt-get update && sudo apt-get install --only-upgrade %s\n' % (
        shlex.quote("== Openseason add-ons: the apps' own system packages"),
        shlex.quote("   apt refreshes its lists, then shows what it would update and asks first (never a full upgrade)."), q)) + \
        _close("Done.", "apt stopped: see above.")
