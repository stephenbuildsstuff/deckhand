#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""A stand-in for GitHub's releases API and its downloads, for tests. Nothing here talks to GitHub.

    fake_github.py PORT DIR RECORD

DIR/scenario.json says what each repository answers, by app id: a number is an HTTP status (404: no such
repository), {"status": 403, "headers": {...}} a refusal with headers, a list its releases, newest first, as GitHub
gives them but with only these fields:
    {"tag_name": "v0.4.1", "prerelease": false, "draft": false, "body": "notes", "published_at": "2026-12-12T08:00:00Z",
     "assets": [{"name": "openseason-0.4.1.tar.gz", "digest": "auto"}, {"name": "SHA256SUMS"}]}
An asset's file is DIR/<id>/<tag>/<name>; its size and download address are filled in here, and "digest": "auto"
becomes GitHub's "sha256:<hex>" of the file (leave "digest" out for an asset without one). Every path asked for is
written to RECORD, one per line."""

import hashlib
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT, DIR, RECORD = int(sys.argv[1]), sys.argv[2], sys.argv[3]


def releases(app_id):
    with open(os.path.join(DIR, "scenario.json")) as f:
        sc = json.load(f).get(app_id, 404)
    if isinstance(sc, int):
        return sc, None
    if isinstance(sc, dict):                     # {"status": 403, "headers": {...}}: a refusal with GitHub's headers
        return sc["status"], sc.get("headers", {})
    out = []
    for r in sc:
        r = dict(r)
        assets = []
        for a in r.get("assets", []):
            a = dict(a)
            p = os.path.join(DIR, app_id, r["tag_name"], a["name"])
            data = open(p, "rb").read() if os.path.isfile(p) else b""
            a["size"] = len(data)
            a["browser_download_url"] = "http://127.0.0.1:%d/dl/%s/%s/%s" % (PORT, app_id, r["tag_name"], a["name"])
            if a.get("digest") == "auto":
                a["digest"] = "sha256:" + hashlib.sha256(data).hexdigest()
            assets.append(a)
        r["assets"] = assets
        r["html_url"] = "https://github.com/stephenbuildsstuff/%s/releases/tag/%s" % (app_id, r["tag_name"])
        out.append(r)
    return 200, out


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        with open(RECORD, "a") as f:
            f.write(self.path + "\n")
        m = re.match(r"^/repos/stephenbuildsstuff/([a-z0-9-]+)/releases(\?.*)?$", self.path)
        if m:
            code, rel = releases(m.group(1))
            if rel is None or isinstance(rel, dict):
                body = json.dumps({"message": "Not Found" if code == 404 else "refused"}).encode()
                self.send_response(code)
                for k, v in (rel or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                return self.wfile.write(body)
            return self.send(200, json.dumps(rel).encode())
        m = re.match(r"^/dl/([a-z0-9-]+)/([^/]+)/([^/]+)$", self.path)
        if m:
            p = os.path.join(DIR, *m.groups())
            if os.path.isfile(p):
                return self.send(200, open(p, "rb").read(), "application/octet-stream")
        self.send(404, b'{"message": "Not Found"}')


ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
