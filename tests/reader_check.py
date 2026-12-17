#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The reader's files, without a screen, on made-up books.
   venv/bin/python tests/reader_check.py"""
import os
import stat
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, HERE)
T = tempfile.mkdtemp()
os.environ["XDG_CACHE_HOME"] = os.path.join(T, "cache")
import make_books  # noqa: E402
import reader as R  # noqa: E402
import store as S  # noqa: E402

bad = 0


def check(name, ok, extra=""):
    global bad
    print(("PASS " if ok else "FAIL ") + name + ((" " + str(extra)) if extra and not ok else ""))
    bad += 0 if ok else 1


lib = os.path.join(T, "Library")
make_books.make(lib)
fs = R.files([lib, os.path.join(T, "nowhere")])
check("loose books are found, by kind", [(f[1], f[2]) for f in fs] == [("Field notes", "EPUB"), ("Knots", "TEXT"), ("Signal card", "PDF")], fs)
check("a ZIM is not a loose book", not any(f[0].endswith(".zim") for f in fs))

zim = os.path.join(lib, "survival_docs.zim")
if os.path.exists(zim):
    docs = R.zim_documents(zim)
    check("a documents book lists its documents by title and author",
          [(d[1], d[2], d[3]) for d in docs] == [("Purifying Water During an Emergency", "A Health Department", "PDF"),
                                                 ("Emergency Shelters", "A Forest Service", "PDF")], docs)
    p1 = R.zim_extract(zim, docs[0][0])
    check("a document is copied out to the cache, yours alone", p1.startswith(os.path.join(T, "cache", "openseason", "reader"))
          and stat.S_IMODE(os.stat(p1).st_mode) == 0o600 and open(p1, "rb").read(5) == b"%PDF-")
    m = os.path.getmtime(p1)
    check("... once", R.zim_extract(zim, docs[0][0]) == p1 and len([f for f in os.listdir(os.path.dirname(p1)) if f.endswith(".pdf")]) == 1 and m <= os.path.getmtime(p1))
    check("two books' places have different keys", R.book_key(zim, docs[0][0]) != R.book_key(zim, docs[1][0]))
else:
    print("(no libzim writer here: the Kiwix book half is skipped)")

pdf = os.path.join(lib, "Signal_card.pdf")
if R.have_pdf():
    n, w, h = R.pdf_info(pdf)
    check("a PDF's pages and size", (n, round(w), round(h)) == (3, 612, 792), (n, w, h))
    pg = R.pdf_page(pdf, 2, 900)
    import struct
    data = open(pg, "rb").read()
    i = data.index(b"\xff\xc0")
    hh, ww = struct.unpack(">HH", data[i + 5:i + 9])
    check("a page is drawn at the width asked for", ww == 900 and 1100 < hh < 1230, (ww, hh))
    check("... once (the same file again)", R.pdf_page(pdf, 2, 900) == pg and stat.S_IMODE(os.stat(pg).st_mode) == 0o600)
    brk = os.path.join(T, "broken.pdf")
    open(brk, "w").write("not a pdf at all")
    try:
        R.pdf_info(brk)
        check("a damaged PDF is refused with a reason", False)
    except ValueError as e:
        check("a damaged PDF is refused with a reason", bool(str(e)))
else:
    print("(no poppler here: the PDF half is skipped)")

title, ch = R.epub(os.path.join(lib, "Field_notes.epub"))
check("an EPUB's title (entities read) and chapters in order", title == "Field Notes: Shelter & Fire" and [c[0] for c in ch] == ["Shelter", "Fire", "Water"], (title, [c[0] for c in ch]))
check("headings are marked, scripts and styles left out", ch[0][1][0] == "#Shelter" and not any("never()" in p or "p{}" in p for c in ch for p in c[1]))
brk = os.path.join(T, "broken.epub")
open(brk, "w").write("nope")
try:
    R.epub(brk)
    check("a damaged EPUB is refused", False)
except Exception:  # noqa: BLE001
    check("a damaged EPUB is refused", True)
title, ch = R.text_file(os.path.join(lib, "Knots.md"))
check("a Markdown file splits at its headings", [c[0] for c in ch] == ["Knots", "Hitches"], ch)

state = os.path.join(T, "state")
os.makedirs(state)
for i in range(205):
    R.save_place(state, "k%03d" % i, {"p": i + 1, "n": 300}, S.write_private)
v = R.places(state)
check("places are kept, the 200 most recent", len(v) == 200 and "k204" in v and v["k204"]["p"] == 205)
check("... in a file that is yours alone", stat.S_IMODE(os.stat(os.path.join(state, "reading.json")).st_mode) == 0o600)
R.forget_places(state)
check("forgetting removes the file", not os.path.exists(os.path.join(state, "reading.json")) and R.places(state) == {})

R.CACHE_MAX = 1
R.trim_cache()
check("the cache is cleared past its size", not [f for f in os.listdir(R.cache_dir())])
print("ALL PASS" if not bad else "%d FAILED" % bad)
sys.exit(1 if bad else 0)
