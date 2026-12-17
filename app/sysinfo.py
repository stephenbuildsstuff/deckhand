# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""What the deck is doing: battery, temperature, load, memory, disk, network, Bluetooth, volume and the radios
plugged in. Read from /sys and /proc where possible, and from nmcli, wpctl and rfkill when they are installed.
Everything degrades to "unknown" when a source is missing. OPENSEASON_DEMO=1 gives made-up values for screenshots
and tests."""

import glob
import os
import re
import shutil
import socket
import subprocess
import threading
import time

SDR_IDS = {  # USB vendor:product -> name
    ("0bda", "2838"): "RTL-SDR", ("0bda", "2832"): "RTL-SDR", ("1d50", "6089"): "HackRF",
    ("0403", "601f"): "LimeSDR Mini", ("1d50", "6108"): "LimeSDR", ("1d50", "60a1"): "Airspy",
    ("1df7", "2500"): "SDRplay", ("1df7", "3000"): "SDRplay", ("2500", "0020"): "USRP B2xx",
    ("1d50", "6119"): "Airspy HF+", ("04b4", "00f3"): "FX3 SDR",
}


def _read(path, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def _which(name):
    """A program on PATH, or in the sbin folders (rfkill lives there, and a desktop's PATH may not have them)."""
    return shutil.which(name) or shutil.which(name, path="/usr/local/sbin:/usr/sbin:/sbin")


def _run(argv, timeout=2.0):
    exe = _which(argv[0])
    if not exe:
        return None
    try:
        r = subprocess.run([exe] + list(argv[1:]), capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


class SysInfo:
    def __init__(self, post):
        self.post = post
        self.demo = bool(os.environ.get("OPENSEASON_DEMO"))
        self.data = {}
        self.lock = threading.Lock()
        self._cpu = None
        self.stop = False
        self.idle = False              # Openseason is hidden: look less often
        self.slow_t = 0.0
        self.wake = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def get(self):
        with self.lock:
            return dict(self.data)

    def refresh(self):
        """Look again now, the slow sources too (after a switch was flipped)."""
        self.slow_t = 0.0
        self.wake.set()

    def _run(self):
        while not self.stop:
            d = self._demo() if self.demo else self._sample()
            with self.lock:
                changed = d != self.data
                self.data = d
            if changed:
                self.post(("sys",))
            self.wake.wait(10 if self.idle else 2)
            self.wake.clear()

    # ------------------------------------------------------------------ real values
    def _sample(self):
        d = dict(self.data)
        d.update(self.battery())
        d["temp"] = self.temp()
        d["cpu"] = self.cpu()
        d["load"] = _float(_read("/proc/loadavg", "0").split()[0])
        d.update(self.memory())
        d.update(self.disk())
        d["uptime"] = _float((_read("/proc/uptime", "0") or "0").split()[0])
        d.update(screen_power())
        now = time.time()
        if now - self.slow_t > (60 if self.idle else 15):         # the ones that run a program
            self.slow_t = now
            d.update(self.wifi())
            d["bt"] = self.bluetooth()
            d["volume"], d["muted"] = self.volume()
            d["ip"] = self.ip()
            d["radios"] = self.radios()
        return d

    def battery(self):
        out = {"bat": None, "bat_state": None, "ac": None, "bat_hours": None, "power_w": None}
        for p in sorted(glob.glob("/sys/class/power_supply/*")):
            typ = _read(os.path.join(p, "type"))
            if typ == "Battery" and out["bat"] is None:
                cap = _read(os.path.join(p, "capacity"))
                out["bat"] = int(cap) if cap and cap.lstrip("-").isdigit() else None
                out["bat_state"] = (_read(os.path.join(p, "status")) or "").lower() or None
                if out["bat_state"] == "discharging":
                    out["bat_hours"] = self._hours_left(p, out["bat"])
                pw = _float(_read(os.path.join(p, "power_now")))
                if pw is not None:
                    out["power_w"] = abs(pw) / 1e6
                else:
                    cur, volt = _float(_read(os.path.join(p, "current_now"))), _float(_read(os.path.join(p, "voltage_now")))
                    out["power_w"] = abs(cur * volt) / 1e12 if cur is not None and volt is not None else None
            elif typ in ("Mains", "USB") and _read(os.path.join(p, "online")) == "1":
                out["ac"] = True
        return out

    @staticmethod
    def _hours_left(p, capacity):
        """From charge and current (µAh / µA), else energy and power (µWh / µW). None when the driver gives neither."""
        def f(name):
            return _float(_read(os.path.join(p, name)))
        cur = abs(f("current_now") or 0)
        charge = f("charge_now")
        if charge is None and capacity is not None:
            full = f("charge_full") or f("charge_full_design")
            charge = full * capacity / 100.0 if full else None
        if cur > 1000 and charge:
            return charge / cur
        pw, energy = abs(f("power_now") or 0), f("energy_now")
        if pw > 1000 and energy:
            return energy / pw
        return None

    def temp(self):
        best = None
        for z in glob.glob("/sys/class/thermal/thermal_zone*"):
            t = _float(_read(os.path.join(z, "temp")))
            kind = (_read(os.path.join(z, "type")) or "").lower()
            if t is not None and t > 0:
                c = t / 1000.0
                if "cpu" in kind or "soc" in kind or best is None:
                    best = c
        return best

    def cpu(self):
        line = (_read("/proc/stat", "") or "").split("\n")[0].split()
        if not line or line[0] != "cpu":
            return None
        v = [int(x) for x in line[1:9]]
        idle, total = v[3] + v[4], sum(v)
        prev, self._cpu = self._cpu, (idle, total)
        if not prev or total == prev[1]:
            return None
        return max(0.0, min(100.0, 100.0 * (1 - (idle - prev[0]) / float(total - prev[1]))))

    def memory(self):
        info = {}
        for ln in (_read("/proc/meminfo", "") or "").splitlines():
            k, _, v = ln.partition(":")
            info[k] = _float(v.split()[0]) if v.split() else None
        tot, avail = info.get("MemTotal"), info.get("MemAvailable")
        if not tot or avail is None:
            return {"mem": None}
        return {"mem": 100.0 * (1 - avail / tot), "mem_total_gb": tot / 1048576.0}

    def disk(self):
        try:
            st = os.statvfs("/")
            total = st.f_blocks * st.f_frsize
            free = st.f_bavail * st.f_frsize
            return {"disk_free_gb": free / 1e9, "disk_used": 100.0 * (1 - free / float(total)) if total else None}
        except OSError:
            return {"disk_free_gb": None, "disk_used": None}

    def wifi(self):
        """The network this deck is connected to and its signal. Only that one: nearby networks are never listed."""
        out = {"wifi_on": None, "wifi_ssid": None, "wifi_signal": None}
        r = _run(["nmcli", "-t", "radio", "wifi"])
        if r is not None:
            out["wifi_on"] = r.strip() == "enabled"
        dev = None
        for ln in (_run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"]) or "").splitlines():
            p = re.split(r"(?<!\\):", ln, maxsplit=3)
            if len(p) == 4 and p[1] == "wifi" and p[2].startswith("connected"):
                dev, out["wifi_ssid"] = p[0], p[3].replace("\\:", ":").replace("\\\\", "\\") or None
                break
        if dev is None and out["wifi_on"] is None:          # no NetworkManager
            name = (_run(["iwgetid", "-r"]) or "").strip()
            out["wifi_ssid"] = name or None
        q = self.link_quality(dev)
        if q is not None:
            out["wifi_signal"] = q
            if out["wifi_on"] is None:
                out["wifi_on"] = True
        return out

    @staticmethod
    def link_quality(dev):
        """Signal 0-100 of DEV (or of the first wireless device) from the kernel's /proc/net/wireless."""
        for ln in (_read("/proc/net/wireless", "") or "").splitlines()[2:]:
            name, _, rest = ln.partition(":")
            f = rest.split()
            if len(f) > 2 and (dev is None or name.strip() == dev):
                q = _float(f[1].rstrip("."))
                return int(max(0, min(100, q / 70.0 * 100))) if q is not None else None
        return None

    def bluetooth(self):
        for p in glob.glob("/sys/class/rfkill/rfkill*"):
            if _read(os.path.join(p, "type")) == "bluetooth":
                return _read(os.path.join(p, "soft")) == "0" and _read(os.path.join(p, "hard")) == "0"
        return None

    def volume(self):
        r = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
        if r and "Volume:" in r:
            try:
                return int(round(float(r.split()[1]) * 100)), "MUTED" in r
            except (IndexError, ValueError):
                pass
        return None, False

    def ip(self):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("192.0.2.1", 9))           # no packet is sent; this only picks the route
                ip = s.getsockname()[0]
                return None if ip.startswith("0.") else ip
        except OSError:
            return None

    def radios(self):
        found = []
        for dev in glob.glob("/sys/bus/usb/devices/*"):
            v, p = _read(os.path.join(dev, "idVendor")), _read(os.path.join(dev, "idProduct"))
            name = SDR_IDS.get((v, p)) if v and p else None
            if name:
                found.append(name)
        if glob.glob("/dev/limepcie*") or glob.glob("/dev/LimeSDR*"):
            found.append("LimeSDR Micro")
        return sorted(set(found))

    # ------------------------------------------------------------------ made-up values
    def _demo(self):
        t = time.time()
        wifi = _demo_state["wifi_on"]
        return {"bat": 82, "bat_state": "discharging", "ac": None, "bat_hours": 3.2, "power_w": 4.1, "temp": 51.5,
                "cpu": 14.0 + 6 * abs(((t / 7) % 2) - 1), "load": 0.42, "mem": 38.0, "mem_total_gb": 3.8,
                "disk_free_gb": 412.0, "disk_used": 21.0, "uptime": 2 * 86400 + 4 * 3600 + 900,
                "wifi_on": wifi, "wifi_ssid": "deck-net" if wifi else None, "wifi_signal": 74 if wifi else None,
                "bt": _demo_state["bt"], "volume": _demo_state["volume"], "muted": False,
                "ip": "192.168.4.27" if wifi else None, "radios": ["LimeSDR Micro", "RTL-SDR"],
                "brightness": _demo_state["brightness"], "brightness_max": 9, "governor": _demo_state["governor"]}


def _float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ switches (each one is the user's own action)
# In demo mode they only change the made-up values: a demo never touches the real radios, volume or power.
_demo_state = {"wifi_on": True, "bt": True, "volume": 60, "brightness": 6, "governor": "ondemand"}


def demo():
    return bool(os.environ.get("OPENSEASON_DEMO"))


def set_wifi(on):
    if demo():
        _demo_state["wifi_on"] = on
        return True
    return _run(["nmcli", "radio", "wifi", "on" if on else "off"], timeout=8) is not None


def set_bluetooth(on):
    if demo():
        _demo_state["bt"] = on
        return True
    if _run(["rfkill", "unblock" if on else "block", "bluetooth"]) is not None:
        return True
    return _run(["bluetoothctl", "power", "on" if on else "off"], timeout=5) is not None


def change_volume(step):
    if demo():
        _demo_state["volume"] = max(0, min(100, _demo_state["volume"] + step))
        return True
    if _run(["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "%d%%%s" % (abs(step), "+" if step > 0 else "-")]) is not None:
        return True
    return _run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", "%+d%%" % step]) is not None


# ------------------------------------------------------------------ brightness and speed (a root helper does the writing)
HELPER = "/usr/local/sbin/openseason-power"
MODES = (("saver", "powersave"), ("balanced", "ondemand"), ("full", "performance"))
GOV_MODE = {"powersave": "saver", "ondemand": "balanced", "schedutil": "balanced", "conservative": "balanced",
            "performance": "full"}
_plock = threading.Lock()


def _backlight():
    for p in sorted(glob.glob("/sys/class/backlight/*")):
        if os.path.isfile(os.path.join(p, "brightness")):
            return p
    return None


def screen_power():
    """The screen's brightness (now, most) and the CPU speed setting (the governor). Reading needs no root."""
    bl = _backlight()

    def num(name):
        v = _read(os.path.join(bl, name)) if bl else None
        return int(v) if v and v.isdigit() else None
    return {"brightness": num("brightness"), "brightness_max": num("max_brightness"),
            "governor": _read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor") or None}


def helper_ready():
    return demo() or os.access(HELPER, os.X_OK)


def _helper(*args):
    if not os.access(HELPER, os.X_OK):
        return False
    try:
        return subprocess.run(["sudo", "-n", HELPER] + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def change_brightness(step):
    """One step brighter (+1) or dimmer (-1), never fully dark (screen off is its own switch)."""
    if demo():
        _demo_state["brightness"] = max(1, min(9, _demo_state["brightness"] + step))
        return True
    with _plock:                                    # quick presses add up: each one reads the value the last one set
        sp = screen_power()
        b, bm = sp["brightness"], sp["brightness_max"]
        if b is None or not bm:
            return False
        n = max(1, min(bm, b + step))
        return n == b or _helper("brightness", str(n))


def set_mode(mode):
    """'saver', 'balanced' (the kit's usual) or 'full', until the kit restarts."""
    gov = dict(MODES).get(mode)
    if not gov:
        return False
    if demo():
        _demo_state["governor"] = gov
        return True
    return _helper("mode", mode)


def screen_off():
    if demo():
        return True
    return _run(["xset", "dpms", "force", "off"]) is not None


def power(action):
    """'reboot' or 'poweroff' through systemd-logind (allowed for the user at the console). Never in demo mode."""
    if action not in ("reboot", "poweroff"):
        return False
    if demo():
        return "demo"
    return _run(["systemctl", action], timeout=10) is not None
