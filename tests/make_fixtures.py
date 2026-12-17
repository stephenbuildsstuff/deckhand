#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Made-up apps for tests: .desktop entries under SHARE/applications whose Exec only writes down that it was
started (tests/fake_app.sh). Icons: any .png or .svg in $FIXTURE_ICONS named after an app id is used; the
others get Openseason's monograms.

usage: make_fixtures.py SHARE FAKE_APP [KALI_MENU_FILE [HOME]]
"""

import json
import os
import shutil
import sys

APPS = [  # id, name, comment
    ("spectral", "Spectral", "Receive, decode, transmit, Bluetooth and Wi-Fi in one D-pad app"),
    ("orbiter", "Orbiter", "SiriusXM player for the uConsole"),
    ("starfix", "Starfix", "Offline map with GPS, tracks, TAK and mesh nodes"),
    ("terminal", "Terminal", "Use the command line"),
    ("gnuradio", "GNU Radio", "Build software radios from blocks"),
    ("files", "Files", "Browse the file system"),
    ("browser", "Web Browser", "Browse the web"),
    ("editor", "Text Editor", "Edit text files"),
    ("taskmanager", "Task Manager", "See what is running"),
    ("notes", "Field Notes", "A notebook for the road"),
]


def main():
    share, fake = sys.argv[1], sys.argv[2]
    icons = os.environ.get("FIXTURE_ICONS")
    os.makedirs(os.path.join(share, "applications"), exist_ok=True)
    for app_id, name, comment in APPS:
        icon = "openseason-test-none-%s" % app_id
        for ext, sub in ((".svg", "scalable"), (".png", "128x128")):
            src = os.path.join(icons, app_id + ext) if icons else None
            if src and os.path.isfile(src):
                dst = os.path.join(share, "icons", "hicolor", sub, "apps")
                os.makedirs(dst, exist_ok=True)
                shutil.copy(src, os.path.join(dst, app_id + ext))
                icon = app_id
                break
        with open(os.path.join(share, "applications", app_id + ".desktop"), "w") as f:
            f.write("[Desktop Entry]\nType=Application\nName=%s\nComment=%s\nExec=%s %s %%U\nIcon=%s\nTerminal=false\n"
                    % (name, comment, fake, app_id, icon))
    with open(os.path.join(share, "applications", "hidden.desktop"), "w") as f:
        f.write("[Desktop Entry]\nType=Application\nName=Hidden\nExec=%s hidden\nHidden=true\n" % fake)
    with open(os.path.join(share, "applications", "openseason.desktop"), "w") as f:
        f.write("[Desktop Entry]\nType=Application\nName=Openseason\nExec=%s openseason\n" % fake)


KALI_TOOLS = [  # id, the command Kali's menu runs, categories
    ("nmap", "nmap", "kali-network-information;kali-network-service-discovery"),
    ("masscan", "masscan --help", "kali-network-information"),
    ("whatweb", "whatweb -h", "kali-web-scanning"),
    ("nikto", "nikto -h", "kali-web-scanning"),
    ("wifite", "wifite --help", "kali-wifi"),
    ("aircrack-ng", "aircrack-ng --help", "kali-wifi-credential-access"),
    ("hydra", "hydra -h", "kali-brute-force;kali-credential-access"),
    ("john", "john", "kali-password-cracking"),
    ("hashcat", "hashcat -h", "kali-password-cracking"),
    ("searchsploit", "searchsploit", "kali-initial-access"),
    ("enum4linux", "enum4linux -h", "kali-network-service-discovery"),
]
KALI_DIRS = {"reconnaissance": "01 - Reconnaissance", "network-information": "\u2022 Network Information",
             "web-scanning": "\u2022 Web Scanning", "wifi": "\u2022 WiFi", "initial-access": "03 - Initial Access",
             "credential-access": "08 - Credential Access", "brute-force": "\u2022 Brute Force",
             "password-cracking": "\u2022 Password Cracking", "wifi-credential-access": "\u2022 WiFi",
             "discovery": "09 - Discovery", "network-service-discovery": "\u2022 Network Service Discovery"}
KALI_TREE = [("reconnaissance", ["network-information", "web-scanning", "wifi"]), ("initial-access", []),
             ("credential-access", ["brute-force", "password-cracking", "wifi-credential-access"]),
             ("discovery", ["network-service-discovery"])]


def kali_menu(share, menu_path):
    """A small Kali menu laid out like the real one: groups, sub-groups, their names and tool entries."""
    dd = os.path.join(share, "desktop-directories")
    os.makedirs(dd, exist_ok=True)
    for k, name in KALI_DIRS.items():
        with open(os.path.join(dd, "kali-%s.directory" % k), "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nName=%s\nType=Directory\nIcon=kali-%s\n" % (json.loads('"%s"' % name), k))

    def menu(k, subs, depth):
        pad = "  " * depth
        out = "%s<Menu>\n%s  <Name>%s</Name>\n%s  <Directory>kali-%s.directory</Directory>\n" % (pad, pad, k, pad, k)
        out += "%s  <Include><And><Category>kali-%s</Category></And></Include>\n" % (pad, k)
        for sub in subs:
            out += menu(sub, [], depth + 1)
        return out + "%s</Menu>\n" % pad
    xml = "<!DOCTYPE Menu PUBLIC \"-//freedesktop//DTD Menu 1.0//EN\" \"http://www.freedesktop.org/standards/menu-spec/menu-1.0.dtd\">\n"
    xml += "<Menu>\n  <Name>Applications</Name>\n" + "".join(menu(k, subs, 1) for k, subs in KALI_TREE) + "</Menu>\n"
    with open(menu_path, "w") as f:
        f.write(xml)
    for tid, cmd, cats in KALI_TOOLS:
        with open(os.path.join(share, "applications", "kali-%s.desktop" % tid), "w") as f:
            f.write("[Desktop Entry]\nName=%s\nEncoding=UTF-8\nExec=/usr/share/kali-menu/exec-in-shell \"%s\"\n"
                    "Icon=kali-%s\nStartupNotify=false\nTerminal=true\nType=Application\nCategories=%s;\n"
                    % (tid, cmd, tid, cats))
    # the two other kinds the real menu has: a windowed tool that starts as root, and the entry for one not installed
    with open(os.path.join(share, "applications", "kali-legion.desktop"), "w") as f:
        f.write("[Desktop Entry]\nName=legion\nExec=pkexec legion\nIcon=kali-legion\nTerminal=false\n"
                "Type=Application\nCategories=kali-web-scanning;\n")
    with open(os.path.join(share, "applications", "kali-maltego.desktop"), "w") as f:
        f.write("[Desktop Entry]\nName=maltego (installer)\nExec=/usr/share/kali-menu/exec-in-shell "
                "\"/usr/share/kali-menu/install-packages maltego\"\nIcon=kali-maltego\nTerminal=true\n"
                "Type=Application\nCategories=kali-wifi;\n")


def waypoints(home):
    """Starfix's waypoint file with three public places in central Denver."""
    d = os.path.join(home, ".local", "share", "starfix")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "waypoints.json"), "w") as f:
        json.dump([{"name": "Trailhead", "lat": 39.7420, "lon": -104.9790, "t": 0},
                   {"name": "Water", "lat": 39.7450, "lon": -104.9900, "t": 0},
                   {"name": "Camp", "lat": 39.7300, "lon": -104.9700, "t": 0}], f)


# a one-page PDF ("documents" in a book open in the browser, not in Openseason's reader)
PDF = ("%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
       "3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 120]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
       "4 0 obj<</Length 52>>stream\nBT /F1 14 Tf 20 60 Td (Boil 1 minute, 3 above 6500 ft) Tj ET\nendstream endobj\n"
       "5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")


def book(home):
    """A tiny offline book (.zim) for the Know pillar, when python's libzim is installed."""
    try:
        from libzim.writer import Creator, Hint, Item, StringProvider
    except ImportError:
        return False

    class Page(Item):
        def __init__(self, path, title, html, mimetype="text/html"):
            super().__init__()
            self.path, self.title, self.html, self.mimetype = path, title, html, mimetype

        def get_path(self):
            return self.path

        def get_title(self):
            return self.title

        def get_mimetype(self):
            return self.mimetype

        def get_contentprovider(self):
            return StringProvider(self.html)

        def get_hints(self):
            return {Hint.FRONT_ARTICLE: True}

    pages = [("Water_purification", "Water purification",
              "<h1>Water purification</h1><p>Bring clear water to a rolling boil for one minute, or three minutes above "
              "6,500 feet. Let it cool covered.</p><h2>Filters</h2><p>A 0.1 micron filter removes bacteria and protozoa "
              "but not viruses.</p><table><tr><td>left out</td></tr></table>"),
             ("Knots", "Knots", "<h1>Knots</h1><p>The bowline makes a fixed loop that does not slip.</p>"
                                "<ul><li>Clove hitch</li><li>Taut-line hitch</li></ul>"),
             ("First_aid", "First aid", "<h1>First aid</h1><p>Check the scene, then the person.</p>"),
             ("docs/boiling-card.pdf", "Emergency card: boiling times", PDF, "application/pdf")]
    lib = os.path.join(home, "Library")
    os.makedirs(lib, exist_ok=True)
    with Creator(os.path.join(lib, "field_guide.zim")).config_indexing(True, "eng") as c:
        c.set_mainpath("First_aid")
        for p in pages:
            c.add_item(Page(*p))
        for k, v in (("Title", "Field Guide"), ("Name", "openseason_field_guide"), ("Language", "eng"),
                     ("Creator", "Openseason tests"), ("Description", "Test book")):
            c.add_metadata(k, v)
    return True


if __name__ == "__main__":
    main()
    if len(sys.argv) > 3:
        kali_menu(sys.argv[1], sys.argv[3])
    if len(sys.argv) > 4:
        waypoints(sys.argv[4])
        print("book:", book(sys.argv[4]))
