# Cheat sheet — configuring the lab routers and switches

Every router/switch is a small Linux node with FRRouting. Ports are `swp1`, `swp2`, …
(`eth0` = management). You configure:

* **interfaces, bridges, VLANs, bonds, SVIs** in `/etc/network/interfaces`
  (ifupdown2 — the format used by Cumulus Linux), then apply with `ifreload -a`;
* **routing** with `vtysh` (Cisco-like CLI), then `write memory`.

In the GNS3 canvas the ports are labelled `eth1`, `eth2`, …; inside the node they are
`swp1`, `swp2`, … (the cable on `eth5` is `swp5`).

Keep the management block at the top of `/etc/network/interfaces`; add your configuration
below the `# ---- your data-plane configuration` line. Indent option lines with spaces.
`ifreload -a` only applies the differences, so you can run it as often as you like.

The tables also show the equivalent **Cumulus NVUE** command (used in previous years' slides
and in NVIDIA Air), to help you read older material.

## Layer 2

| `/etc/network/interfaces` | Cumulus NVUE equivalent |
|---|---|
| `auto bridge` / `iface bridge` / `    bridge-vlan-aware yes` / `    bridge-ports swp5 swp6 bond1` / `    bridge-vids 2 3` | `nv set bridge domain br_default vlan 2,3` |
| `auto swp5` / `iface swp5` / `    bridge-access 2` | `nv set interface swp5 bridge domain br_default access 2` |
| `iface swp1` / `    bridge-vids 2 3` (and list swp1 in `bridge-ports`) | `nv set interface swp1 bridge domain br_default vlan 2,3` (trunk) |
| `bridge-pvid 1` under `iface bridge` | `nv set bridge domain br_default untagged 1` |
| `auto bond1` / `iface bond1` / `    bond-slaves swp1 swp2` / `    bond-mode 802.3ad` / `    bond-lacp-rate fast` | `nv set interface bond1 bond member swp1,swp2` |
| under `iface bond1`: `    bridge-vids 2 3`, and put `bond1` (not swp1/swp2) in `bridge-ports` | `nv set interface bond1 bridge domain br_default vlan 2,3` |
| under `iface bond1`: `    address 10.8.0.1/30` | `nv set interface bond1 ip address 10.8.0.1/30` (L3 bond) |
| `auto vlan2` / `iface vlan2` / `    address 10.8.2.1/24` / `    vlan-id 2` / `    vlan-raw-device bridge` | `nv set interface vlan2 ip address 10.8.2.1/24` (SVI) |
| under `iface bridge`: `    bridge-stp on` / `    bridge-bridgeprio 4096` | `nv set bridge domain br_default stp priority 4096` |
| `auto swp1` / `iface swp1` / `    address 10.8.1.1/30` | `nv set interface swp1 ip address 10.8.1.1/30` |
| `auto lo` / `iface lo inet loopback` / `    address 10.8.255.1/32` | `nv set interface lo ip address 10.8.255.1/32` |
| `ifreload -a` | `nv config apply` |
| `ip -br addr`, `bridge vlan show`, `bridge link`, `cat /proc/net/bonding/bond1` | `nv show interface`, `nv show bridge domain br_default vlan` |

Spanning tree is the Linux kernel's STP (802.1D), not RSTP/MSTP — the root bridge and
blocked-port logic is the same, convergence is slower. Useful checks: `bridge link` (port
states), `ip -d link show bridge` (root id, bridge id), `bridge vlan show`, `bridge fdb show`.

## Routing (vtysh)

```
vtysh
conf t
 router ospf
  ospf router-id 10.8.255.1
  default-information originate always
  area 1 range 10.8.0.0/22
  area 1 virtual-link 10.8.255.9
 interface swp1
  ip ospf area 0
  ip ospf network point-to-point
  ip ospf priority 255
  ip ospf cost 100
 interface swp5
  ip ospf area 0
  ip ospf passive
 end
write memory
```

`default-information originate [always]` injects a default route · `area X range P` summarises
at an ABR · `summary-address P` summarises redistributed routes (ASBR) · `area X virtual-link RID`
builds a virtual link through area X · `ip ospf network broadcast|point-to-point` · `ip ospf priority`
controls the DR election · `ip ospf passive` stops hellos on host-facing ports.

| vtysh | Cumulus NVUE equivalent |
|---|---|
| `router ospf` / `ospf router-id X` | `nv set vrf default router ospf router-id X` |
| `interface swp1` / `ip ospf area 0` | `nv set interface swp1 router ospf area 0` |
| `ip ospf network broadcast` | `nv set interface swp1 router ospf network-type broadcast` |
| `ip ospf priority 255` | `nv set interface swp1 router ospf priority 255` |
| `ip ospf passive` | `nv set interface swp1 router ospf passive on` |
| `area 1 range P` | `nv set vrf default router ospf area 1 range P` |
| `default-information originate [always]` | `nv set vrf default router ospf default-originate on` (+ `always on`) |
| `router bgp 65001` | `nv set router bgp autonomous-system 65001` |
| `neighbor N remote-as 65002` | `nv set vrf default router bgp neighbor N remote-as 65002` |
| `address-family ipv4 unicast` / `network P` | `nv set vrf default router bgp address-family ipv4-unicast network P` |
| `show ip ospf neighbor` | `nv show vrf default router ospf neighbor` |

(NVUE spellings vary slightly between Cumulus releases; they are given for reference only.)

Useful show commands: `show ip route`, `show ip ospf database`, `show ip ospf interface`,
`show bgp summary`, `show bgp ipv4 unicast`, `show running-config`.

> FRR advertises addresses configured on `lo` as /32 host routes, whatever mask you give them.
> If you want a "loopback" subnet advertised with its real mask (e.g. /27, as on Cisco), create
> a dummy interface instead: `auto lo1` / `iface lo1` / `    link-type dummy` / `    address 172.16.9.33/27`.

## DHCP

The DHCP server and relay are installed on **every** router and switch: run the server where you
prefer, and a relay on each switch that holds a client VLAN's SVI if the server is elsewhere.
`./collect.py` on netauto saves both configurations with each device's backup.

**Server** (ISC dhcpd) — `/etc/dhcp/dhcpd.conf`:
```
subnet 10.8.2.0 netmask 255.255.255.0 {
  range 10.8.2.100 10.8.2.199;
  option routers 10.8.2.1;
  option domain-name-servers 10.8.100.10;
}
subnet 10.8.100.0 netmask 255.255.255.252 {     # the server's own link: declare it, even empty
}
```
`/etc/default/isc-dhcp-server`: `INTERFACESv4="swp5"` (the interfaces where requests arrive), then
`service isc-dhcp-server restart`. Check: `dhcpd -t` (syntax), `cat /var/lib/dhcp/dhcpd.leases`.

**Relay** (ISC dhcrelay, on the switch that holds the SVI) — `/etc/default/isc-dhcp-relay`:
```
SERVERS="10.8.100.1"
INTERFACES=""
OPTIONS="-id vlan2 -id vlan3 -iu swp7 -iu swp8"
```
(`-id` = interfaces facing the clients, `-iu` = interfaces towards the server), then
`service isc-dhcp-relay restart`. The server must have a route back to the relay's SVI subnets.

**Clients:** Linux hosts `dhclient -r eth1; dhclient -v eth1`; VPCS `ip dhcp`.

| Linux / ISC | Cumulus NVUE equivalent |
|---|---|
| `dhcpd.conf` subnet + `range` | `nv set service dhcp-server default pool 10.8.2.0/24 range …` |
| `isc-dhcp-relay` SERVERS / `-id` / `-iu` | `nv set service dhcp-relay default server …` / `nv set service dhcp-relay default interface …` |

## IS-IS (vtysh)

```
conf t
 router isis CGR
  net 49.0001.0100.0825.5001.00
  is-type level-2-only
 interface swp7
  ip router isis CGR
  isis network point-to-point
 interface lo
  ip router isis CGR
  isis passive
 end
write memory
```
Show: `show isis neighbor`, `show isis database detail`, `show isis route`.

Summarise into IS-IS (there is no `area … range`): on the router that owns the networks,
keep the individual subnets out of IS-IS and announce the summary as a static route to nowhere:
```
conf t
 ip route 10.8.2.0/23 blackhole
 router isis CGR
  redistribute ipv4 static level-2
 end
write memory
```

## RESTCONF (every router/switch)

`https://<eth0 address>/restconf`, user `cgr`, password `cgrlab`, YANG module `cgr-device`
(`pyang -f tree yang/cgr-device@2026-09-15.yang` on netauto).

```bash
R=https://192.168.200.14/restconf/data/cgr-device:device
curl -sk -u cgr:cgrlab "$R?content=config"                        # configuration
curl -sk -u cgr:cgrlab "$R/state/route"                            # operational state
curl -sk -u cgr:cgrlab -X PUT -H "Content-Type: application/yang-data+json" \
     -d '{"cgr-device:svi": [{"vlan": 4, "address": ["10.8.4.1/24"]}]}' "$R/svi=4"
curl -sk -u cgr:cgrlab -X DELETE "$R/svi=4"
```

A write that would remove configuration typed by hand is refused with `409 resource-denied`.
Keep it: `./apply_intent.py <file> --import <device>` on netauto (then push). Drop it: add
`?force=true` to the URL.

## EVPN-VXLAN (Lab 05)

```
show bgp summary                              # IPv4 (underlay) and L2VPN EVPN sessions
show evpn vni                                 # VNIs: type L2/L3, VXLAN interface, remote VTEPs, VRF
show evpn vni 10010                           # one VNI in detail (flood list = remote VTEPs)
show bgp l2vpn evpn route type multicast      # type 3 (inclusive multicast): BUM flooding
show bgp l2vpn evpn route type macip          # type 2: MAC / MAC+IP of the hosts
show bgp l2vpn evpn route type prefix         # type 5: IP prefixes of the tenants
show evpn mac vni 10010                       # local / remote MACs
show evpn arp-cache vni 10010                 # neighbours known to EVPN (ARP suppression)
show vrf ; show ip route vrf RED
```
```bash
ip -d link show vni10010                      # VXLAN device: VNI, local VTEP, nolearning
bridge vlan show ; bridge fdb show | grep vni # VLAN-aware bridge, MACs behind VXLAN tunnels
ip route show vrf RED ; ip neigh show vrf RED
```

## Linux hosts (UserUbuntu*, servers)

The hosts are small Debian containers; the data port is `eth1`.

```bash
ip addr add 10.8.2.10/24 dev eth1
ip route add default via 10.8.2.1
ping 10.8.3.10 ; traceroute 10.8.100.10
python3 -m http.server 80            # a quick "server" on Ubuntu-Server-5
```

To keep the address after a restart, edit `/etc/network/interfaces` on the host
(or right-click the node in GNS3 → *Edit config*):
```
auto eth1
iface eth1 inet static
    address 10.8.2.10
    netmask 255.255.255.0
    gateway 10.8.2.1
```
