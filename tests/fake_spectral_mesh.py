#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""A stand-in for Spectral's two mesh engines, for tests: answers brief, state, msgs, read and send on mesh-mc.sock
and mesh-mt.sock in DIR with made-up conversations, and records every op it was asked for and every text sent.
Nothing here asks for or carries a position.

usage: fake_spectral_mesh.py DIR RECORD.json
"""

import json
import os
import socketserver
import sys
import threading
import time

NOW = time.time()
THREADS = {
    "mc": [{"id": "mc:public", "kind": "channel", "name": "Public", "unread": 2},
           {"id": "mc:dm:Ridge Repeater", "kind": "dm", "name": "Ridge Repeater", "unread": 0}],
    "mt": [{"id": "mt:0", "kind": "channel", "name": "LongFast", "unread": 1}],
}
MSGS = {
    "mc:public": [("Trail Crew", "Water at the north fork is running clear", 1800, False),
                  ("Base Camp", "Weather turning after 4, head down early", 600, False)],
    "mc:dm:Ridge Repeater": [("me", "Thanks for the relay", 7200, True)],
    "mt:0": [("Hiker 7", "Anyone on the summit trail?", 300, False)],
}
ON = {"mc": True, "mt": False}
asked, sent = {}, []
lock = threading.Lock()


def record(path):
    with open(path, "w") as f:
        json.dump({"asked": asked, "sent": sent}, f)


def answer(mesh, req, path):
    op = str(req.get("op"))
    with lock:
        asked[op] = asked.get(op, 0) + 1
        if op == "send":
            sent.append({"thread": req.get("thread"), "text": req.get("text"), "keys": sorted(req.keys())})
            MSGS.setdefault(req.get("thread"), []).append(("me", req.get("text"), 0, True))
        record(path)
    ts = THREADS[mesh]
    if op == "brief":
        return {"ok": True, "mesh": mesh, "on": ON[mesh], "connecting": not ON[mesh], "unread": sum(t["unread"] for t in ts)}
    if op == "state":
        out = []
        for t in ts:
            ms = MSGS.get(t["id"], [])
            last = ms[-1] if ms else None
            out.append(dict(t, mesh=mesh, last=(NOW - last[2]) if last else None, prev=last[1] if last else ""))
        return {"ok": True, "mesh": mesh, "on": ON[mesh], "threads": out, "unread": sum(t["unread"] for t in ts)}
    if op == "msgs":
        return {"ok": True, "msgs": [{"id": i, "thread": req.get("thread"), "from": w, "name": w, "text": tx,
                                      "t": NOW - ago, "out": o, "status": "delivered" if o else None}
                                     for i, (w, tx, ago, o) in enumerate(MSGS.get(req.get("thread"), []))]}
    if op == "read":
        for t in ts:
            if t["id"] == req.get("thread"):
                t["unread"] = 0
        return {"ok": True}
    if op == "send":
        return {"ok": True, "id": "p1"}
    return {"ok": False, "err": "unknown op"}


def serve(mesh, sock, path):
    class H(socketserver.StreamRequestHandler):
        def handle(self):
            req = json.loads(self.rfile.readline(65536))
            self.wfile.write((json.dumps(answer(mesh, req, path)) + "\n").encode())

    try:
        os.unlink(sock)
    except OSError:
        pass
    srv = socketserver.ThreadingUnixStreamServer(sock, H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()


def main():
    d, path = sys.argv[1], sys.argv[2]
    os.makedirs(d, exist_ok=True)
    serve("mc", os.path.join(d, "mesh-mc.sock"), path)
    serve("mt", os.path.join(d, "mesh-mt.sock"), path)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
