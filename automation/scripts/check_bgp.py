#!/usr/bin/env python3
"""
check_bgp.py - check the Lab 04 requirements by reading the routers' state over RESTCONF.

    ./scripts/check_bgp.py            run all checks, exit code 0 only if all pass

Each router's RESTCONF server returns its live state under cgr-device:device/state:
    state/bgp-neighbor   [{address, remote-as, state, prefixes-received}]
    state/route          [{prefix, protocol, next-hop: [...]}]   (the routing table)
    state/interface      [{name, oper-status, address: [...]}]
    state/ospf-neighbor  [{router-id, interface, state, address}]
Requirement 11 also logs in over SSH (cgrlib.Device) to run ping.
Try: ./restconf.py R4 get state/route --content nonconfig
"""
import re
import sys
from ipaddress import ip_network
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # /root/cgr
from cgrlib import Device, load_inventory      # noqa: E402
from restconf import Restconf                  # noqa: E402

inv = load_inventory()
results = []

ROUTERS = ("R1", "R2", "R3", "R4", "R5", "R6")

# Requirements 2 and 3: every internal link must have a Full OSPF adjacency,
# as {interface: neighbour router-id}.  The state does not expose the area, but a
# missing link or a mismatched area (no adjacency) shows up here.
OSPF_LINKS = {
    "R1": {("swp2", "10.2.2.2"), ("swp3", "10.3.3.3")},
    "R2": {("swp2", "10.1.1.1"), ("swp4", "10.3.3.3")},
    "R3": {("swp1", "10.1.1.1"), ("swp4", "10.2.2.2")},
    "R4": {("swp2", "10.5.5.5"), ("swp4", "10.6.6.6")},
    "R5": {("swp2", "10.4.4.4"), ("swp1", "10.6.6.6")},
    "R6": {("swp4", "10.4.4.4"), ("swp1", "10.5.5.5")},
}

# Requirement 5: these two eBGP links must not appear in either OSPF instance.
EBGP_SUBNETS = ("192.168.14.0/30", "192.168.34.0/30")

# Requirements 7 and 8: the only prefixes the two ASes advertise.
BANK_SUMMARY = "10.20.0.0/21"          # R2's Lo200-Lo207, after Part C
BANK_BLOCK = ip_network("10.20.0.0/16")
PROVIDER_SUMMARY = "172.16.0.0/20"     # R5's Lo0/4/8/12
PROVIDER_BLOCK = ip_network("172.16.0.0/12")


def state(router, what):
    """GET .../cgr-device:device/state/<what> on a router; returns a list of entries."""
    r = Restconf(inv[router]["host"])
    data = r.get(f"state/{what}", content="nonconfig")
    return data.get(f"cgr-device:{what}", [])


def route(router, prefix):
    """The best route for prefix, or None."""
    return next((r for r in state(router, "route") if r["prefix"] == prefix), None)


def received(router, peer_address):
    """prefixes-received on the session with peer_address, or None if there is no such session."""
    return next((p.get("prefixes-received") for p in state(router, "bgp-neighbor")
                 if p["address"] == peer_address), None)


def routes_in(router, block):
    """BGP-learned prefixes of router inside block."""
    return sorted(r["prefix"] for r in state(router, "route")
                  if r["protocol"] == "bgp"
                  and ip_network(r["prefix"]).subnet_of(block))


def ping(router, source, target):
    """True if router can ping target from source, plus a short detail string."""
    try:
        with Device(inv[router]) as d:
            out = d.run(f"ping -I {source} -c 3 -W 2 {target}")
    except Exception as exc:                     # SSH or ping error: report a failed check
        return False, str(exc)
    m = re.search(r"(\d+) packets transmitted, (\d+) (?:packets )?received", out)
    sent, received_count = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    return received_count > 0 and received_count == sent, f"{received_count}/{sent} replies"


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")


# ---- requirements 2 and 3: OSPF is up on every internal link of both ASes
for router, expected in OSPF_LINKS.items():
    nbrs = sorted(state(router, "ospf-neighbor"), key=lambda n: n["interface"])
    got = {(n["interface"], n["router-id"]) for n in nbrs}
    all_full = all(str(n.get("state", "")).startswith("Full") for n in nbrs)
    detail = ", ".join(f"{n['interface']}->{n['router-id']} {n.get('state', '?')}"
                       for n in nbrs) or "no neighbours"
    check(f"{router} OSPF adjacencies", got == expected and all_full, detail)

# ---- requirement 5: the eBGP subnets are not in OSPF
problems = []
for router in ROUTERS:
    for r in state(router, "route"):
        if r["prefix"] in EBGP_SUBNETS and r["protocol"] == "ospf":
            problems.append(f"{router} has OSPF route {r['prefix']}")
for router, iface in (("R1", "swp1"), ("R3", "swp3"), ("R4", "swp1"), ("R4", "swp3")):
    if any(n["interface"] == iface for n in state(router, "ospf-neighbor")):
        problems.append(f"{router}/{iface} has an OSPF neighbour")
check("eBGP links kept out of OSPF", not problems,
      "; ".join(problems) or "no eBGP subnet in OSPF")

# ---- requirement 6: every BGP session is Established
for router in ["R1", "R2", "R3", "R4", "R5", "R6"]:
    peers = state(router, "bgp-neighbor")
    down = [p["address"] for p in peers if p.get("state") != "Established"]
    check(f"{router} BGP sessions", peers and not down,
          f"{len(peers)} peers" + (f", not established: {down}" if down else ""))

# ---- requirement 7: R2 announces Lo200-Lo207 as one summary, and nothing else leaves the Bank
for router in ("R1", "R3"):
    n = received(router, "10.2.2.2")
    check(f"{router} receives one prefix from R2", n == 1, f"prefixes from R2: {n}")
for peer in ("192.168.14.1", "192.168.34.1"):
    n = received("R4", peer)
    check(f"R4 receives one prefix from Bank peer {peer}", n == 1, f"prefixes: {n}")
for router in ("R1", "R3", "R4"):
    prefixes = routes_in(router, BANK_BLOCK)
    check(f"{router} Bank-block BGP routes", prefixes == [BANK_SUMMARY],
          ", ".join(prefixes) or "no 10.20/16 BGP route")

# ---- requirement 8: R5 announces Lo0/4/8/12 as one summary, and nothing else leaves the Provider
for router, peer in (("R1", "192.168.14.2"), ("R3", "192.168.34.2")):
    n = received(router, peer)
    check(f"{router} receives one prefix from R4", n == 1, f"prefixes from R4: {n}")
for router in ("R1", "R2", "R3"):
    prefixes = routes_in(router, PROVIDER_BLOCK)
    check(f"{router} Provider-block BGP routes", prefixes == [PROVIDER_SUMMARY],
          ", ".join(prefixes) or "no 172.16/12 BGP route")

# ---- requirement 9: R4 prefers the path via R4-R3 to reach the Bank
r = route("R4", BANK_SUMMARY)
check("R4 prefers the R4-R3 path to the Bank",
      r is not None and r.get("protocol") == "bgp" and "192.168.34.1" in r.get("next-hop", []),
      f"next-hop {r.get('next-hop')}" if r else "no route")

# ---- requirement 10: Bank routers prefer the R1-R4 link to reach the Provider
for router, next_hop in (("R1", "192.168.14.2"), ("R2", "10.1.1.1"), ("R3", "10.1.1.1")):
    r = route(router, PROVIDER_SUMMARY)
    check(f"{router} Provider path via R1",
          r is not None and r.get("protocol") == "bgp" and next_hop in r.get("next-hop", []),
          f"next-hop {r.get('next-hop')}" if r else "no route")

# ---- requirement 11: connectivity between R2's and R5's BGP-announced networks
for router, source, target in (("R2", "10.20.0.1", "172.16.4.1"),
                               ("R5", "172.16.4.1", "10.20.0.1")):
    ok, detail = ping(router, source, target)
    check(f"{router}: {source} -> {target}", ok, detail)

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
