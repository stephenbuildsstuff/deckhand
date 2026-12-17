# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""The comms plan: how your group reaches each other when the usual ways are gone.

Two things. Your own plan, kept in ~/.config/openseason/comms.json, readable by you alone and never logged: a PACE
plan (Primary, Alternate, Contingency, Emergency: four ways to reach each other, tried in that order), when you
check in, your contacts and your repeaters. And a reference of the channels worth knowing in the United States,
with who may transmit on each. Openseason only listens: A tunes Spectral's receiver to a channel.

The channel facts are public ones (FCC Parts 95 and 97, NOAA, the Coast Guard); the "channel 3" entries are a
convention some preparedness groups use, not a rule.
"""
import json
import os

import store as S

PACE = (("primary", "Primary", "The way you use every day, while it works."),
        ("alternate", "Alternate", "The next best: nearly as good, a different system."),
        ("contingency", "Contingency", "Slower or harder, but still works when the first two are down."),
        ("emergency", "Emergency", "The last resort. Agree on it before you need it."))

# group, name, MHz, mode, who may transmit, note
CHANNELS = (
    ("Weather", "NOAA Weather Radio", 162.550, "NFM", "Listen only",
     "Seven channels, 162.400 to 162.550 MHz: forecasts all day, and the alerts the weather watch reads. "
     "A opens the band in Listen."),
    ("No licence (FRS, MURS, CB)", "FRS 1", 462.5625, "NFM", "Anyone, FRS radios (2 W)",
     "The channel most blister-pack radios are on out of the box: the likeliest place to find a neighbour."),
    ("No licence (FRS, MURS, CB)", "FRS 3", 462.6125, "NFM", "Anyone, FRS radios (2 W)",
     "Channel 3: a convention some preparedness groups use, with CB 3 and MURS 3. Often: every 3 hours, for 3 minutes."),
    ("No licence (FRS, MURS, CB)", "MURS 1", 151.820, "NFM", "Anyone, MURS radios (2 W)", "VHF: carries further than FRS in woods and hills."),
    ("No licence (FRS, MURS, CB)", "MURS 2", 151.880, "NFM", "Anyone, MURS radios (2 W)", ""),
    ("No licence (FRS, MURS, CB)", "MURS 3", 151.940, "NFM", "Anyone, MURS radios (2 W)",
     "Channel 3 again: the MURS one of the three."),
    ("No licence (FRS, MURS, CB)", "MURS 4", 154.570, "NFM", "Anyone, MURS radios (2 W)", "Shared with older business radios."),
    ("No licence (FRS, MURS, CB)", "MURS 5", 154.600, "NFM", "Anyone, MURS radios (2 W)", "Shared with older business radios."),
    ("No licence (FRS, MURS, CB)", "CB 9", 27.065, "AM", "Anyone, CB radios (4 W)", "Emergencies and traveller assistance, by FCC rule."),
    ("No licence (FRS, MURS, CB)", "CB 19", 27.185, "AM", "Anyone, CB radios (4 W)", "The highway channel: truckers, road and traffic news."),
    ("No licence (FRS, MURS, CB)", "CB 3", 26.985, "AM", "Anyone, CB radios (4 W)", "Channel 3: the CB one of the three."),
    ("GMRS (licence, no exam)", "GMRS 20", 462.675, "NFM", "GMRS licence (covers your family)",
     "The traditional GMRS emergency and travel channel, usually with a 141.3 Hz tone. Many repeaters listen here."),
    ("Ham (licence to transmit)", "2 m calling", 146.520, "NFM", "Amateur licence (Technician or higher)",
     "The national simplex calling frequency on 2 metres: where hams look for each other without a repeater."),
    ("Ham (licence to transmit)", "70 cm calling", 446.000, "NFM", "Amateur licence (Technician or higher)",
     "The national simplex calling frequency on 70 centimetres."),
    ("Ham (licence to transmit)", "6 m calling", 52.525, "NFM", "Amateur licence (Technician or higher)", "FM simplex calling on 6 metres."),
    ("Ham (licence to transmit)", "20 m emergency net", 14.300, "USB", "Amateur licence (General or higher)",
     "The Maritime Mobile Service Network and other nets: emergency traffic across the continent and the oceans, by day."),
    ("Ham (licence to transmit)", "Hurricane Watch Net", 14.325, "USB", "Amateur licence (General or higher)",
     "Active when a hurricane threatens land: reports from the storm, relayed to the National Hurricane Center."),
    ("Distress (listen)", "Marine 16", 156.800, "NFM", "Marine radios; anyone in distress",
     "Distress, safety and calling at sea and on big lakes. The Coast Guard listens."),
    ("Distress (listen)", "Air emergency", 121.500, "AM", "Aircraft; anyone in distress", "The aviation emergency frequency, watched by aircraft and towers."),
)

EMPTY = {"pace": {k: "" for k, _n, _h in PACE}, "times": "", "contacts": [], "repeaters": []}


def path(paths):
    return os.path.join(os.path.dirname(paths.settings), "comms.json")


def load(paths):
    plan = {"pace": dict(EMPTY["pace"]), "times": "", "contacts": [], "repeaters": []}
    try:
        with open(path(paths), encoding="utf-8") as f:
            v = json.load(f)
    except (OSError, ValueError):
        return plan
    if not isinstance(v, dict):
        return plan
    if isinstance(v.get("pace"), dict):
        for k in plan["pace"]:
            plan["pace"][k] = str(v["pace"].get(k) or "")[:120]
    plan["times"] = str(v.get("times") or "")[:120]
    for c in v.get("contacts") or []:
        if isinstance(c, dict) and c.get("name"):
            plan["contacts"].append({"name": str(c["name"])[:40], "how": str(c.get("how") or "")[:120]})
    for r in v.get("repeaters") or []:
        if isinstance(r, dict) and r.get("name"):
            try:
                mhz = float(r.get("mhz"))
            except (TypeError, ValueError):
                continue
            if 0.5 <= mhz <= 1766:
                plan["repeaters"].append({"name": str(r["name"])[:40], "mhz": mhz, "note": str(r.get("note") or "")[:120]})
    del plan["contacts"][40:], plan["repeaters"][40:]
    return plan


def save(paths, plan):
    S.write_private(path(paths), json.dumps(plan, indent=1, sort_keys=True))


def parse_repeater(text):
    """"Name, 146.940, -0.6 tone 103.5" -> a repeater, or None. The first number is what you listen on."""
    parts = [p.strip() for p in (text or "").split(",")]
    if len(parts) < 2 or not parts[0]:
        return None
    try:
        mhz = float(parts[1].replace("MHz", "").replace("mhz", "").strip())
    except ValueError:
        return None
    if not 0.5 <= mhz <= 1766:
        return None
    return {"name": parts[0][:40], "mhz": mhz, "note": ", ".join(parts[2:])[:120]}


def parse_contact(text):
    """"Name, how to reach them" -> a contact, or None."""
    name, _, how = (text or "").partition(",")
    return {"name": name.strip()[:40], "how": how.strip()[:120]} if name.strip() else None


def filled(plan):
    return sum(1 for v in plan["pace"].values() if v)
