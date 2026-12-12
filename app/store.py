# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Deckhand's files: settings and a short log (events only), readable by this user alone."""

import json
import os
import tempfile
import threading
import time


class Paths:
    def __init__(self, home=None):
        home = home or os.path.expanduser("~")
        env = os.environ.get
        self.config = os.path.join(env("XDG_CONFIG_HOME") or os.path.join(home, ".config"), "deckhand")
        self.state = os.path.join(env("XDG_STATE_HOME") or os.path.join(home, ".local", "state"), "deckhand")
        for d in (self.config, self.state):
            os.makedirs(d, mode=0o700, exist_ok=True)
            os.chmod(d, 0o700)
        self.settings = os.path.join(self.config, "settings.json")
        self.log = os.path.join(self.state, "deckhand.log")
        self.lock = os.path.join(self.state, "lock")


def write_private(path, text):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class Log:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()

    def __call__(self, msg):
        with self.lock:
            try:
                if os.path.exists(self.path) and os.path.getsize(self.path) > 500_000:
                    os.unlink(self.path)
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                with os.fdopen(fd, "a") as f:
                    f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
            except OSError:
                pass


def single_instance(paths):
    """Hold the lock for as long as this process runs, with our pid in it. None if another Deckhand has it."""
    import fcntl
    fd = os.open(paths.lock, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    os.ftruncate(fd, 0)
    os.write(fd, str(os.getpid()).encode())
    return fd


def wake_running(paths, sig):
    """Ask the Deckhand that holds the lock to come to the front. True if one was asked."""
    try:
        with open(paths.lock) as f:
            pid = int(f.read().strip() or 0)
        if pid <= 1 or pid == os.getpid():
            return False
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            if b"deckhand" not in f.read().lower():
                return False
        if os.stat("/proc/%d" % pid).st_uid != os.getuid():
            return False
        os.kill(pid, sig)
        return True
    except (OSError, ValueError):
        return False


DEFAULTS = {
    "apps": [],             # desktop file ids for the row; empty = the Xfce menu's Favorites, else a built-in list
    "clock24": None,        # None follows the system's language settings; true or false to choose
    "hide_after_launch": True,
    "gpsd": "127.0.0.1:2947",
    "units": None,          # None follows the system's language settings; "imperial" or "metric" to choose
}


def load_settings(paths):
    s = dict(DEFAULTS)
    try:
        with open(paths.settings) as f:
            v = json.load(f)
        if isinstance(v, dict):
            s.update({k: v[k] for k in DEFAULTS if k in v})
    except (OSError, ValueError):
        pass
    return s


def save_settings(paths, s):
    write_private(paths.settings, json.dumps(s, indent=1, sort_keys=True))
