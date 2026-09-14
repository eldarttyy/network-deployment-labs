#!/usr/bin/env python3
"""Design invariant tests for the failover lab configs.

    python3 -m unittest discover -s tests -q

These are not a substitute for running the lab — nothing here proves the design
converges. They catch the class of mistake that is *invisible until failover*,
which is precisely the class that a lab session on a good day will not find
either:

  * a BGP neighbor with no matching remote-as on the other side
  * an eBGP peer with no inbound or outbound route-map — the leak in test F7
  * an outbound policy that does not end in a deny
  * an iBGP session not sourced from a loopback
  * a long-haul interface with no BFD — the black hole in test F4
  * addressing that does not agree with docs/TOPOLOGY.md
  * an announcement policy that would make the backup site win

A config review catches these too, on a good day, if the reviewer is fresh. This
runs in 40 ms every time.

Pure standard library. It parses IOS configs directly; nothing here needs a lab
or a network.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

CONFIG_DIR = Path(__file__).resolve().parent.parent / "configs"

# From docs/TOPOLOGY.md. If you change the addressing plan, change it here in
# the same commit — that is the point of writing it down twice.
LOOPBACKS = {
    "plu-hq-edge01": "10.255.0.1",
    "plu-hq-edge02": "10.255.0.2",
    "plu-dr-edge01": "10.255.0.3",
}
OUR_ASN = "65001"
OUR_AGGREGATE = "203.0.113.0"
CUSTOMER_ROUTERS = set(LOOPBACKS)
LONG_HAUL_INTERFACES = {           # links where the far end can fail silently
    ("plu-hq-edge01", "GigabitEthernet0/1"),
    ("plu-dr-edge01", "GigabitEthernet0/1"),
}


def load_configs() -> dict[str, str]:
    configs = {}
    for path in sorted(CONFIG_DIR.rglob("*.cfg")):
        text = path.read_text()
        m = re.search(r"^hostname (\S+)", text, re.MULTILINE)
        assert m, f"{path} has no hostname"
        configs[m.group(1)] = text
    return configs


def interfaces(config: str) -> dict[str, list[str]]:
    blocks: dict[str, list[str]] = {}
    current = None
    for line in config.splitlines():
        m = re.match(r"^interface\s+(\S+)", line)
        if m:
            current = m.group(1)
            blocks[current] = []
            continue
        if current is None:
            continue
        if line and not line.startswith(" "):
            current = None
            continue
        blocks[current].append(line.strip())
    return blocks


def bgp_neighbors(config: str) -> dict[str, dict[str, list[str]]]:
    """{neighbor_ip: {'lines': [...], 'remote_as': '...'}}"""
    out: dict[str, dict] = {}
    for line in config.splitlines():
        m = re.match(r"\s*neighbor (\d+\.\d+\.\d+\.\d+) (.*)", line)
        if not m:
            continue
        ip, rest = m.group(1), m.group(2).strip()
        entry = out.setdefault(ip, {"lines": [], "remote_as": None})
        entry["lines"].append(rest)
        if rest.startswith("remote-as "):
            entry["remote_as"] = rest.split()[1]
    return out


CONFIGS = load_configs()


class TestInventory(unittest.TestCase):

    def test_all_expected_devices_are_present(self):
        expected = CUSTOMER_ROUTERS | {"isp1-pe1", "isp2-pe1", "isp2-pe2"}
        self.assertEqual(set(CONFIGS), expected)

    def test_loopback_addresses_match_the_topology_document(self):
        for host, addr in LOOPBACKS.items():
            block = interfaces(CONFIGS[host])["Loopback0"]
            self.assertIn(f"ip address {addr} 255.255.255.255", block,
                          f"{host} Loopback0 disagrees with docs/TOPOLOGY.md")

    def test_router_id_matches_loopback(self):
        """A router-id that drifts from the loopback makes every 'show bgp'
        output need a translation step, at the worst possible moment."""
        for host, addr in LOOPBACKS.items():
            self.assertIn(f"bgp router-id {addr}", CONFIGS[host], host)
            self.assertIn(f"router-id {addr}", CONFIGS[host], host)


class TestBGPSessions(unittest.TestCase):

    def test_every_neighbor_has_a_remote_as(self):
        for host, config in CONFIGS.items():
            for ip, entry in bgp_neighbors(config).items():
                self.assertIsNotNone(entry["remote_as"],
                                     f"{host}: neighbor {ip} has no remote-as")

    def test_ibgp_is_a_full_mesh(self):
        """Three routers, no route reflector: every one must peer with the
        other two, or a prefix learned at one site never reaches the third —
        and iBGP does not re-advertise, so nothing warns you."""
        for host, addr in LOOPBACKS.items():
            peers = {ip for ip, e in bgp_neighbors(CONFIGS[host]).items()
                     if e["remote_as"] == OUR_ASN}
            expected = set(LOOPBACKS.values()) - {addr}
            self.assertEqual(peers, expected, f"{host} iBGP mesh is incomplete")

    def test_ibgp_sessions_are_sourced_from_loopback(self):
        """The reason for peering on loopbacks: the session survives losing any
        one physical path between the two routers. An iBGP session on a physical
        interface dies with that interface, which defeats the redundancy."""
        for host in LOOPBACKS:
            for ip, entry in bgp_neighbors(CONFIGS[host]).items():
                if entry["remote_as"] != OUR_ASN:
                    continue
                self.assertIn("update-source Loopback0", entry["lines"],
                              f"{host} -> {ip} iBGP is not sourced from Loopback0")

    def test_ibgp_sets_next_hop_self(self):
        """Without next-hop-self the eBGP next hop is passed into iBGP, and the
        other routers have no route to it. The session comes up, the routes
        arrive, and none of them are usable."""
        for host in LOOPBACKS:
            for ip, entry in bgp_neighbors(CONFIGS[host]).items():
                if entry["remote_as"] != OUR_ASN:
                    continue
                self.assertIn("next-hop-self", entry["lines"],
                              f"{host} -> {ip} is missing next-hop-self")

    def test_ebgp_sessions_are_authenticated(self):
        for host in LOOPBACKS:
            for ip, entry in bgp_neighbors(CONFIGS[host]).items():
                if entry["remote_as"] == OUR_ASN:
                    continue
                self.assertTrue(any(line.startswith("password") for line in entry["lines"]),
                                f"{host} -> {ip} eBGP session has no password")

    def test_ebgp_sessions_use_bfd(self):
        """Test case F2: without BFD, a peer that stops forwarding but keeps the
        link up is not detected until the hold timer expires."""
        for host in LOOPBACKS:
            for ip, entry in bgp_neighbors(CONFIGS[host]).items():
                if entry["remote_as"] == OUR_ASN:
                    continue
                self.assertIn("fall-over bfd", entry["lines"],
                              f"{host} -> {ip} eBGP has no BFD")

    def test_ebgp_sessions_have_a_maximum_prefix_limit(self):
        for host in LOOPBACKS:
            for ip, entry in bgp_neighbors(CONFIGS[host]).items():
                if entry["remote_as"] == OUR_ASN:
                    continue
                self.assertTrue(any(line.startswith("maximum-prefix") for line in entry["lines"]),
                                f"{host} -> {ip} has no maximum-prefix guard")


class TestRoutingPolicy(unittest.TestCase):

    def test_every_ebgp_peer_has_both_route_maps(self):
        """The F7 leak. An eBGP session with no outbound policy announces
        everything it knows, and a customer with two providers and no outbound
        filter becomes transit between them."""
        for host in LOOPBACKS:
            for ip, entry in bgp_neighbors(CONFIGS[host]).items():
                if entry["remote_as"] == OUR_ASN:
                    continue
                joined = " ".join(entry["lines"])
                self.assertRegex(joined, r"route-map \S+ in",
                                 f"{host} -> {ip} has no inbound route-map")
                self.assertRegex(joined, r"route-map \S+ out",
                                 f"{host} -> {ip} has no outbound route-map")

    def test_outbound_route_maps_end_in_deny(self):
        """An outbound policy whose last clause is a permit relies on an implicit
        deny that is easy to lose in the next edit. Make it explicit."""
        for host in LOOPBACKS:
            config = CONFIGS[host]
            out_maps = set(re.findall(r"neighbor \S+ route-map (\S+) out", config))
            self.assertTrue(out_maps, f"{host} has no outbound route-maps at all")
            for name in out_maps:
                clauses = re.findall(rf"^route-map {re.escape(name)} (permit|deny) (\d+)",
                                     config, re.MULTILINE)
                self.assertTrue(clauses, f"{host}: route-map {name} is referenced but not defined")
                last = max(clauses, key=lambda c: int(c[1]))
                self.assertEqual(last[0], "deny",
                                 f"{host}: route-map {name} does not end in an explicit deny")

    def test_outbound_policy_only_permits_our_aggregate(self):
        for host in LOOPBACKS:
            config = CONFIGS[host]
            self.assertIn(f"ip prefix-list OUR-AGGREGATE seq 5 permit {OUR_AGGREGATE}/24", config,
                          f"{host} has no OUR-AGGREGATE prefix-list")
            for name in set(re.findall(r"neighbor \S+ route-map (\S+) out", config)):
                body = re.search(rf"^route-map {re.escape(name)} permit \d+\n((?: .*\n)*)",
                                 config, re.MULTILINE)
                self.assertIsNotNone(body, f"{host}: {name} has no permit clause")
                self.assertIn("match ip address prefix-list OUR-AGGREGATE", body.group(1),
                              f"{host}: {name} permits more than our aggregate")

    def test_inbound_policy_rejects_martians_and_our_own_space(self):
        for host in LOOPBACKS:
            config = CONFIGS[host]
            self.assertIn(f"ip prefix-list MARTIANS seq 40 permit {OUR_AGGREGATE}/24 le 32", config,
                          f"{host}: MARTIANS does not include our own space — accepting our own "
                          f"prefix back from a provider is how you black-hole yourself")
            for name in set(re.findall(r"neighbor \S+ route-map (\S+) in", config)):
                clauses = re.findall(
                    rf"^route-map {re.escape(name)} (permit|deny) (\d+)\n((?: .*\n)*)",
                    config, re.MULTILINE)
                self.assertTrue(clauses, f"{host}: route-map {name} is not defined")
                action, _seq, body = min(clauses, key=lambda c: int(c[1]))
                self.assertEqual(action, "deny",
                                 f"{host}: inbound route-map {name} does not start with a deny")
                self.assertIn("match ip address prefix-list MARTIANS", body,
                              f"{host}: inbound route-map {name} does not drop martians first")

    def test_aggregate_is_originated_by_a_null_route(self):
        """`network 203.0.113.0 mask ...` announces nothing unless a matching
        route exists in the table. The static to Null0 is what makes it real."""
        for host in LOOPBACKS:
            config = CONFIGS[host]
            self.assertIn(f"network {OUR_AGGREGATE} mask 255.255.255.0", config, host)
            self.assertRegex(config, rf"ip route {re.escape(OUR_AGGREGATE)} 255\.255\.255\.0 Null0",
                             f"{host}: network statement with nothing to originate")

    def test_no_more_specifics_are_announced(self):
        """Announcing a /25 per site defeats the whole design: the internet
        follows longest match to whichever site owns the /25, healthy or not,
        and the backup path is never used."""
        for host in LOOPBACKS:
            config = CONFIGS[host]
            announced = re.findall(r"^\s*network (\S+) mask (\S+)", config, re.MULTILINE)
            for net, mask in announced:
                self.assertEqual((net, mask), (OUR_AGGREGATE, "255.255.255.0"),
                                 f"{host} announces {net} {mask} — only the aggregate may be announced")


class TestSiteRoles(unittest.TestCase):

    def test_local_preference_ranks_the_exits_correctly(self):
        """ISP1 at HQ (200) > ISP2 at HQ (150) > ISP2 at DR (100)."""
        prefs = {}
        for host in LOOPBACKS:
            found = re.findall(r"set local-preference (\d+)", CONFIGS[host])
            self.assertEqual(len(found), 1, f"{host} should set exactly one local preference")
            prefs[host] = int(found[0])
        self.assertGreater(prefs["plu-hq-edge01"], prefs["plu-hq-edge02"])
        self.assertGreater(prefs["plu-hq-edge02"], prefs["plu-dr-edge01"])

    def test_only_the_dr_site_prepends(self):
        """A prepend at the primary site makes both announcements unattractive
        and hands path selection to whatever the rest of the internet feels
        like. It is also invisible from inside the AS."""
        for host in ("plu-hq-edge01", "plu-hq-edge02"):
            self.assertNotIn("as-path prepend", CONFIGS[host],
                             f"{host} is the primary site and must not prepend")
        self.assertIn("set as-path prepend 65001 65001 65001", CONFIGS["plu-dr-edge01"])

    def test_dr_also_uses_a_provider_community(self):
        """Prepending alone is a hint that any network with its own local-pref
        policy will ignore. The community is honoured directly by ISP2."""
        self.assertIn("set community 64513:80 additive", CONFIGS["plu-dr-edge01"])
        for isp in ("isp2-pe1", "isp2-pe2"):
            self.assertIn("ip community-list standard DEPREF permit 64513:80", CONFIGS[isp],
                          f"{isp} does not honour the community the DR site sends")


class TestConvergence(unittest.TestCase):

    def test_long_haul_interfaces_have_bfd(self):
        """Test case F4. A DWDM span failing mid-path leaves the client-side
        interface up at both ends; link-down detection never fires."""
        for host, iface in LONG_HAUL_INTERFACES:
            block = interfaces(CONFIGS[host])[iface]
            self.assertTrue(any("bfd" in line for line in block),
                            f"{host} {iface} is a long-haul link with no BFD — "
                            f"a silent transport failure would black-hole for the "
                            f"OSPF dead interval")

    def test_bfd_timers_are_not_recklessly_aggressive(self):
        """Sub-300 ms on a long-haul circuit flaps on ordinary jitter, and a
        flapping BFD session takes the routing down every time — worse than no
        BFD at all."""
        for host in LOOPBACKS:
            for interval in re.findall(r"interval min-tx (\d+)", CONFIGS[host]):
                self.assertGreaterEqual(int(interval), 300,
                                        f"{host}: BFD min-tx {interval} ms is too aggressive "
                                        f"for a long-haul circuit")

    def test_ebgp_hold_timers_are_shortened(self):
        """The IOS default is 180 s. Three minutes of black-holing is not a
        failover; BFD is the primary mechanism, and this is the backstop."""
        for host in LOOPBACKS:
            for ip, entry in bgp_neighbors(CONFIGS[host]).items():
                if entry["remote_as"] == OUR_ASN:
                    continue
                timers = [line for line in entry["lines"] if line.startswith("timers ")]
                self.assertTrue(timers, f"{host} -> {ip} uses the 180 s default hold timer")
                keepalive, hold = (int(x) for x in timers[0].split()[1:3])
                self.assertLessEqual(hold, 30, f"{host} -> {ip} hold timer {hold}s is too long")
                self.assertEqual(hold, keepalive * 3,
                                 f"{host} -> {ip} hold should be 3x keepalive")

    def test_ospf_is_passive_by_default(self):
        """Passive-by-default means a new interface never forms an unintended
        adjacency. The opposite default is how a customer LAN ends up peering
        with your IGP."""
        for host in LOOPBACKS:
            self.assertIn("passive-interface default", CONFIGS[host], host)


class TestSecurityBaseline(unittest.TestCase):
    """The same expectations project 02 enforces on the access layer. An edge
    router is not exempt because it is 'just the lab'."""

    def test_ssh_only_and_aaa_configured(self):
        for host in LOOPBACKS:
            config = CONFIGS[host]
            self.assertIn("aaa new-model", config, host)
            self.assertIn(" transport input ssh", config, host)
            self.assertNotIn("transport input telnet", config, host)
            self.assertIn("ip ssh version 2", config, host)

    def test_no_real_secrets_are_committed(self):
        """Every credential in these files is the literal string REPLACE_ME.
        A lab config with a real password in it is a real password in git."""
        for host, config in CONFIGS.items():
            for line in config.splitlines():
                if re.search(r"(password|secret|community) \S", line) and "REPLACE_ME" not in line:
                    self.assertNotRegex(
                        line, r"(password|secret) (0 )?\S+",
                        f"{host}: possible committed credential: {line.strip()}")

    def test_urpf_and_antispoofing_on_internet_facing_interfaces(self):
        for host in LOOPBACKS:
            block = interfaces(CONFIGS[host])["GigabitEthernet0/0"]
            self.assertIn("ip verify unicast source reachable-via rx", block,
                          f"{host} Gi0/0 has no uRPF")
            self.assertIn("ip access-group INTERNET-IN in", block,
                          f"{host} Gi0/0 has no inbound ACL")

    def test_snmp_is_acl_restricted(self):
        for host in LOOPBACKS:
            self.assertRegex(CONFIGS[host], r"snmp-server community \S+ RO SNMP_ACL", host)


if __name__ == "__main__":
    unittest.main()
