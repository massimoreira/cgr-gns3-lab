# Lab 01 — Enterprise campus network

**Topics:** VLANs, access and trunk ports, LACP bonds, spanning tree, SVIs and inter-VLAN
routing, DHCP (server and relay), one IGP (OSPF or IS-IS), default route,
summarisation of the VLAN networks, and configuring the network by model-driven automation (YAML / RESTCONF).

![Lab 01 topology](figure.png)

## The network

A hierarchical enterprise network. The **access pod** has two access switches (Access1,
Access2) and two distribution switches (Distribution1, Distribution2) — think of the access
network of two buildings of a campus. The distribution switches connect to two core routers
(SpineRouter1, SpineRouter2). The core routers connect to the Internet through **BorderRouter**
and to a datacenter, simulated by a top-of-rack switch (**DatacenterRack**) with one server
(**Ubuntu-Server-5**). **UbuntuInternet** plays the Internet host.

```bash
python tools/cgr_lab.py build labs/lab01-campus --start
```

| Device | Role | Management (eth0) |
|---|---|---|
| Access1, Access2 | access switches | 192.168.200.13, .11 |
| Distribution1, Distribution2 | distribution switches (L2/L3) | 192.168.200.14, .7 |
| SpineRouter1, SpineRouter2 | core routers | 192.168.200.5, .3 |
| BorderRouter | Internet router | 192.168.200.9 |
| DatacenterRack | top-of-rack switch | 192.168.200.12 |
| UserUbuntu1–4 | user hosts, data port **eth1**, address by **DHCP** | — |
| Ubuntu-Server-5, UbuntuInternet | servers, data port **eth1**, static address | — |
| netauto | automation station | 192.168.200.254 |

Cabling (port = port on both ends unless noted):

| From | To |
|---|---|
| Access1 swp1, swp2 | Distribution1 swp1, swp2 |
| Access1 swp3, swp4 | Distribution2 swp3, swp4 |
| Access2 swp1, swp2 | Distribution2 swp1, swp2 |
| Access2 swp3, swp4 | Distribution1 swp3, swp4 |
| Access1 swp5 / swp6 | UserUbuntu1 / UserUbuntu2 |
| Access2 swp5 / swp6 | UserUbuntu3 / UserUbuntu4 |
| Distribution1 swp5, swp6 | Distribution2 swp5, swp6 |
| Distribution1 swp7, swp8 | SpineRouter1 swp7, swp8 |
| Distribution1 swp9, swp10 | SpineRouter2 swp9, swp10 |
| Distribution2 swp7, swp8 | SpineRouter2 swp7, swp8 |
| Distribution2 swp9, swp10 | SpineRouter1 swp9, swp10 |
| SpineRouter1 swp1, swp2 | SpineRouter2 swp1, swp2 |
| BorderRouter swp1, swp2 | SpineRouter1 swp3, swp4 |
| BorderRouter swp3, swp4 | SpineRouter2 swp3, swp4 |
| BorderRouter swp5 | UbuntuInternet |
| DatacenterRack swp5, swp6 | SpineRouter1 swp5, swp6 |
| DatacenterRack swp10, swp11 | SpineRouter2 swp11, swp12 |
| DatacenterRack swp1 | Ubuntu-Server-5 |

## Two access scenarios

Configure **both** scenarios and deliver the configuration of every device for each. The two
scenarios differ **only in where the VLANs are placed** (which access switch has hosts of which
VLAN). Everything else — the requirements below, the routing protocol you chose, the
summarisation, the default route, DHCP — is the same in both. Only the access and distribution
switches change; the core, BorderRouter and datacenter keep the same configuration.

* **Scenario 1 — end-to-end VLANs.** Two access VLANs (**2** and **3**), both with hosts on
  Access1 *and* Access2. Because each VLAN spans both access switches, the access–distribution
  links are layer-2 trunks.
* **Scenario 2 — local VLANs.** VLAN 2 exists only on Access1 and VLAN 3 only on Access2.
  Each access switch only needs its own VLAN, so you may keep layer-2 links (trunks carrying only
  that VLAN) or make the access–distribution links layer 3 (gateway on the access switch) —
  your choice; explain it.

Tip: build each scenario as its own project so you keep both:
`build labs/lab01-campus --name campus-scenario1` and `… --name campus-scenario2`.

## Requirements

1. Two access switches where the end hosts connect, two user VLANs (2 and 3). User-facing ports
   are access ports of the right VLAN (scenario 1: VLAN 2 and 3 on both access switches;
   scenario 2: VLAN 2 only on Access1, VLAN 3 only on Access2).
2. The links between each access switch and each distribution switch are **bundled** (LACP
   bond — "EtherChannel"): trunks in scenario 1; trunks or layer-3 links in scenario 2.
3. Use an addressing scheme based on subnets of **10.8.0.0/16**. Choose **contiguous** subnets
   for the VLANs of the pod (e.g. 10.8.2.0/24 and 10.8.3.0/24) so that they can be summarised
   into one prefix (10.8.2.0/23).
4. The switches where layer 2 ends hold the **SVIs** (gateways) of the VLANs and route between
   them: the distribution switches in scenario 1 (and in scenario 2 if you keep layer 2 up to
   them). With layer 2 up to the distribution switches, choose sensible **root bridges**.
5. **DHCP:** the user hosts get their addresses by DHCP. **You choose where the DHCP server
   runs** — every router and switch of the lab has the ISC DHCP server and relay, so it can be a
   distribution switch, a spine router, the DatacenterRack, …. If the server is not on the switch
   that holds a VLAN's SVI, configure **DHCP relay** on that switch. Explain your choice and check
   the leases on the server.
6. The distribution and core layers (and the datacenter and the border router) route with **one**
   link-state IGP: **OSPF or IS-IS — you choose, only one is required** (see *Routing* below).
   Do **not** run OSPF and IS-IS at the same time on the same network.
7. **Summarise the VLAN networks:** the core (the spine routers) must learn **one summary prefix**
   for the VLAN subnets of the pod (e.g. 10.8.2.0/23), **not** the individual /24s. Check it with
   `show ip route` on a spine router.
8. BorderRouter injects a **default route**, so that any traffic to unknown destinations goes
   to it. The Internet host must be reachable from all VLANs via that default route.
9. The server in the datacenter must be reachable from both VLANs.

### Part A — Routing: OSPF **or** IS-IS (choose one)

Use **one** of the two protocols, in both scenarios. How to obtain the summary of the VLAN
networks (requirement 7) depends on the protocol:

* **OSPF.** The summary is made with `area … range`, which only works on an **ABR**. So use two
  areas: the core, datacenter and border in **area 0**, the pod's VLAN networks (the SVIs, and in
  scenario 2 also the access–distribution links) in another area, e.g. **area 1**. The
  distribution switches then have interfaces in both areas — they are the ABRs — and summarise
  with `area 1 range 10.8.2.0/23`.
* **IS-IS.** There is no `area … range`. Use one level-2 domain and, on the distribution
  switches, announce the summary as a static route to "nowhere" redistributed into IS-IS, keeping
  the individual /24s out of IS-IS:
  `ip route 10.8.2.0/23 blackhole` + `router isis CGR` / `redistribute ipv4 static level-2`.
  In scenario 2 with layer-3 access links, the access switches run IS-IS too: make the pod
  level-1 (access switches `level-1`, distribution switches `level-1-2`, all four with the pod's
  own area in their NET, e.g. 49.0002)
  so the /24s stay inside the pod, and announce only the summary into level 2.

The syntax of both is in the [cheat sheet](../CHEATSHEET.md).

### Part B — the other protocol (optional)
If you want to compare, configure the **other** protocol too — in a **separate copy** of the
project (e.g. `--name campus-scenario1-isis`), never together with the first one. Compare the
routing tables, the default route and the summarisation.

### Part C — The same network by automation
Describe **one scenario** of the access pod (Access1, Access2, Distribution1, Distribution2) as
YAML intent (`/root/cgr/intent/campus.yml` on netauto, model: `cgr-device`) and deploy it.
On switches you already configured by CLI, start with an import (`./apply_intent.py
intent/campus.yml --import Access1 Access2 Distribution1 Distribution2`), review the file and its
notes, and continue from there — a push that would delete hand-made settings is refused:

```bash
cd /root/cgr
./apply_intent.py intent/campus.yml --check            # validate against the YANG model
./apply_intent.py intent/campus.yml --diff             # what would change?
./apply_intent.py intent/campus.yml                    # deploy over SSH
./apply_intent.py intent/campus.yml --restconf         # ... or with RESTCONF
./restconf.py Distribution1 get state/route --content nonconfig
```

Then make one change **only with RESTCONF** (e.g. add VLAN 4 with its SVI and DHCP relay on
both distribution switches) and show the HTTP requests (`./restconf.py -v …` or `curl`).

## How to configure

See the **[cheat sheet](../CHEATSHEET.md)** (interfaces, bonds, VLANs, SVIs, DHCP, OSPF, IS-IS)
and the **[automation toolkit](../../automation/README.md)** (YAML intent, RESTCONF).

Example — Access1 in scenario 1 (VLANs 2 and 3, bonds to both distribution switches as trunks):

```
auto bond1
iface bond1
    bond-slaves swp1 swp2
    bond-mode 802.3ad
    bridge-vids 2 3

auto bond2
iface bond2
    bond-slaves swp3 swp4
    bond-mode 802.3ad
    bridge-vids 2 3

auto swp5
iface swp5
    bridge-access 2

auto swp6
iface swp6
    bridge-access 3

auto bridge
iface bridge
    bridge-vlan-aware yes
    bridge-ports bond1 bond2 swp5 swp6
    bridge-vids 2 3
    bridge-stp on
```

Hosts: the user hosts run a DHCP client on eth1 at start-up; to ask again, run
`dhclient -r eth1; dhclient eth1` on the host (VPCS: `ip dhcp`). Servers: `ip addr add … dev eth1`,
`ip route add default via …` (or edit `/etc/network/interfaces` on the host).

## What to deliver

The configuration of every device for scenario 1 and scenario 2 (from netauto:
`./collect.py all -o /root/scenario1`, then `… -o /root/scenario2`), your intent file for Part C,
the RESTCONF requests you used, and a short explanation of your design choices (addressing, root
bridges, which routing protocol and how you summarised, where DHCP runs). `collect.py` also saves
the **DHCP server and relay configuration** (and the active leases) of the devices where you
configured them. Hand in the GNS3 project with **File → Export portable project**.

> Lab built before 14 Nov 2026? Your netauto still has the old `collect.py` (without DHCP).
> Update it from the lab kit folder on your computer (after `git pull`):
> `python tools/cgr_lab.py put <project-name> automation/collect.py --path /root/cgr/collect.py`
> and run it on netauto as `python3 collect.py all -o /root/scenario1`.
