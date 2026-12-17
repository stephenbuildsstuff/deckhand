# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Openseason's offline library. Books are ZIM files, the format of the Kiwix library (Wikipedia, WikiMed, guides
and many more). Openseason reads a book's articles itself through python's libzim; what it cannot show as text
(pictures, PDF documents, a whole page with its links) opens in the browser through kiwix-serve, which Openseason
starts on this computer only (127.0.0.1), so nothing listens on the network.

Nothing here writes down what was searched or read."""

import glob
import importlib.util
import os
import shutil
import signal
import socket
import subprocess
import time
import urllib.parse

PORT = int(os.environ.get("OPENSEASON_LIBRARY_PORT") or 8098)


def dirs():
    home = os.path.expanduser("~")
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    return [os.path.join(base, "openseason", "library"), os.path.join(home, "Library"), "/usr/share/kiwix"]


def books():
    """Every finished book (a download in progress sits in .get/ until its checksum matched)."""
    return sorted({p for d in dirs() for p in glob.glob(os.path.join(d, "*.zim"))})


def have_reader():
    return importlib.util.find_spec("libzim") is not None


def have_server():
    return shutil.which("kiwix-serve") is not None


def _results(obj, start, count):
    """Entry paths from a search or a suggestion (libzim 4 names and result objects, or libzim 3 names and paths)."""
    f = getattr(obj, "get_results", None) or getattr(obj, "getResults")
    return [str(getattr(x, "path", x)) for x in f(start, count)]


def size_text(n):
    return ("%.1f GB" % (n / 1e9)) if n >= 1e9 else ("%d MB" % max(1, round(n / 1e6)))


def info(path):
    """A book's own title and its number of articles."""
    from libzim.reader import Archive
    a = Archive(path)
    title = ""
    try:
        title = bytes(a.get_metadata("Title")).decode("utf-8", "replace").strip()
    except Exception:  # noqa: BLE001 - a book without a title keeps its file name
        pass
    return title or os.path.basename(path)[:-4].replace("_", " "), a.article_count


def kind(mimetype):
    """What an entry is, for the results list: '' for an article Openseason shows itself."""
    m = (mimetype or "").split(";")[0].strip().lower()
    if m in ("text/html", "text/plain"):
        return ""
    if m == "application/pdf":
        return "PDF"
    if m.startswith("image/"):
        return "PICTURE"
    if m.startswith("video/") or m.startswith("audio/"):
        return "MEDIA"
    return "FILE"


def search(path, text, count=40):
    """Titles that match first, then the book's full-text index when it has one: [(entry path, title, kind)]."""
    from libzim.reader import Archive
    from libzim.suggestion import SuggestionSearcher
    a = Archive(path)
    seen, out = set(), []

    def add(p):
        if p in seen:
            return
        seen.add(p)
        try:
            e = a.get_entry_by_path(p)
            it = (e.get_redirect_entry() if e.is_redirect else e).get_item()
            out.append((p, e.title or p, kind(it.mimetype)))
        except Exception:  # noqa: BLE001 - a broken entry is left out
            pass
    for p in _results(SuggestionSearcher(a).suggest(text), 0, count):
        add(p)
    if len(out) < count and getattr(a, "has_fulltext_index", False):
        from libzim.search import Query, Searcher
        for p in _results(Searcher(a).search(Query().set_query(text)), 0, count - len(out)):
            add(p)
    return out


def read(path, entry_path):
    """(title, the article as plain text); ValueError when it is not an article."""
    from libzim.reader import Archive
    a = Archive(path)
    e = a.get_entry_by_path(entry_path)
    if e.is_redirect:
        e = e.get_redirect_entry()
    it = e.get_item()
    if kind(it.mimetype):
        raise ValueError("not an article")
    raw = bytes(it.content).decode("utf-8", "replace")
    return e.title, (html_text(raw) if "html" in it.mimetype else raw)


def html_text(html):
    """An article's HTML as plain paragraphs (headings in capitals); scripts, styles and tables left out."""
    from html.parser import HTMLParser

    class P(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.out, self.cur, self.skip, self.head = [], [], 0, False

        def handle_starttag(self, tag, attrs):
            if tag in ("script", "style", "table", "sup", "nav", "figure"):
                self.skip += 1
            elif tag in ("p", "li", "h1", "h2", "h3", "h4", "br", "div", "dd", "dt"):
                self.flush()
                self.head = tag in ("h1", "h2", "h3", "h4")

        def handle_endtag(self, tag):
            if tag in ("script", "style", "table", "sup", "nav", "figure"):
                self.skip = max(0, self.skip - 1)
            elif tag in ("p", "li", "h1", "h2", "h3", "h4", "div", "dd", "dt"):
                self.flush()

        def handle_data(self, data):
            if not self.skip:
                self.cur.append(data)

        def flush(self):
            t = " ".join("".join(self.cur).split())
            if t:
                self.out.append(t.upper() if self.head else t)
            self.cur, self.head = [], False

    p = P()
    p.feed(html)
    p.flush()
    return "\n\n".join(p.out)


# --------------------------------------------------------------------------- kiwix-serve, on this computer only
def url(path=None, entry=None):
    """The library's address in the browser: its front page, a book, or one entry of a book."""
    root = "http://127.0.0.1:%d" % PORT
    if not path:
        return root + "/"
    name = urllib.parse.quote(os.path.basename(path)[:-4])
    return "%s/content/%s/%s" % (root, name, urllib.parse.quote(entry or "", safe="/"))


def _answers():
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=0.3):
            return True
    except OSError:
        return False


def _ours(rundir):
    """The pid of the kiwix-serve Openseason started, if it still runs."""
    try:
        with open(os.path.join(rundir, "kiwix-serve.pid")) as f:
            pid = int(f.read().strip())
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            cmd = f.read().split(b"\0")
        if os.stat("/proc/%d" % pid).st_uid == os.getuid() and cmd and os.path.basename(cmd[0]) == b"kiwix-serve":
            return pid
    except (OSError, ValueError):
        pass
    return None


def serving(rundir):
    return bool(_ours(rundir)) and _answers()


def start(rundir, env=None):
    """kiwix-serve with every book, listening on 127.0.0.1 only. True when it answers (it keeps running after
    Openseason closes, for a page still open in the browser; 'Stop the library server' ends it)."""
    if serving(rundir):
        return True
    if _answers():
        raise OSError("port %d is in use by another program" % PORT)
    exe, bks = shutil.which("kiwix-serve"), books()
    if not exe or not bks:
        return False
    with open(os.path.join(rundir, "kiwix-serve.log"), "ab") as log:
        p = subprocess.Popen([exe, "--address=127.0.0.1", "--port=%d" % PORT] + bks, cwd=os.path.expanduser("~"),
                             env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    with open(os.path.join(rundir, "kiwix-serve.pid"), "w") as f:
        f.write(str(p.pid))
    for _ in range(60):
        if _answers():
            return True
        if p.poll() is not None:
            return False
        time.sleep(0.1)
    return _answers()


def stop(rundir):
    pid = _ours(rundir)
    if pid:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            return False
    try:
        os.remove(os.path.join(rundir, "kiwix-serve.pid"))
    except OSError:
        pass
    return bool(pid)
