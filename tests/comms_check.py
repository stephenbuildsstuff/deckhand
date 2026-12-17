#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The comms plan's file and its reference channels (no screen needed): what is read back from a plan file, what a
typed contact or repeater becomes, that the file is private, and that every reference channel is one the receiver
can tune. Made-up names only. Run: venv/bin/python tests/comms_check.py"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import comms as CM  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok = ok and bool(cond)
    print(("PASS " if cond else "FAIL ") + name + ((" " + str(info)) if info != "" else ""))


class Paths:
    def __init__(self, d):
        self.settings = os.path.join(d, "settings.json")


t = tempfile.mkdtemp()
P = Paths(t)
plan = CM.load(P)
check("no file: an empty plan", plan == CM.EMPTY and CM.filled(plan) == 0)
plan["pace"]["primary"] = "Mesh, channel Camp"
plan["contacts"].append(CM.parse_contact("Sam, node SAM1 or 146.520"))
plan["repeaters"].append(CM.parse_repeater("Hilltop, 146.940, -0.6 offset, tone 103.5"))
CM.save(P, plan)
back = CM.load(P)
check("saved and read back", back == plan and CM.filled(back) == 1, back)
check("the file is private", oct(os.stat(CM.path(P)).st_mode & 0o777) == "0o600")
check("a contact is a name, then how", CM.parse_contact("Sam, node SAM1 or 146.520") == {"name": "Sam", "how": "node SAM1 or 146.520"}
      and CM.parse_contact("  ,x") is None and CM.parse_contact("Ann") == {"name": "Ann", "how": ""})
check("a repeater is a name, a frequency, notes", CM.parse_repeater("Hilltop, 146.940, -0.6 offset, tone 103.5") ==
      {"name": "Hilltop", "mhz": 146.94, "note": "-0.6 offset, tone 103.5"})
check("not a repeater: nothing", all(CM.parse_repeater(x) is None for x in ("", "Hilltop", "Hilltop, soon", "Hilltop, 99999", ", 146.94")))
with open(CM.path(P), "w") as f:
    json.dump({"pace": {"primary": "x" * 500, "other": "y"}, "times": 7, "contacts": [{"how": "no name"}, "junk", {"name": "Ann"}],
               "repeaters": [{"name": "Bad", "mhz": "soon"}, {"name": "Far", "mhz": 5000}, {"name": "Ok", "mhz": "146.52"}]}, f)
odd = CM.load(P)
check("an odd file is read with care", len(odd["pace"]["primary"]) == 120 and set(odd["pace"]) == set(CM.EMPTY["pace"]) and odd["times"] == "7"
      and odd["contacts"] == [{"name": "Ann", "how": ""}] and odd["repeaters"] == [{"name": "Ok", "mhz": 146.52, "note": ""}], odd)
with open(CM.path(P), "w") as f:
    f.write("{broken")
check("a broken file is an empty plan", CM.load(P) == CM.EMPTY)
check("every reference channel is one the receiver tunes, with who may transmit",
      all(0.5 <= c[2] <= 1766 and c[3] in ("NFM", "AM", "USB", "LSB") and c[4] for c in CM.CHANNELS), len(CM.CHANNELS))
names = [c[1] for c in CM.CHANNELS]
check("no channel twice", len(names) == len(set(names)) and len({c[2] for c in CM.CHANNELS}) == len(CM.CHANNELS))
by = {c[1]: c[2] for c in CM.CHANNELS}
check("the well-known ones", (by["CB 9"], by["CB 19"], by["FRS 1"], by["GMRS 20"], by["2 m calling"], by["Marine 16"], by["Air emergency"]) ==
      (27.065, 27.185, 462.5625, 462.675, 146.52, 156.8, 121.5))
print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
