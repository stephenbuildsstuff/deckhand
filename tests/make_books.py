#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Made-up books for the reader's tests: a three-page PDF, an EPUB of three chapters, a text file, and a Kiwix
"documents" book (a ZIM with a database.js list and PDFs under files/).
   make_books.py FOLDER"""
import os
import sys
import zipfile


def pdf(pages):
    """A small, well-formed PDF: one list of lines per page."""
    objs = ["<</Type/Catalog/Pages 2 0 R>>", None, "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    kids = []
    for lines in pages:
        text = "BT /F1 18 Tf 50 740 Td 22 TL " + " ".join("(%s) Tj T*" % ln.replace("(", "[").replace(")", "]") for ln in lines) + " ET"
        objs.append("<</Length %d>>stream\n%s\nendstream" % (len(text), text))
        objs.append("<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents %d 0 R/Resources<</Font<</F1 3 0 R>>>>>>" % len(objs))
        kids.append(len(objs))
    objs[1] = "<</Type/Pages/Kids[%s]/Count %d>>" % (" ".join("%d 0 R" % k for k in kids), len(kids))
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs):
        offs.append(len(out))
        out += ("%d 0 obj%s endobj\n" % (i + 1, o)).encode()
    x = len(out)
    out += ("xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)).encode()
    out += b"".join(("%010d 00000 n \n" % o).encode() for o in offs)
    out += ("trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)).encode()
    return out


def epub(path, title, chapters):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:'
                   'opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" '
                   'media-type="application/oebps-package+xml"/></rootfiles></container>')
        items = "".join('<item id="c%d" href="text/ch%d.xhtml" media-type="application/xhtml+xml"/>' % (i, i) for i in range(len(chapters)))
        spine = "".join('<itemref idref="c%d"/>' % i for i in range(len(chapters)))
        z.writestr("OEBPS/content.opf", '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>%s</dc:title></metadata>'
                   '<manifest>%s</manifest><spine>%s</spine></package>' % (title, items, spine))
        for i, (name, paras) in enumerate(chapters):
            z.writestr("OEBPS/text/ch%d.xhtml" % i, "<html><head><title>x</title><style>p{}</style></head><body><h1>%s</h1>%s"
                       "<script>never()</script></body></html>" % (name, "".join("<p>%s</p>" % p for p in paras)))


LOREM = ("Keep the fire small and the shelter smaller: heat you do not make is heat you do not have to feed. "
         "Site it out of the wind, off the low ground where cold air pools, and near but not under standing dead wood.")


def make(folder):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "Signal_card.pdf"), "wb") as f:
        f.write(pdf([["SIGNAL CARD - page one", "Three of anything is a call for help.", "Whistle: three blasts, wait, repeat."],
                     ["SIGNAL CARD - page two", "Mirror: sweep the horizon slowly."],
                     ["SIGNAL CARD - page three", "Ground to air: a large X means unable to proceed."]]))
    epub(os.path.join(folder, "Field_notes.epub"), "Field Notes: Shelter &amp; Fire",
         [("Shelter", [LOREM] * 9), ("Fire", ["Tinder, kindling, fuel: gather all three before you strike."] + [LOREM] * 14),
          ("Water", ["Clear is not clean. Treat every source."])])
    with open(os.path.join(folder, "Knots.md"), "w") as f:
        f.write("# Knots\n\nThe bowline makes a fixed loop.\n\n## Hitches\n\nThe clove hitch holds a line to a post.\n")
    try:
        from libzim.writer import Creator, Item, StringProvider, Hint
    except ImportError:
        return

    class It(Item):
        def __init__(self, path, title, content, mime):
            super().__init__()
            self.p, self.t, self.c, self.m = path, title, content, mime

        def get_path(self):
            return self.p

        def get_title(self):
            return self.t

        def get_mimetype(self):
            return self.m

        def get_contentprovider(self):
            return StringProvider(self.c)

        def get_hints(self):
            return {Hint.FRONT_ARTICLE: self.m == "text/html"}
    db = ("var DATABASE = [\n{'_id': '00000', 'ti': 'Purifying Water During an Emergency', 'dsc': 'Boiling and bleach', "
          "'aut': 'A Health Department', 'fp': ['Water (1).pdf']},\n{'_id': '00001', 'ti': 'Emergency Shelters', "
          "'dsc': 'A field guide', 'aut': 'A Forest Service', 'fp': ['Shelter.pdf']},\n];\n")
    with Creator(os.path.join(folder, "survival_docs.zim")).config_indexing(False, "eng") as c:
        c.set_mainpath("mainPage")
        c.add_item(It("mainPage", "Survival documents", "<html><body><div id='app'></div></body></html>", "text/html"))
        c.add_item(It("database.js", "database.js", db, "text/javascript"))
        c.add_item(It("files/Water (1).pdf", "files/Water (1).pdf", pdf([["PURIFYING WATER", "Boil for one minute."], ["Page two", "Or use bleach."]]), "application/pdf"))
        c.add_item(It("files/Shelter.pdf", "files/Shelter.pdf", pdf([["EMERGENCY SHELTERS", "Lean-to, debris hut, snow trench."]]), "application/pdf"))
        for k, v in (("Title", "Survival Documents"), ("Language", "eng"), ("Description", "made up"), ("Creator", "test"),
                     ("Publisher", "test"), ("Name", "survival_docs"), ("Date", "2026-01-01")):
            c.add_metadata(k, v)


if __name__ == "__main__":
    make(sys.argv[1])
