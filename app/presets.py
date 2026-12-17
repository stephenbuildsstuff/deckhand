# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Stephen Paul
"""Ready-made commands for common Kali tools.

A preset is TYPED at a terminal's prompt and never run by Openseason: the person reads it, changes it if they like and
presses Enter. Use them only on networks and systems you own or have written permission to test.

Fields in braces are asked for first, with suggestions from the kit: {net} the kit's own networks, {host} an address
(the gateway, or one typed before), {iface} a network interface, {mon} a wireless interface in monitor mode, {url},
{domain}, {file} and {word} typed. There are deliberately no presets for tools that knock devices off the air or
flood them (deauthentication, beacon floods, jamming): those stay in the catalogue as their help pages only.
"""

import ipaddress
import json
import os
import subprocess

PRESETS = {
    "nmap": [
        ("Who is on my network", "nmap -sn {net}"),
        ("Quick scan of a host", "nmap -T4 -F {host}"),
        ("Services and versions", "nmap -sV -T4 {host}"),
        ("Every TCP port", "nmap -p- -T4 {host}"),
        ("Guess the OS (root)", "sudo nmap -O {host}"),
        ("Vulnerability scripts", "nmap -sV --script vuln {host}"),
    ],
    "masscan": [("Ports 1-1000 on my network, gently", "sudo masscan {net} -p1-1000 --rate 500")],
    "netdiscover": [("Listen for devices (passive)", "sudo netdiscover -p -i {iface}")],
    "arp-scan": [("Every device on this link", "sudo arp-scan --localnet -I {iface}")],
    "nbtscan": [("Windows names on my network", "nbtscan {net}")],
    "enum4linux": [("Everything a Windows host shares", "enum4linux -a {host}")],
    "smbclient": [("List a host's shares (no login)", "smbclient -L //{host} -N")],
    "snmpwalk": [("Read SNMP with 'public'", "snmpwalk -v2c -c public {host}")],
    "onesixtyone": [("Does SNMP answer to 'public'", "onesixtyone {host} public")],
    "sslscan": [("TLS ciphers and certificate", "sslscan {host}:443")],
    "whatweb": [("What a web server runs", "whatweb {url}")],
    "nikto": [("Web server check", "nikto -h {url}")],
    "dirb": [("Common paths on a site", "dirb {url} /usr/share/wordlists/dirb/common.txt")],
    "gobuster": [("Common paths on a site", "gobuster dir -u {url} -w /usr/share/wordlists/dirb/common.txt")],
    "sqlmap": [("Test one URL's parameters", "sqlmap -u '{url}' --batch --level 1")],
    "wpscan": [("WordPress check", "wpscan --url {url} --enumerate vp,vt,u")],
    "dnsrecon": [("A domain's DNS records", "dnsrecon -d {domain}")],
    "dnsenum": [("Enumerate a domain", "dnsenum {domain}")],
    "whois": [("Who registered a domain", "whois {domain}")],
    "theharvester": [("Names and hosts for a domain", "theHarvester -d {domain} -b all")],
    "searchsploit": [("Search the offline exploit database", "searchsploit {word}")],
    "msfconsole": [("Start Metasploit quietly", "msfconsole -q")],
    "hydra": [("SSH logins from two lists", "hydra -L users.txt -P passwords.txt ssh://{host}")],
    "john": [("Crack a hash file with rockyou", "john --wordlist=/usr/share/wordlists/rockyou.txt {file}"),
             ("Show what was cracked", "john --show {file}")],
    "hashcat": [("MD5 hashes with rockyou", "hashcat -m 0 {file} /usr/share/wordlists/rockyou.txt")],
    "hash-identifier": [("Which hash is this", "hash-identifier")],
    "cewl": [("A word list from a website", "cewl {url} -w words.txt")],
    "crunch": [("Every 8-digit PIN", "crunch 8 8 0123456789 -o pins.txt")],
    "aircrack-ng": [("Crack a saved capture", "aircrack-ng -w /usr/share/wordlists/rockyou.txt {file}")],
    "airmon-ng": [("What would stop monitor mode", "sudo airmon-ng check"),
                  ("Monitor mode on an interface", "sudo airmon-ng start {iface}")],
    "airodump-ng": [("List networks (listen only)", "sudo airodump-ng {mon}")],
    "tcpdump": [("200 packets on an interface", "sudo tcpdump -i {iface} -c 200 -n")],
    "responder": [("Analyze mode: listen only", "sudo responder -I {iface} -A")],
    "lynis": [("Audit this kit", "sudo lynis audit system")],
    "chkrootkit": [("Check this kit for rootkits", "sudo chkrootkit")],
    "rkhunter": [("Check this kit for rootkits", "sudo rkhunter --check --sk")],
}

FIELD_LABEL = {"net": "network", "host": "address", "iface": "interface", "mon": "monitor interface", "url": "URL",
               "domain": "domain", "file": "file", "word": "search words"}


def fields(cmd):
    out = []
    for f in FIELD_LABEL:
        if "{%s}" % f in cmd and f not in out:
            out.append(f)
    return out


def fill(cmd, values):
    for k, v in values.items():
        cmd = cmd.replace("{%s}" % k, v)
    return cmd


def _ip_json(args):
    try:
        r = subprocess.run(["ip", "-j"] + args, capture_output=True, text=True, timeout=3)
        return json.loads(r.stdout or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def suggestions(field, recent):
    """What to offer for a field: the kit's own networks and interfaces, the gateway, and what was typed before."""
    out = []
    if field == "net":
        for a in _ip_json(["-4", "addr"]):
            if a.get("ifname") in ("lo",) or str(a.get("ifname", "")).startswith(("tailscale", "docker")):
                continue
            for ai in a.get("addr_info") or []:
                try:
                    n = ipaddress.ip_network("%s/%s" % (ai["local"], ai["prefixlen"]), strict=False)
                    if n.prefixlen >= 16:
                        out.append(str(n))
                except (KeyError, ValueError):
                    pass
    elif field == "host":
        for r in _ip_json(["route"]):
            if r.get("dst") == "default" and r.get("gateway"):
                out.append(r["gateway"])
    elif field in ("iface", "mon"):
        try:
            names = sorted(os.listdir("/sys/class/net"))
        except OSError:
            names = []
        for n in names:
            if n == "lo":
                continue
            wireless = os.path.isdir("/sys/class/net/%s/wireless" % n) or os.path.isdir("/sys/class/net/%s/phy80211" % n)
            if field == "mon":
                try:
                    with open("/sys/class/net/%s/type" % n) as f:
                        monitor = f.read().strip() == "803"          # ARPHRD_IEEE80211_RADIOTAP
                except OSError:
                    monitor = False
                if monitor or n.startswith("mon") or n.endswith("mon"):
                    out.append(n)
            elif wireless or n.startswith(("eth", "en", "wl", "usb")):
                out.append(n)
    elif field == "url":
        out += ["http://%s" % h for h in recent.get("host", [])[:3]]
    for v in recent.get(field, []):
        if v not in out:
            out.append(v)
    return out[:8]
