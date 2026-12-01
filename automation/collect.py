#!/usr/bin/env python3
"""
collect.py - run commands on many devices / back up their configuration (SSH).

    ./collect.py all                                  # back up every reachable device -> backups/
    ./collect.py sw1 sw2                              # only these devices
    ./collect.py all -c "vtysh -c 'show ip route'"    # run a command everywhere and print the output
    ./collect.py all -c "ip -br addr" --json          # structured output (for further scripting)

A backup is one text file per device with /etc/network/interfaces, the FRR running config and,
on the devices where you configured DHCP, the DHCP server and/or relay configuration (with the
running processes and the active leases) — exactly what you hand in for the projects.
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from cgrlib import HERE, Device, load_inventory


def _cat(d, path):
    """Contents of a file on the device, or '' if it does not exist / cannot be read."""
    rc, out, _ = d.exec(f"sudo cat {path} 2>/dev/null")
    return out if rc == 0 else ""


def _active_lines(text):
    """Lines that are not blank and not comments."""
    return [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]


def _defaults_in_use(text):
    """True if an /etc/default file sets at least one variable to a non-empty value."""
    return any(re.match(r'\s*\w+=\s*"?[^"\s]', l) for l in _active_lines(text))


def dhcp_section(d):
    """DHCP server / relay configuration of a device ('' if it runs neither)."""
    parts = []
    server_conf = "\n".join(_active_lines(_cat(d, "/etc/dhcp/dhcpd.conf")))
    server_def = _cat(d, "/etc/default/isc-dhcp-server")
    relay_def = _cat(d, "/etc/default/isc-dhcp-relay")
    _, procs, _ = d.exec("pgrep -a dhcpd; pgrep -a dhcrelay")
    if re.search(r"^\s*(subnet|shared-network|host)\b", server_conf, re.M) or _defaults_in_use(server_def):
        parts.append("### DHCP server: /etc/dhcp/dhcpd.conf (comments removed)\n" + server_conf + "\n")
        parts.append("### DHCP server: /etc/default/isc-dhcp-server\n"
                     + "\n".join(_active_lines(server_def)) + "\n")
        leases = _cat(d, "/var/lib/dhcp/dhcpd.leases")
        active = []
        for block in re.findall(r"lease ([\d.]+) \{(.*?)\}", leases, re.S):
            ip, body = block
            if "binding state active" in body:
                mac = re.search(r"hardware ethernet ([0-9a-f:]+)", body)
                host = re.search(r'client-hostname "([^"]+)"', body)
                active.append(f"{ip}  {mac.group(1) if mac else '?'}  {host.group(1) if host else ''}".rstrip())
        parts.append("### DHCP server: active leases\n"
                     + ("\n".join(dict.fromkeys(active)) if active else "(none)") + "\n")
    if _defaults_in_use(relay_def) or "dhcrelay" in procs:
        parts.append("### DHCP relay: /etc/default/isc-dhcp-relay\n"
                     + "\n".join(_active_lines(relay_def)) + "\n")
    if parts:
        parts.append("### DHCP processes running\n" + (procs.strip() or "(none running)") + "\n")
    return "".join(parts)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("devices", nargs="+", help="device names or 'all'")
    ap.add_argument("-c", "--command", help="command to run instead of a backup")
    ap.add_argument("-i", "--inventory")
    ap.add_argument("-o", "--outdir", default=str(HERE / "backups"))
    ap.add_argument("--json", action="store_true", help="print results as JSON")
    args = ap.parse_args()

    inv = load_inventory(args.inventory)
    names = list(inv) if args.devices == ["all"] else args.devices
    results, stamp = {}, datetime.now().strftime("%Y%m%d-%H%M")
    for name in names:
        if name not in inv:
            print(f"{name}: not in inventory", file=sys.stderr)
            continue
        try:
            with Device(inv[name], timeout=3) as d:
                if args.command:
                    results[name] = d.run(args.command)
                else:
                    text = (f"### {name}  {stamp}\n### /etc/network/interfaces\n"
                            + d.read_file("/etc/network/interfaces")
                            + "\n### FRR running configuration\n"
                            + d.run("sudo vtysh -c 'show running-config'"))
                    dhcp = dhcp_section(d)
                    if dhcp:
                        text += "\n" + dhcp
                    out = Path(args.outdir)
                    out.mkdir(parents=True, exist_ok=True)
                    (out / f"{name}.txt").write_text(text, encoding="utf-8")
                    results[name] = f"saved {out / (name + '.txt')}"
        except Exception as e:  # noqa: BLE001 - devices of other labs are simply unreachable
            if args.devices != ["all"]:
                print(f"{name}: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        if not args.json:
            print(f"==== {name}\n{results[name].rstrip()}")
    if args.json:
        print(json.dumps(results, indent=2))
    if not results:
        sys.exit("No device answered (is the lab started? right inventory?)")


if __name__ == "__main__":
    main()
