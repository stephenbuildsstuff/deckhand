#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""A stand-in for Spectral's page server, for tests: answers like radio_hub on 127.0.0.1:PORT (same Host and token
rules) with made-up bands, a receiver that tunes, the AIO power switches and a radar of made-up devices. Every
POSTed action is written to RECORD.

usage: fake_hub.py PORT RECORD.json
"""

import http.server
import json
import secrets
import sys
import threading
import time

PORT, RECORD = int(sys.argv[1]), sys.argv[2]
TOKEN = secrets.token_hex(16)
HOSTS = ("127.0.0.1:%d" % PORT, "localhost:%d" % PORT)
BANDS = {"fm": ("FM broadcast", "wfm", [88.5, 90.1, 101.1]), "noaa": ("NOAA weather", "nfm", [162.4, 162.425, 162.45, 162.475, 162.5, 162.525, 162.55]),
         "air": ("Aviation", "am", [118.1, 119.5, 121.5]), "marine": ("Marine VHF", "nfm", [156.8, 156.45]),
         "frs": ("FRS / GMRS", "nfm", [462.5625, 462.5875])}
state = {"mode": "idle", "band": None, "i": 0, "f": None, "vol": 0.6, "sql": 2, "scan": False,
         "rails": {"GPS": True, "LORA": True, "SDR": True, "USB": False}}
done = []
lock = threading.Lock()
wx = {"on": False, "since": None}
ALERT = RECORD + ".alert"            # a test makes this file: a made-up tornado warning is then in force


def wx_json(f):
    now = time.time()
    active = []
    if wx["on"] and __import__("os").path.exists(ALERT):
        active = [{"raw": "ZCZC-WXR-TOR-008031-008005+0045-3461815-KXYZ/NWS-", "org": "WXR", "org_name": "National Weather Service",
                   "event": "TOR", "event_name": "Tornado Warning", "kind": "warning", "areas": ["008031", "008005"],
                   "states": ["CO"], "issued": now - 300, "expires": now + 2400, "station": "KXYZ/NWS", "conf": "voted",
                   "heard": now - 5}]
    old = [{"raw": "ZCZC-WXR-RWT-008031+0015-3431700-KXYZ/NWS-", "org": "WXR", "org_name": "National Weather Service",
            "event": "RWT", "event_name": "Required Weekly Test", "kind": "test", "areas": ["008031"], "states": ["CO"],
            "issued": now - 3 * 86400, "expires": now - 3 * 86400 + 900, "station": "KXYZ/NWS", "conf": "voted",
            "heard": now - 3 * 86400}]
    return {"have": True, "on": wx["on"], "hearing": wx["on"] and f is not None, "tuned": f is not None and 162.39 <= f <= 162.56,
            "station": wx["on"] and f is not None and 162.39 <= f <= 162.56, "note": "the strongest station is on channel 7 of 7" if wx["on"] else "",
            "since": wx["since"], "tone_at": None, "active": active, "recent": active + old}
RADAR = [{"k": "ble", "h": "iPhone/iPad/Mac", "m": 3.1}, {"k": "ble", "h": "iPhone/iPad/Mac", "m": 6.0},
         {"k": "ble", "h": "AirPods/Beats", "m": 2.2}, {"k": "ble", "h": "Tile", "m": 4.4, "tag": {"st": "near", "sep": False}},
         {"k": "ble", "h": "FIND MY TAG", "m": 1.4, "tag": {"st": "away", "sep": True}}, {"k": "ble", "h": "Samsung", "m": 9.0},
         {"k": "wifi", "h": "Wi-Fi network", "m": 12.0}, {"k": "wifi", "h": "Wi-Fi network", "m": 20.0},
         {"k": "ble", "h": "Sonos", "m": 7.5}]


def st_json(radar):
    with lock:
        out = {"mode": {"mode": state["mode"]}, "running": ["digi-listen"] if state["mode"] == "listen" else [],
               "kit": {"bat": 82, "rails": dict(state["rails"]), "t": time.time()}, "now": time.time()}
        if state["mode"] == "listen":
            b = BANDS[state["band"]] if state["band"] else ("Tuned", "nfm", [state["f"]])
            f = state["f"] if state["band"] is None else b[2][state["i"] % len(b[2])]
            out["data"] = {"freq": f, "mode": b[1].upper(), "chl": "CH %d" % (state["i"] + 1) if state["band"] else "",
                           "g": {"name": b[0]}, "level": -62.0, "floor": -88.0, "open": True, "vol": state["vol"],
                           "sql": state["sql"], "scan": state["scan"]}
        out["wx"] = wx_json((out.get("data") or {}).get("freq"))
    if radar:
        out["radar"] = {"on": True, "devs": RADAR}
    return out


def act(a):
    w = a.get("a")
    with lock:
        if w == "listen":
            state.update(mode="listen", band=a.get("g"), i=0)
            return True, "starting the receiver"
        if w == "tune":
            state.update(mode="listen", band=None, f=float(a["mhz"]))
            return True, "tuned"
        if w == "quiet":
            state.update(mode="idle", scan=False)
            return True, "radio stopped"
        if w == "lcmd":
            c = a.get("c") or {}
            if c.get("cmd") == "next":
                state["i"] += int(c.get("d") or 1)
            elif c.get("cmd") == "adj" and c.get("k") == "vol":
                state["vol"] = max(0.0, min(1.0, state["vol"] + 0.05 * int(c.get("d") or 0)))
            elif c.get("cmd") == "scan":
                state["scan"] = not state["scan"]
            return True, ""
        if w == "wx_on":
            wx.update(on=True, since=time.time())
            if not (state["mode"] == "listen" and state["band"] == "noaa"):
                state.update(mode="listen", band="noaa", i=6)
                return True, "watching for weather and emergency alerts; the receiver goes to NOAA weather"
            return True, "watching for weather and emergency alerts"
        if w == "wx_off":
            wx.update(on=False, since=None)
            return True, "weather watch off"
        if w == "rail" and a.get("name") in state["rails"]:
            state["rails"][a["name"]] = bool(a.get("on"))
            return True, "%s %s" % (a["name"], "on" if a.get("on") else "off")
    return False, "unknown"


class H(http.server.BaseHTTPRequestHandler):
    def send_json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.headers.get("Host") not in HOSTS:
            return self.send_json({}, 403)
        path, _, q = self.path.partition("?")
        if path == "/":
            b = ('<html><head><meta name="digi-token" content="%s"></head></html>' % TOKEN).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            return self.wfile.write(b)
        if path == "/api/meta":
            return self.send_json({"version": 5, "bands": [[k, v[0], v[1], len(v[2]), 0] for k, v in BANDS.items()]})
        if path == "/api/state":
            return self.send_json(st_json("radar=1" in q))
        return self.send_json({}, 404)

    def do_POST(self):
        if self.headers.get("Host") not in HOSTS or self.headers.get("X-Digi-Token") != TOKEN or \
                self.headers.get("Origin") not in ("http://%s" % h for h in HOSTS):
            return self.send_json({}, 403)
        a = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        ok, msg = act(a)
        with lock:
            done.append(a)
            with open(RECORD, "w") as f:
                json.dump(done, f)
        self.send_json({"ok": ok, "msg": msg, "x": None})

    def log_message(self, *a):
        pass


http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
