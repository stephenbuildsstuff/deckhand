# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Openseason's reader, for Know: PDF documents page by page (drawn by poppler's pdftoppm, which Kali has), and
EPUB, text and Markdown books as flowing text. Books are files in the library folders, or documents inside a
Kiwix book (a ZIM), copied out to this user's cache to be read.

The one thing kept about what you read is your place in each book, in a file only you can read, so a book opens
where you left it. "reader_remember": false in the settings keeps nothing; nothing is ever written to the log."""

import ast
import glob
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import time
import zipfile
from html.parser import HTMLParser

KINDS = {".pdf": "PDF", ".epub": "EPUB", ".txt": "TEXT", ".md": "TEXT", ".markdown": "TEXT"}
CACHE_MAX = 400 * 1024 * 1024            # documents copied out of Kiwix books, and drawn pages: the oldest go first


def kind_of(path):
    return KINDS.get(os.path.splitext(path)[1].lower(), "")


def have_pdf():
    return bool(shutil.which("pdftoppm") and shutil.which("pdfinfo"))


def cache_dir():
    d = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "openseason", "reader")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def trim_cache():
    d = cache_dir()
    files = sorted(((os.path.getmtime(p), os.path.getsize(p), p) for p in glob.glob(os.path.join(d, "*")) if os.path.isfile(p)))
    total = sum(f[1] for f in files)
    for _t, size, p in files:
        if total <= CACHE_MAX:
            break
        try:
            os.unlink(p)
            total -= size
        except OSError:
            pass


# --------------------------------------------------------------------------- what there is to read
def files(dirs):
    """Loose books in the library folders: [(path, title, kind, size)]."""
    out = {}
    for d in dirs:
        for p in glob.glob(os.path.join(d, "*")) + glob.glob(os.path.join(d, "*", "*")):
            k = kind_of(p)
            if k and os.path.isfile(p):
                try:
                    out[os.path.realpath(p)] = (p, os.path.splitext(os.path.basename(p))[0].replace("_", " "), k, os.path.getsize(p))
                except OSError:
                    pass
    return sorted(out.values(), key=lambda x: x[1].lower())


def _archive(path):
    from libzim.reader import Archive
    return Archive(path)


def zim_documents(path):
    """The documents inside a Kiwix book: [(entry path, title, by whom, kind, size)]. Kiwix's document libraries
    carry a list (database.js: title, author, files); any other book is looked through for PDFs and EPUBs."""
    a = _archive(path)
    out = []
    try:
        raw = bytes(a.get_entry_by_path("database.js").get_item().content).decode("utf-8", "replace")
        rows = ast.literal_eval(raw[raw.index("["):raw.rindex("]") + 1])
        for r in rows:
            fp = r.get("fp") or []
            for n, f in enumerate(fp if isinstance(fp, list) else [fp]):
                ep = "files/" + str(f)
                if not kind_of(ep) or not a.has_entry_by_path(ep):
                    continue
                title = str(r.get("ti") or f) + ((" (%d)" % (n + 1)) if n else "")
                out.append((ep, title, str(r.get("aut") or ""), kind_of(ep), a.get_entry_by_path(ep).get_item().size))
    except Exception:  # noqa: BLE001 - no list, or not one we can read: look through the book itself
        out = []
    if out:
        return out
    get = getattr(a, "get_entry_by_id", None) or getattr(a, "_get_entry_by_id", None)
    if get is None:
        return []
    for i in range(min(a.entry_count, 200000)):
        try:
            e = get(i)
            if e.is_redirect or not kind_of(e.path):
                continue
            it = e.get_item()
            if it.mimetype in ("application/pdf", "application/epub+zip"):
                title = e.title if e.title and e.title != e.path else os.path.splitext(os.path.basename(e.path))[0]
                out.append((e.path, title, "", kind_of(e.path), it.size))
        except Exception:  # noqa: BLE001
            continue
    return sorted(out, key=lambda x: x[1].lower())


def zim_extract(path, entry):
    """A document out of a Kiwix book, as a file in this user's cache (made once): its path."""
    key = hashlib.sha1(("%s\0%s\0%d" % (path, entry, os.path.getmtime(path))).encode()).hexdigest()[:20]
    out = os.path.join(cache_dir(), key + os.path.splitext(entry)[1].lower())
    if os.path.exists(out):
        os.utime(out, None)
        return out
    a = _archive(path)
    e = a.get_entry_by_path(entry)
    if e.is_redirect:
        e = e.get_redirect_entry()
    tmp = out + ".part"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(bytes(e.get_item().content))
    os.replace(tmp, out)
    trim_cache()
    return out


# --------------------------------------------------------------------------- PDF: pages as pictures
def pdf_info(path):
    """(pages, width, height) with the first page's size in points."""
    r = subprocess.run(["pdfinfo", path], capture_output=True, text=True, timeout=30)
    pages, w, h = 0, 612.0, 792.0
    for ln in r.stdout.splitlines():
        if ln.startswith("Pages:"):
            pages = int(ln.split()[1])
        elif ln.startswith("Page size:"):
            m = re.search(r"([\d.]+) x ([\d.]+)", ln)
            if m:
                w, h = float(m.group(1)), float(m.group(2))
    if pages <= 0:
        raise ValueError((r.stderr or "not a PDF this reader can open").strip().splitlines()[-1][:80])
    return pages, w, h


def pdf_page(path, page, width_px):
    """Page `page` (from 1) drawn `width_px` wide, as a picture file in the cache (made once): its path."""
    st = os.stat(path)
    key = hashlib.sha1(("%s\0%d\0%d\0%d\0%d" % (path, st.st_mtime_ns, st.st_size, page, width_px)).encode()).hexdigest()[:20]
    out = os.path.join(cache_dir(), "pg-" + key)
    if os.path.exists(out + ".jpg"):
        return out + ".jpg"
    r = subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-scale-to-x", str(int(width_px)), "-scale-to-y", "-1",
                        "-jpeg", "-jpegopt", "quality=88", "-singlefile", path, out + ".part"],
                       capture_output=True, text=True, timeout=90)
    if r.returncode != 0 or not os.path.exists(out + ".part.jpg"):
        raise ValueError((r.stderr or "the page could not be drawn").strip().splitlines()[-1][:80])
    os.chmod(out + ".part.jpg", 0o600)
    os.replace(out + ".part.jpg", out + ".jpg")
    return out + ".jpg"


# --------------------------------------------------------------------------- EPUB and text: chapters of paragraphs
class _Text(HTMLParser):
    BLOCK = ("p", "li", "h1", "h2", "h3", "h4", "h5", "div", "dd", "dt", "blockquote", "tr", "pre", "section")
    SKIP = ("script", "style", "nav", "svg", "head")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.cur, self.skip, self.head, self.title = [], [], 0, False, ""

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK or tag == "br":
            self.flush()
            self.head = tag in ("h1", "h2", "h3")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.flush()

    def handle_data(self, data):
        if not self.skip:
            self.cur.append(data)

    def flush(self):
        t = " ".join("".join(self.cur).split())
        if t:
            if self.head and not self.title:
                self.title = t
            self.out.append(("#" + t) if self.head else t)
        self.cur, self.head = [], False


def _paras(html):
    p = _Text()
    p.feed(html)
    p.flush()
    return p.title, p.out


def epub(path):
    """(title, [(chapter title, [paragraph, ...])]); a heading is a paragraph that starts with '#'."""
    z = zipfile.ZipFile(path)
    names = set(z.namelist())

    def read(n):
        return z.read(n).decode("utf-8", "replace")
    opf = None
    try:
        m = re.search(r'full-path="([^"]+)"', read("META-INF/container.xml"))
        opf = m.group(1) if m else None
    except KeyError:
        pass
    if opf is None or opf not in names:
        opf = next((n for n in sorted(names) if n.lower().endswith(".opf")), None)
    if opf is None:
        raise ValueError("not an EPUB this reader can open")
    doc = read(opf)
    base = os.path.dirname(opf)
    m = re.search(r"<dc:title[^>]*>(.*?)</dc:title>", doc, re.S)
    title = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", m.group(1))).strip()) if m else ""
    items = {}
    for tag in re.findall(r"<item\b[^>]*>", doc):
        i, h = re.search(r'\bid="([^"]+)"', tag), re.search(r'\bhref="([^"]+)"', tag)
        if i and h:
            items[i.group(1)] = h.group(1)
    chapters = []
    for ref in re.findall(r'<itemref\b[^>]*\bidref="([^"]+)"', doc):
        href = items.get(ref)
        if not href:
            continue
        from urllib.parse import unquote
        n = os.path.normpath(os.path.join(base, unquote(href.split("#")[0]))).replace(os.sep, "/")
        if n not in names:
            continue
        t, paras = _paras(read(n))
        if paras:
            chapters.append((t or "Part %d" % (len(chapters) + 1), paras))
    if not chapters:
        raise ValueError("this EPUB has no text this reader can show (it may be protected)")
    return title or os.path.splitext(os.path.basename(path))[0], chapters


def text_file(path):
    """A plain text or Markdown file as chapters: split at Markdown headings, or in runs of paragraphs."""
    with open(path, "rb") as f:
        raw = f.read(8 * 1024 * 1024).decode("utf-8", "replace")
    title = os.path.splitext(os.path.basename(path))[0].replace("_", " ")
    paras = [" ".join(b.split()) for b in re.split(r"\n\s*\n", raw.replace("\r\n", "\n"))]
    paras = [p for p in paras if p]
    chapters, cur, name = [], [], ""
    for p in paras:
        m = re.match(r"^#{1,3}\s+(.*)", p)
        if m or len(cur) >= 60:
            if cur:
                chapters.append((name or "Part %d" % (len(chapters) + 1), cur))
            cur, name = [], (m.group(1).strip() if m else "")
            if m:
                cur.append("#" + m.group(1).strip())
                continue
        cur.append(p)
    if cur:
        chapters.append((name or "Part %d" % (len(chapters) + 1), cur))
    if not chapters:
        raise ValueError("an empty file")
    return title, chapters


# --------------------------------------------------------------------------- your place in each book
def book_key(path, entry=None):
    return hashlib.sha1(("%s\0%s" % (os.path.realpath(path), entry or "")).encode()).hexdigest()[:16]


def _places_path(state_dir):
    return os.path.join(state_dir, "reading.json")


def places(state_dir):
    try:
        with open(_places_path(state_dir)) as f:
            v = json.load(f)
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def save_place(state_dir, key, place, write):
    """Keep `place` (a small dict) for a book; the 200 most recent are kept. `write` is store.write_private."""
    v = places(state_dir)
    v[key] = dict(place, t=int(time.time()))
    if len(v) > 200:
        for k in sorted(v, key=lambda k: v[k].get("t", 0))[:len(v) - 200]:
            v.pop(k, None)
    try:
        write(_places_path(state_dir), json.dumps(v))
    except OSError:
        pass


def forget_places(state_dir):
    try:
        os.unlink(_places_path(state_dir))
    except OSError:
        pass
