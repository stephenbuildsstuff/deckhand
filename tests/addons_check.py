#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Check Openseason's add-ons against a stand-in for GitHub (tests/fake_github.py): which release is chosen, that a
download is checked before anything runs (and refused when it does not match), that unsafe archives are refused,
and that the terminal's scripts install, remove and update what they say, under a made-up root with a sudo that
only writes down what it ran. Openseason's own release is built with packaging/make-release.sh and really installed
(into the made-up root, with --no-apt). Nothing here touches GitHub, apt or the system.
    venv/bin/python tests/addons_check.py"""

import hashlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
TMP = tempfile.mkdtemp(prefix="addons-check-")
ROOT, GH, BIN, HOME = (os.path.join(TMP, d) for d in ("root", "gh", "bin", "home"))
for d in (ROOT, GH, BIN, HOME):
    os.makedirs(d)
REC = os.path.join(TMP, "github-asked.txt")
SUDO_LOG, APT_LOG = os.path.join(TMP, "sudo.txt"), os.path.join(TMP, "apt.txt")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PORT = free_port()
os.environ.update(OPENSEASON_GITHUB_API="http://127.0.0.1:%d" % PORT, OPENSEASON_ADDONS_ROOT=ROOT,
                  OPENSEASON_ADDONS_INSTALL_ARGS="--no-apt", XDG_CACHE_HOME=os.path.join(HOME, ".cache"),
                  FAKE_SUDO_LOG=SUDO_LOG, FAKE_APT_LOG=APT_LOG, FAKE_APT_SIM=os.path.join(TMP, "apt-sim.txt"),
                  FAKE_DPKG="python3-venv=3.13.5-1 python3-pygame=2.5.2-1 fonts-dejavu-core=2.37-8 mpv=0.40.0-3",
                  PATH=BIN + os.pathsep + os.environ["PATH"], PIP_CACHE_DIR=os.path.expanduser("~/.cache/pip"),
                  PYGAME_HIDE_SUPPORT_PROMPT="1")
sys.path.insert(0, os.path.join(REPO, "app"))
import addons as AD  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else ": " + str(detail)))
    if not ok:
        FAILS.append(name)


def shim(name, body):
    p = os.path.join(BIN, name)
    with open(p, "w") as f:
        f.write("#!/bin/sh\n" + body)
    os.chmod(p, 0o755)


# a sudo that drops its own -n and runs the rest as this user; dpkg-query and apt-get that only pretend
shim("sudo", '[ "$1" = "-n" ] && shift\necho "$*" >> "$FAKE_SUDO_LOG"\nexec "$@"\n')
shim("dpkg-query", 'pkg=$(eval echo \\${$#})\nfor e in $FAKE_DPKG; do [ "${e%%=*}" = "$pkg" ] && '
                   '{ printf "install ok installed|%s" "${e#*=}"; exit 0; }; done\n'
                   'echo "dpkg-query: no packages found matching $pkg" >&2; exit 1\n')
shim("apt-get", 'echo "$*" >> "$FAKE_APT_LOG"\ncase " $* " in *" -s "*) cat "$FAKE_APT_SIM" 2>/dev/null ;; '
                '*) echo "(apt-get, pretending) $*" ;; esac\nexit 0\n')


# ------------------------------------------------------------------ the releases the stand-in serves
def release_tree(app_id, version, files):
    d = os.path.join(TMP, "src", "%s-%s" % (app_id, version))
    for rel, text in files.items():
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
    return d


def build(tree, out):
    r = subprocess.run([os.path.join(REPO, "packaging", "make-release.sh"), tree, out], capture_output=True, text=True)
    if r.returncode:
        print(r.stdout, r.stderr)
        raise SystemExit("make-release.sh failed")
    return r.stdout


def tar_bytes(members):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        for name, kind, data in members:
            ti = tarfile.TarInfo(name)
            if kind == "file":
                ti.size = len(data)
                t.addfile(ti, io.BytesIO(data))
            elif kind == "symlink":
                ti.type, ti.linkname = tarfile.SYMTYPE, data
                t.addfile(ti)
    return b.getvalue()


def put(app_id, tag, name, data):
    d = os.path.join(GH, app_id, tag)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name), "wb") as f:
        f.write(data)


def sums(app_id, tag, name, sha):
    put(app_id, tag, "SHA256SUMS", ("%s  %s\n" % (sha, name)).encode())


# Openseason 0.4.1: this tree with its version raised, built the way a release is built
dh = os.path.join(TMP, "src", "openseason")
shutil.copytree(REPO, dh, ignore=shutil.ignore_patterns("venv", "shots", "dist", "__pycache__", ".git"))
p = os.path.join(dh, "app", "openseason.py")
src = open(p).read()
cur = src.split('VERSION = "', 1)[1].split('"', 1)[0]
open(p, "w").write(src.replace('VERSION = "%s"' % cur, 'VERSION = "0.4.1"', 1))
build_out = build(dh, os.path.join(GH, "openseason", "v0.4.1"))
check("make-release.sh builds openseason-0.4.1.tar.gz and SHA256SUMS, and publishes nothing",
      os.path.isfile(os.path.join(GH, "openseason", "v0.4.1", "openseason-0.4.1.tar.gz")) and "Nothing is published" in build_out
      and "gh release create v0.4.1 --repo stephenbuildsstuff/openseason" in build_out, build_out)
put("openseason", "v0.5.0-rc1", "openseason-0.5.0.tar.gz", b"a pre-release")

# Orbiter 1.0.3 whose SHA256SUMS does not match its file (a download changed on the way, or a wrong release)
orb = release_tree("orbiter", "1.0.3", {"install.sh": "#!/bin/sh\nPREFIX=${PREFIX:-/opt/orbiter}\nexit 0\n",
                                         "app/orbiter.py": 'VERSION = "1.0.3"\n'})
build(orb, os.path.join(GH, "orbiter", "v1.0.3"))
good = open(os.path.join(GH, "orbiter", "v1.0.3", "SHA256SUMS")).read()
sums("orbiter", "v1.0.3", "orbiter-1.0.3.tar.gz", ("0" if good[0] != "0" else "1") + good.split()[0][1:])

# odd ones: a wrong GitHub digest, no checksum at all, archives that reach outside, one with no installer
put("baddigest", "v1.0.0", "baddigest-1.0.0.tar.gz", b"x" * 100)
put("nosums", "v1.0.0", "nosums-1.0.0.tar.gz", b"y" * 100)
for app_id, members in (("escape", [("escape-1.0.0/install.sh", "file", b"#!/bin/sh\n"), ("../evil.txt", "file", b"out")]),
                        ("linkout", [("linkout-1.0.0/install.sh", "file", b"#!/bin/sh\n"),
                                     ("linkout-1.0.0/passwd", "symlink", "/etc/passwd")]),
                        ("noinstaller", [("noinstaller-1.0.0/README", "file", b"no installer here")])):
    data = tar_bytes(members)
    put(app_id, "v1.0.0", "%s-1.0.0.tar.gz" % app_id, data)
    sums(app_id, "v1.0.0", "%s-1.0.0.tar.gz" % app_id, hashlib.sha256(data).hexdigest())
put("spectral", "v0.1.0", "spectral_0.1.0_all.deb", b"!<arch>\nnot a real package")


def rel(tag, files, pre=False, digest=True, body="Notes for %s."):
    return {"tag_name": tag, "prerelease": pre, "draft": False, "body": body % tag,
            "published_at": "2026-12-12T08:00:00Z",
            "assets": [dict({"name": f}, **({"digest": "auto"} if digest and f != "SHA256SUMS" else {})) for f in files]}


scenario = {
    "openseason": [rel("v0.5.0-rc1", ["openseason-0.5.0.tar.gz"], pre=True),
                 rel("v0.4.1", ["openseason-0.4.1.tar.gz", "SHA256SUMS"]),
                 dict(rel("v0.4.2", ["openseason-0.4.2.tar.gz"]), draft=True)],
    "spectral": [rel("v0.1.0", ["spectral_0.1.0_all.deb"], pre=True)],
    "orbiter": [rel("v1.0.3", ["orbiter-1.0.3.tar.gz", "SHA256SUMS"], digest=False)],
    "starfix": [],
    "baddigest": [dict(rel("v1.0.0", ["baddigest-1.0.0.tar.gz"], digest=False),
                       assets=[{"name": "baddigest-1.0.0.tar.gz", "digest": "sha256:" + "ab" * 32}])],
    "nosums": [rel("v1.0.0", ["nosums-1.0.0.tar.gz"], digest=False)],
    "escape": [rel("v1.0.0", ["escape-1.0.0.tar.gz", "SHA256SUMS"])],
    "linkout": [rel("v1.0.0", ["linkout-1.0.0.tar.gz", "SHA256SUMS"])],
    "noinstaller": [rel("v1.0.0", ["noinstaller-1.0.0.tar.gz", "SHA256SUMS"])],
    "ratelimited": {"status": 403, "headers": {"X-RateLimit-Remaining": "0"}},
    "forbidden": 403,
}
with open(os.path.join(GH, "scenario.json"), "w") as f:
    json.dump(scenario, f)
server = subprocess.Popen([sys.executable, os.path.join(HERE, "fake_github.py"), str(PORT), GH, REC])
for _ in range(50):
    try:
        socket.create_connection(("127.0.0.1", PORT), 0.2).close()
        break
    except OSError:
        time.sleep(0.1)


def asked():
    try:
        return open(REC).read().splitlines()
    except OSError:
        return []


def other(app_id, kind="installer"):
    return AD.AppInfo(app_id, app_id.title(), "", kind, "app/%s.py" % app_id)


def problem(fn, *a):
    try:
        fn(*a)
    except AD.Problem as e:
        return str(e)
    except Exception as e:  # noqa: BLE001
        return "not a Problem: %r" % e
    return None


def run(script, answers):
    p = os.path.join(TMP, "script-%d.sh" % time.monotonic_ns())
    with open(p, "w") as f:
        f.write(script)
    return subprocess.run(["bash", p], input=answers, capture_output=True, text=True, cwd=HOME, timeout=900)


try:
    # ------------------------------------------------------------------ which release
    check("the catalog: Openseason, Spectral, Orbiter, Starfix, all under the made-up root",
          [a.id for a in AD.CATALOG] == ["openseason", "spectral", "orbiter", "starfix"]
          and all(p.startswith(ROOT) for a in AD.CATALOG for p in a.paths()))
    r = AD.newest_release(AD.BY_ID["openseason"])
    check("a full release is chosen before a newer pre-release, and a draft never", r and r.version == "0.4.1"
          and not r.pre and r.date == "2026-12-12", r and r.version)
    r = AD.newest_release(AD.BY_ID["spectral"])
    check("with only a pre-release, the pre-release", r and r.version == "0.1.0" and r.pre)
    check("a repository with no releases: None (shown as 'no release yet')", AD.newest_release(AD.BY_ID["starfix"]) is None)
    check("a repository that is not there: 'not on GitHub yet'", problem(AD.newest_release, other("nothere")) == "not on GitHub yet")
    msg = problem(AD.newest_release, other("ratelimited"))
    check("GitHub's hourly limit reached: asks to wait", msg and msg.startswith("GitHub asks to wait"), msg)
    msg = problem(AD.newest_release, other("forbidden"))
    check("any other refusal says so, with its code", msg == "GitHub refused the question (403)", msg)
    n = len(asked())
    AD.newest_release(AD.BY_ID["openseason"])
    check("an answer is kept: asking again within 15 minutes does not ask GitHub", len(asked()) == n, asked()[n:])
    AD.newest_release(AD.BY_ID["openseason"], fresh=True)
    check("'Ask GitHub again' asks once more", len(asked()) == n + 1 and asked()[-1].startswith("/repos/stephenbuildsstuff/openseason/releases"))
    api, AD.API = AD.API, "http://127.0.0.1:%d" % free_port()
    off = problem(AD.newest_release, AD.BY_ID["orbiter"], True)
    AD.API = api
    check("no network: 'offline', and that is not kept", off == "offline" and AD._CACHE.get("orbiter") is None, off)

    # ------------------------------------------------------------------ the download is checked first
    rel_dh = AD.newest_release(AD.BY_ID["openseason"])
    w = AD.workdir(AD.BY_ID["openseason"])
    path, sha, how = AD.fetch(AD.BY_ID["openseason"], rel_dh, w)
    real = hashlib.sha256(open(path, "rb").read()).hexdigest()
    check("Openseason 0.4.1 checks out against SHA256SUMS and GitHub's digest", sha == real and how == "SHA256SUMS and GitHub's digest", how)
    base = os.path.dirname(w)
    check("downloads go to a private folder in the user's cache", oct(os.stat(base).st_mode & 0o777) == "0o700"
          and base == os.path.join(HOME, ".cache", "openseason", "add-ons"), base)
    o = AD.BY_ID["orbiter"]
    r_o = AD.newest_release(o)
    w2 = AD.workdir(o)
    msg = problem(AD.fetch, o, r_o, w2)
    check("a file that does not match its SHA256SUMS is refused", msg == "orbiter-1.0.3.tar.gz does not match its SHA256SUMS: not installed", msg)
    msg = problem(AD.fetch, other("baddigest"), AD.newest_release(other("baddigest")), w2)
    check("a file that does not match GitHub's digest is refused", msg == "baddigest-1.0.0.tar.gz does not match GitHub's digest of it: not installed", msg)
    msg = problem(AD.fetch, other("nosums"), AD.newest_release(other("nosums")), w2)
    check("a release with no checksum at all is refused", msg == "release v1.0.0 has no checksum for nosums-1.0.0.tar.gz: not installed", msg)
    big, AD.MAX_DOWNLOAD = AD.MAX_DOWNLOAD, 1000
    msg = problem(AD.fetch, AD.BY_ID["openseason"], rel_dh, w2)
    AD.MAX_DOWNLOAD = big
    check("a file larger than allowed is refused before it is downloaded", msg and "larger than expected" in msg, msg)
    for app_id, want in (("escape", "could not be unpacked"), ("linkout", "could not be unpacked"),
                         ("noinstaller", "has no install.sh")):
        a = other(app_id)
        wd = AD.workdir(a)
        pth, _s, _h = AD.fetch(a, AD.newest_release(a), wd)
        msg = problem(AD.unpack, pth, wd)
        check("unpacking refuses %s" % {"escape": "a path outside its folder", "linkout": "a link that points outside",
                                        "noinstaller": "a tree with no install.sh"}[app_id],
              msg and want in msg and not os.path.exists(os.path.join(wd, "evil.txt")), msg)
    check("nothing was written outside a download's folder", not os.path.exists(os.path.join(os.path.dirname(w2), "evil.txt")))
    odd = AD.Release({"tag_name": "v0.1.0", "assets": [{"name": "spectral_../../x_all.deb", "digest": "sha256:" + "0" * 64,
                                                        "browser_download_url": "http://127.0.0.1:1/x"}]})
    msg = problem(AD.fetch, AD.BY_ID["spectral"], odd, w2)
    check("a file name that could reach outside the download folder is refused", msg and "oddly" in msg, msg)
    api, AD.API = AD.API, "https://api.github.com"
    plain = AD.Release({"tag_name": "v1.0.0", "assets": [{"name": "nosums-1.0.0.tar.gz", "digest": "sha256:" + "0" * 64,
                                                          "browser_download_url": "http://example.invalid/x"}]})
    msg = problem(AD.fetch, other("nosums"), plain, w2)
    AD.API = api
    check("from GitHub itself, a download that is not https is refused", msg and "not https" in msg, msg)

    # ------------------------------------------------------------------ install, for real, into the made-up root
    script = AD.install_script(AD.BY_ID["openseason"], rel_dh, path, sha, how, w)
    check("the install script says what was checked, and runs the release's installer under sudo",
          "checked: sha256 %s" % sha[:16] in script and "sudo env PREFIX=" in script and "./install.sh --no-apt" in script)
    t0 = time.time()
    r = run(script, "\n")
    ver, how_ = AD.installed(AD.BY_ID["openseason"])
    launcher = os.path.join(ROOT, "usr", "local", "bin", "openseason")
    said = subprocess.run([launcher, "--version"], capture_output=True, text=True).stdout.strip() if os.path.exists(launcher) else ""
    check("Openseason 0.4.1 is installed from its release (%.0f s)" % (time.time() - t0),
          (ver, how_) == ("0.4.1", "installer") and said == "Openseason 0.4.1" and "Openseason 0.4.1 is installed." in r.stdout,
          (ver, how_, said, r.stdout[-600:], r.stderr[-600:]))
    check("the downloaded files are gone when the terminal closes", not os.path.exists(w), os.listdir(base))
    check("sudo ran the installer and nothing else", [ln.split()[0] for ln in open(SUDO_LOG).read().splitlines()] == ["env"],
          open(SUDO_LOG).read())
    st = AD.local_state()
    check("local_state: what is here, and when dpkg and apt's lists changed",
          st["apps"]["openseason"] == ("0.4.1", "installer") and st["apps"]["orbiter"] == (None, None)
          and isinstance(st["stamp"], tuple) and len(st["stamp"]) == 2, st)

    # ------------------------------------------------------------------ remove
    os.makedirs(os.path.join(ROOT, "usr", "local", "sbin"), exist_ok=True)
    open(os.path.join(ROOT, "usr", "local", "sbin", "openseason-power"), "w").close()
    r = run(AD.remove_script(AD.BY_ID["openseason"]), "n\n\n")
    check("removing asks once more, and No leaves it as it was", AD.installed(AD.BY_ID["openseason"])[0] == "0.4.1"
          and "Left as it was." in r.stdout, r.stdout[-300:])
    r = run(AD.remove_script(AD.BY_ID["openseason"]), "y\n\n")
    left = [p for p in AD.BY_ID["openseason"].paths() if os.path.lexists(p)]
    check("Yes removes exactly what the installer's --uninstall would (the power helper too)",
          AD.installed(AD.BY_ID["openseason"]) == (None, None) and not left and "Openseason is removed." in r.stdout, left)

    # ------------------------------------------------------------------ Spectral
    os.makedirs(os.path.dirname(AD.BY_HAND), exist_ok=True)
    open(AD.BY_HAND, "w").close()
    check("a Spectral set up by hand is seen as such (and left alone)", AD.installed(AD.BY_ID["spectral"]) == (None, "by hand"))
    os.remove(AD.BY_HAND)
    check("no Spectral at all: not here", AD.installed(AD.BY_ID["spectral"]) == (None, None))
    sp = AD.BY_ID["spectral"]
    r_s = AD.newest_release(sp)
    ws = AD.workdir(sp)
    pth, s_sha, s_how = AD.fetch(sp, r_s, ws)
    open(APT_LOG, "w").close()
    r = run(AD.install_script(sp, r_s, pth, s_sha, s_how, ws), "\n")
    check("Spectral's package is checked (GitHub's digest), then installed by apt", s_how == "GitHub's digest"
          and open(APT_LOG).read().strip() == "install " + pth and not os.path.exists(ws), open(APT_LOG).read())

    # ------------------------------------------------------------------ the apps' own packages
    with open(os.environ["FAKE_APT_SIM"], "w") as f:
        f.write("NOTE: This is only a simulation!\nInst python3-pygame [2.5.2-1] (2.6.1-1 Kali:kali-rolling [arm64])\n"
                "Inst python3 [3.14.7-3] (3.14.8-1 Kali:kali-rolling [arm64])\n"
                "Inst libsdl2-3.0-0 (3.2.20-1 Kali:kali-rolling [arm64])\nRemv libsdl2-2.0-0 [2.32.8-1]\n"
                "Conf python3-pygame (2.6.1-1 Kali:kali-rolling [arm64])\n")
    open(APT_LOG, "w").close()
    have, ups = AD.packages(["openseason", "orbiter"])
    call = open(APT_LOG).read().strip()
    check("the apps' own packages: only those installed, asked of apt as a simulation",
          have == ["python3-venv", "python3-pygame", "fonts-dejavu-core", "mpv"]
          and AD.split_plan(have, ups) == ([("python3-pygame", "2.5.2-1", "2.6.1-1")], [("python3", "3.14.7-3", "3.14.8-1")],
                                           [("libsdl2-3.0-0", None, "3.2.20-1")], [("libsdl2-2.0-0", "2.32.8-1", None)])
          and call == "-s -o Debug::NoLocking=1 install --only-upgrade python3-venv python3-pygame fonts-dejavu-core mpv",
          (have, ups, call))
    ps = AD.packages_script(have)
    check("updating them is apt-get update, then --only-upgrade of those packages: never a full upgrade",
          "sudo apt-get update && sudo apt-get install --only-upgrade python3-venv python3-pygame fonts-dejavu-core mpv" in ps
          and not any(w in ps.split() for w in ("upgrade", "dist-upgrade", "full-upgrade", "-y", "--yes")), ps)

    # ------------------------------------------------------------------ leftovers
    old = AD.workdir(AD.BY_ID["starfix"])
    os.utime(old, (time.time() - 2 * 86400,) * 2)
    AD.workdir(AD.BY_ID["starfix"])
    check("a download folder left by a terminal closed early goes a day later", not os.path.exists(old))
finally:
    server.terminate()
    print("GitHub was asked: %d times (%d release lists, %d downloads)" % (
        len(asked()), sum(1 for x in asked() if "/releases" in x), sum(1 for x in asked() if x.startswith("/dl/"))))
    shutil.rmtree(TMP, ignore_errors=True)
print("ALL PASS" if not FAILS else "%d FAILED: %s" % (len(FAILS), ", ".join(FAILS)))
sys.exit(1 if FAILS else 0)
