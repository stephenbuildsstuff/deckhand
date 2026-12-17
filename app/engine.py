# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Spectral as Openseason's engine.

Spectral (github.com/stephenbuildsstuff/spectral) runs a page server on 127.0.0.1:8090 that does the radio work:
the receiver and its band lists, the decoders, the radar, the power switches. Openseason asks it the same way its own
page does: GET for state, POST /api/do with the token the server puts in its page (a guard against other web pages;
local programs of this user may read it, as the page does). The mesh engines answer on their own UNIX sockets, one
JSON line per request.

Everything here is a client: nothing is started, and a missing Spectral is simply "not running".
"""

import http.client
import json
import os
import re
import socket
import threading
import time

HUB_HOST, HUB_PORT = "127.0.0.1", int(os.environ.get("OPENSEASON_HUB_PORT", "8090"))
TOKEN_RE = re.compile(rb'<meta name="digi-token" content="([0-9a-f]{16,64})">')


class Hub:
    def __init__(self, host=HUB_HOST, port=HUB_PORT):
        self.host, self.port = host, port
        self.token = None
        self.lock = threading.Lock()
        self.meta = None
        self.err = None

    def _req(self, method, path, body=None, headers=None, timeout=4.0):
        c = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        try:
            h = {"Host": "%s:%d" % (self.host, self.port)}
            h.update(headers or {})
            c.request(method, path, body=body, headers=h)
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def get(self, path, timeout=4.0):
        """GET a JSON answer, or None when Spectral is not there."""
        try:
            st, body = self._req("GET", path, timeout=timeout)
            if st != 200:
                self.err = "HTTP %d" % st
                return None
            self.err = None
            return json.loads(body.decode("utf-8", "replace"))
        except (OSError, ValueError, http.client.HTTPException) as exc:
            self.err = exc.__class__.__name__
            return None

    def _token(self, fresh=False):
        if self.token and not fresh:
            return self.token
        try:
            st, body = self._req("GET", "/", timeout=4.0)
        except (OSError, http.client.HTTPException):
            return None
        m = TOKEN_RE.search(body) if st == 200 else None
        self.token = m.group(1).decode() if m else None
        return self.token

    def do(self, action):
        """POST one action; returns (ok, message, extra). A new Spectral run has a new token: one retry."""
        with self.lock:
            for attempt in (0, 1):
                tok = self._token(fresh=attempt == 1)
                if not tok:
                    return False, "Spectral is not running", None
                data = json.dumps(action).encode()
                try:
                    st, body = self._req("POST", "/api/do", body=data, headers={
                        "Content-Type": "application/json", "X-Digi-Token": tok,
                        "Origin": "http://%s:%d" % (self.host, self.port)}, timeout=30.0)
                except (OSError, http.client.HTTPException) as exc:
                    return False, "Spectral did not answer (%s)" % exc.__class__.__name__, None
                if st == 403 and attempt == 0:
                    continue
                if st != 200:
                    return False, "Spectral said HTTP %d" % st, None
                try:
                    r = json.loads(body.decode("utf-8", "replace"))
                except ValueError:
                    return False, "Spectral's answer was not readable", None
                return bool(r.get("ok")), r.get("msg") or "", r.get("x")
        return False, "Spectral refused the request", None

    def bands(self):
        """The receiver's band lists: [(key, label, mode, channels, default)], cached."""
        if self.meta is None:
            self.meta = self.get("/api/meta")
        return [tuple(b) for b in (self.meta or {}).get("bands", [])]


class Mesh:
    """Spectral's two mesh engines (MeshCore 'mc', Meshtastic 'mt'), straight over their sockets."""

    def __init__(self):
        rt = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
        self.dir = os.environ.get("OPENSEASON_SPECTRAL_SOCKETS") or os.path.join(rt, "digi-radio")

    def ask(self, m, req, timeout=6.0):
        path = os.path.join(self.dir, "mesh-%s.sock" % m)
        if not os.path.exists(path):
            return {"ok": False, "err": "not running"}
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(timeout)
                s.connect(path)
                s.sendall((json.dumps(req) + "\n").encode())
                buf = b""
                while not buf.endswith(b"\n") and len(buf) < 1 << 22:
                    chunk = s.recv(65536)
                    if not chunk:
                        break
                    buf += chunk
            r = json.loads(buf.decode("utf-8", "replace"))
            return r if isinstance(r, dict) else {"ok": False, "err": "bad answer"}
        except (OSError, ValueError) as exc:
            return {"ok": False, "err": exc.__class__.__name__}

    def threads(self):
        """Every conversation on both meshes, newest first: dicts with id, mesh, kind, name, unread, last, prev."""
        out, states = [], {}
        for m in ("mc", "mt"):
            st = self.ask(m, {"op": "state"})
            states[m] = st
            if st.get("ok"):
                for t in st.get("threads") or []:
                    if isinstance(t, dict) and t.get("id"):
                        out.append(dict(t, mesh=m))
        out.sort(key=lambda t: -(t.get("last") or 0))
        return out, states

    def messages(self, thread, limit=120):
        r = self.ask(thread[:2], {"op": "msgs", "thread": thread, "limit": limit}, 10)
        return r.get("msgs") or [] if r.get("ok") else []

    def mark_read(self, thread):
        return self.ask(thread[:2], {"op": "read", "thread": thread}).get("ok")

    def send(self, thread, text):
        """Text only: Openseason never sends a position on the mesh."""
        r = self.ask(thread[:2], {"op": "send", "thread": thread, "text": text}, 25)
        return bool(r.get("ok")), r.get("msg") or r.get("err") or ""


def since(t, now=None):
    """'now', '5m', '3h', '2d' for a time in the past."""
    if not t:
        return ""
    d = max(0, int((now or time.time()) - float(t)))
    return "now" if d < 60 else "%dm" % (d // 60) if d < 3600 else "%dh" % (d // 3600) if d < 86400 else "%dd" % (d // 86400)
