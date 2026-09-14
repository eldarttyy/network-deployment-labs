#!/usr/bin/env python3
"""Unit tests. Run with: python3 -m pytest tests/ -q   (or plain unittest)

Everything here runs offline against mock_devices/, so it works in CI with no
lab, no credentials, and no netmiko installed.
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import netlib  # noqa: E402
import compliance_check as cc  # noqa: E402
import push_config as pc  # noqa: E402


class TestInventory(unittest.TestCase):
    def setUp(self):
        self.devices = netlib.load_inventory(REPO / "inventory" / "lab.yaml")

    def test_loads_all_devices(self):
        self.assertEqual(len(self.devices), 6)

    def test_group_vars_merge_into_host(self):
        sw = next(d for d in self.devices if d.name == "plu-idf1-sw01")
        self.assertEqual(sw.vars["ntp_server"], "10.20.10.5")   # from group 'all'
        self.assertEqual(sw.vars["voice_vlan"], 220)            # from group 'access'
        self.assertEqual(sw.vars["user_vlan"], 120)             # host-specific

    def test_host_vars_win_over_group_vars(self):
        sw = next(d for d in self.devices if d.name == "plu-idf2-sw01")
        self.assertEqual(sw.vars["user_vlan"], 130)

    def test_filter_by_group(self):
        access = netlib.filter_devices(self.devices, group="access")
        self.assertEqual(len(access), 5)
        self.assertNotIn("plu-mdf-dist01", [d.name for d in access])

    def test_filter_by_pattern(self):
        idf1 = netlib.filter_devices(self.devices, pattern="plu-idf1-*")
        self.assertEqual({d.name for d in idf1}, {"plu-idf1-sw01", "plu-idf1-sw02"})


class TestMockConnection(unittest.TestCase):
    def setUp(self):
        self.devices = {d.name: d for d in netlib.load_inventory(REPO / "inventory" / "lab.yaml")}

    def test_falls_back_to_default_fixture(self):
        with netlib.connect(self.devices["plu-idf1-sw01"], offline=True) as conn:
            out = conn.send_command("show running-config")
        self.assertIn("hostname plu-access-sw", out)

    def test_device_specific_fixture_wins(self):
        with netlib.connect(self.devices["plu-idf2-sw02"], offline=True) as conn:
            out = conn.send_command("show running-config")
        self.assertIn("hostname plu-idf2-sw02", out)

    def test_missing_fixture_raises(self):
        with netlib.connect(self.devices["plu-idf1-sw01"], offline=True) as conn:
            with self.assertRaises(netlib.ConnectionError_):
                conn.send_command("show nonexistent thing")

    def test_config_push_is_recorded(self):
        conn = netlib.MockConnection(self.devices["plu-idf1-sw01"])
        conn.send_config(["snmp-server location TEST", "ntp server 1.2.3.4"])
        self.assertEqual(len(conn.applied_config), 2)
        self.assertIn("ntp server 1.2.3.4", conn.applied_config)


class TestRedaction(unittest.TestCase):
    def test_secrets_are_redacted(self):
        raw = "\n".join([
            "username admin secret 9 $9$abcXYZ",
            "enable secret 5 $1$foo$bar",
            "snmp-server community SuperSecret RO",
            "line vty 0 15",
            " password 7 04780C1E",
        ])
        out = netlib.redact(raw)
        for leaked in ("$9$abcXYZ", "$1$foo$bar", "SuperSecret", "04780C1E"):
            self.assertNotIn(leaked, out, f"{leaked} leaked through redaction")
        self.assertEqual(out.count("<REDACTED>"), 4)

    def test_non_secret_lines_survive(self):
        raw = "hostname sw01\ninterface Vlan10\n ip address 10.0.0.1 255.255.255.0"
        self.assertEqual(netlib.redact(raw), raw)


class TestNormalize(unittest.TestCase):
    def test_strips_timestamp_noise(self):
        raw = "\n".join([
            "Building configuration...",
            "",
            "Current configuration : 9214 bytes",
            "! Last configuration change at 09:14:22 PST Mon Jul 20 2026",
            "hostname sw01",
        ])
        self.assertEqual(netlib.normalize(raw), ["hostname sw01"])

    def test_two_captures_of_same_config_are_equal(self):
        a = "Current configuration : 100 bytes\n! Last configuration change at 01:00:00\nhostname sw01"
        b = "Current configuration : 100 bytes\n! Last configuration change at 09:00:00\nhostname sw01"
        self.assertEqual(netlib.normalize(a), netlib.normalize(b))


class TestComplianceEngine(unittest.TestCase):
    def setUp(self):
        import yaml
        self.policy = yaml.safe_load(
            (REPO / "rules" / "compliance.yaml").read_text(encoding="utf-8")
        )
        self.devices = {d.name: d for d in netlib.load_inventory(REPO / "inventory" / "lab.yaml")}

    def config_for(self, name):
        with netlib.connect(self.devices[name], offline=True) as conn:
            return conn.send_command("show running-config")

    def test_compliant_device_has_no_findings(self):
        dev = self.devices["plu-idf1-sw01"]
        findings = cc.evaluate(dev, self.config_for("plu-idf1-sw01"), self.policy)
        self.assertEqual(findings, [], f"unexpected findings: {findings[:3]}")

    def test_noncompliant_device_is_caught(self):
        dev = self.devices["plu-idf2-sw02"]
        findings = cc.evaluate(dev, self.config_for("plu-idf2-sw02"), self.policy)
        rules = {f["rule"] for f in findings}
        self.assertIn("Telnet is disabled", rules)
        self.assertIn("No default SNMP communities", rules)
        self.assertIn("AAA is configured", rules)
        self.assertIn("Edge ports have portfast and BPDU guard", rules)

    def test_critical_findings_present_on_bad_device(self):
        dev = self.devices["plu-idf2-sw02"]
        findings = cc.evaluate(dev, self.config_for("plu-idf2-sw02"), self.policy)
        criticals = [f for f in findings if f["severity"] == "critical"]
        self.assertGreaterEqual(len(criticals), 4)

    def test_interface_parsing(self):
        config = self.config_for("plu-idf1-sw01")
        interfaces = cc.split_interfaces(config)
        self.assertIn("GigabitEthernet1/0/1", interfaces)
        self.assertIn("Port-channel1", interfaces)
        self.assertIn("Vlan10", interfaces)
        self.assertIn("spanning-tree bpduguard enable", interfaces["GigabitEthernet1/0/1"])
        # A dedent must end the block — Vlan10's lines must not leak into Vlan1.
        self.assertNotIn("ip address 10.20.10.11 255.255.255.0", interfaces["Vlan1"])

    def test_rule_vars_expand_from_inventory(self):
        dev = self.devices["plu-idf1-sw01"]
        self.assertEqual(cc.expand("logging host {{syslog_server}}", dev),
                         "logging host 10.20.10.6")

    def test_group_scoping(self):
        """A rule scoped to [access] must not fire on a distribution switch."""
        dist = self.devices["plu-mdf-dist01"]
        findings = cc.evaluate(dist, self.config_for("plu-mdf-dist01"), self.policy)
        self.assertNotIn("Edge ports have port-security", {f["rule"] for f in findings})


class TestInterfaceSummary(unittest.TestCase):
    def test_contiguous_range(self):
        names = [f"GigabitEthernet1/0/{i}" for i in range(1, 25)]
        self.assertEqual(cc.summarize_interfaces(names),
                         "GigabitEthernet1/0/1-24 (24 ports)")

    def test_split_ranges(self):
        names = ["Gi1/0/1", "Gi1/0/2", "Gi1/0/7"]
        self.assertEqual(cc.summarize_interfaces(names), "Gi1/0/1-2,7 (3 ports)")

    def test_single(self):
        self.assertEqual(cc.summarize_interfaces(["Gi1/0/5"]), "Gi1/0/5")

    def test_mixed_prefixes_fall_back_to_count(self):
        self.assertEqual(cc.summarize_interfaces(["Gi1/0/1", "Te1/1/1"]), "2 interfaces")


class TestPushSafety(unittest.TestCase):
    def setUp(self):
        self.device = next(d for d in netlib.load_inventory(REPO / "inventory" / "lab.yaml")
                           if d.name == "plu-idf1-sw01")

    def test_renders_inventory_vars(self):
        tpl = (REPO / "templates" / "snmp.j2").read_text(encoding="utf-8")
        lines = pc.render(tpl, self.device)
        self.assertIn("snmp-server location IDF1-R01", lines)
        self.assertIn("snmp-server host 10.20.10.9 version 2c PLU-RO-2026", lines)

    def test_comments_and_blanks_are_stripped(self):
        lines = pc.render("! a comment\n\nntp server 1.2.3.4\n", self.device)
        self.assertEqual(lines, ["ntp server 1.2.3.4"])

    def test_missing_var_is_an_error_not_a_literal(self):
        with self.assertRaises(ValueError) as ctx:
            pc.render("snmp-server location {{nonexistent_var}}", self.device)
        self.assertIn("nonexistent_var", str(ctx.exception))

    def test_forbidden_commands_are_refused(self):
        for bad in ("write erase", "reload", "erase startup-config",
                    "no aaa new-model", "format flash:"):
            with self.assertRaises(ValueError, msg=f"{bad!r} was not blocked"):
                pc.render(bad, self.device)

    def test_normal_commands_pass(self):
        lines = pc.render("no shutdown\nswitchport mode access", self.device)
        self.assertEqual(len(lines), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
