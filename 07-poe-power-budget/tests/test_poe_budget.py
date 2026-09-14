#!/usr/bin/env python3
"""Tests for the PoE budget calculator.

    python3 -m unittest discover -s tests -q

The interesting tests are the ones about the gap between *allocated* and
*measured* power, because that gap is the entire failure mode this tool exists
to prevent.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from poe_budget import (  # noqa: E402
    DeviceType,
    PlannedLoad,
    SwitchModel,
    SwitchPlan,
    analyse,
    check_redundancy,
    compare_to_live,
    load_device_types,
    load_switch_models,
    parse_show_power_inline,
)

TYPES = load_device_types()
MODELS = load_switch_models()

C9300_48P_715 = MODELS[("C9300-48P", "PWR-C1-715WAC", 1, "single")]
C9300_48P_1100R = MODELS[("C9300-48P", "PWR-C1-1100WAC", 2, "redundant")]
C9300_48P_715C = MODELS[("C9300-48P", "PWR-C1-715WAC", 2, "combined")]


def plan(model: SwitchModel, *loads: tuple[str, int]) -> SwitchPlan:
    """plan(model, ("AIR-AP2802I", 24), ("IP Phone 8841", 12))

    Device names are passed verbatim rather than as keyword arguments, because
    the real names contain both hyphens and spaces and no mangling scheme
    survives both.
    """
    return SwitchPlan("test-sw", model, [PlannedLoad(name, n) for name, n in loads])


class TestAllocationVsDraw(unittest.TestCase):
    """The core of the tool."""

    def test_class_4_aps_are_budgeted_at_30w_not_their_actual_draw(self):
        a = analyse(plan(C9300_48P_715, ("AIR-AP2802I", 10)), TYPES)
        self.assertAlmostEqual(a.allocated_w, 300.0)     # 10 x 30.0
        self.assertAlmostEqual(a.typical_draw_w, 154.0)  # 10 x 15.4

    def test_the_classic_failure_24_class4_aps_on_a_715w_supply(self):
        """The scenario from the module docstring.

        24 class-4 APs allocate 720 W against a 437 W budget. Their measured
        draw would be about 370 W, which fits — so `show power inline` on a
        half-deployed switch shows plenty of headroom right up until the point
        where the next AP does not come up.
        """
        a = analyse(plan(C9300_48P_715, ("AIR-AP2802I", 24)), TYPES)
        self.assertEqual(a.verdict, "FAIL")
        self.assertAlmostEqual(a.allocated_w, 720.0)
        self.assertLess(a.typical_draw_w, C9300_48P_715.poe_available_w,
                        "measured draw fits — which is exactly why this is a trap")
        self.assertTrue(any("over budget" in f for f in a.findings))

    def test_the_allocated_vs_measured_gap_is_called_out(self):
        a = analyse(plan(C9300_48P_715, ("AIR-AP2802I", 12)), TYPES)
        self.assertTrue(any("allocated" in f and "typical" in f for f in a.findings),
                        "the tool must explain why show power inline disagrees")

    def test_a_comfortable_deployment_passes_quietly(self):
        a = analyse(plan(C9300_48P_1100R, ("IP Phone 8841", 36), ("AIR-AP2802I", 4)), TYPES)
        self.assertEqual(a.verdict, "PASS")
        self.assertEqual(a.findings, [])

    def test_a_deployment_that_just_fits_is_flagged_as_tight(self):
        a = analyse(plan(C9300_48P_715, ("IP Phone 8845", 24), ("AIR-AP2802I", 2)), TYPES)
        self.assertEqual(a.verdict, "TIGHT")
        self.assertGreaterEqual(a.utilization, 0.85)
        self.assertLess(a.utilization, 1.0)


class TestHeadroom(unittest.TestCase):

    def test_headroom_is_reported_in_whole_class4_devices(self):
        """'419 W spare' means nothing to someone deciding whether an AP fits.
        '13 more APs' does."""
        a = analyse(plan(C9300_48P_1100R, ("IP Phone 8841", 36),
                         ("AIR-AP2802I", 4), ("Camera-Fixed", 2)), TYPES)
        self.assertEqual(a.spare_class4_ports, int(a.headroom_w // 30))
        self.assertGreater(a.spare_class4_ports, 0)

    def test_an_over_budget_switch_reports_no_spare_capacity(self):
        a = analyse(plan(C9300_48P_715, ("AIR-AP2802I", 24)), TYPES)
        self.assertEqual(a.spare_class4_ports, 0)
        self.assertLess(a.headroom_w, 0)

    def test_port_count_is_checked_as_well_as_wattage(self):
        """A budget that fits on a switch with too few ports still does not fit."""
        a = analyse(plan(C9300_48P_1100R, ("IP Phone 7841", 60)), TYPES)
        self.assertTrue(any("PoE ports" in f for f in a.findings))


class TestClassCompatibility(unittest.TestCase):

    def test_a_bt_device_on_an_at_switch_is_flagged(self):
        """A class-6 AP on an 802.3at port does not fail loudly. It powers up
        degraded — radios disabled or the uplink dropped to 1 Gb — which gets
        reported as a wireless problem and investigated by the wrong people."""
        a = analyse(plan(C9300_48P_1100R, ("C9130AXI", 4)), TYPES)
        self.assertTrue(any("class" in f and "degraded" in f for f in a.findings))

    def test_a_type4_device_needs_a_type4_switch(self):
        a = analyse(plan(C9300_48P_1100R, ("Laptop-Dock", 2)), TYPES)
        self.assertTrue(any("class 8" in f for f in a.findings))

    def test_a_bt_device_on_a_bt_switch_is_fine(self):
        model = MODELS[("C9300-48U", "PWR-C1-1900WAC", 2, "redundant")]
        a = analyse(plan(model, ("C9130AXI", 8)), TYPES)
        self.assertEqual(a.findings, [])


class TestRedundancy(unittest.TestCase):

    def test_single_supply_is_always_called_out(self):
        note = check_redundancy(plan(C9300_48P_715, ("IP Phone 8841", 10)), TYPES, MODELS)
        self.assertIsNotNone(note)
        self.assertIn("single power supply", note)

    def test_redundant_mode_with_a_fitting_load_says_nothing(self):
        note = check_redundancy(plan(C9300_48P_1100R, ("IP Phone 8841", 36)), TYPES, MODELS)
        self.assertIsNone(note)

    def test_combined_mode_hiding_a_shed_on_psu_failure(self):
        """The finding worth having.

        Combined mode gives 1010 W. Load 700 W and it fits comfortably. Lose one
        supply and the budget drops to 437 W — the switch sheds ports. Two power
        supplies made the failure worse than one would have, because the load was
        sized against a budget that depends on both.
        """
        note = check_redundancy(plan(C9300_48P_715C, ("AIR-AP2802I", 23)), TYPES, MODELS)
        self.assertIsNotNone(note)
        self.assertIn("shed", note)

    def test_combined_mode_within_the_single_supply_budget_is_fine(self):
        note = check_redundancy(plan(C9300_48P_715C, ("IP Phone 8841", 20)), TYPES, MODELS)
        self.assertIsNone(note)


class TestShowPowerInlineParsing(unittest.TestCase):

    SAMPLE = """\
Module   Available     Used     Remaining
          (Watts)     (Watts)    (Watts)
------   ---------   --------   ---------
1           1100.0      412.4       687.6

Interface Admin  Oper       Power   Device              Class Max
                            (Watts)
--------- ------ ---------- ------- ------------------- ----- ----
Gi1/0/1   auto   on            6.5  IP Phone 8841       2     30.0
Gi1/0/2   auto   on            6.5  IP Phone 8841       2     30.0
Gi1/0/3   auto   on           15.4  AIR-AP2802I         4     30.0
Gi1/0/4   auto   off           0.0  n/a                 n/a   30.0
Gi1/0/5   auto   on            6.5  IP Phone 8841       2     30.0
"""

    def test_module_summary(self):
        p = parse_show_power_inline(self.SAMPLE)
        self.assertAlmostEqual(p["available_w"], 1100.0)
        self.assertAlmostEqual(p["used_w"], 412.4)
        self.assertAlmostEqual(p["remaining_w"], 687.6)

    def test_per_port_rows(self):
        p = parse_show_power_inline(self.SAMPLE)
        self.assertEqual(len(p["ports"]), 5)
        self.assertEqual(p["ports"]["Gi1/0/3"]["device"], "AIR-AP2802I")
        self.assertAlmostEqual(p["ports"]["Gi1/0/3"]["power_w"], 15.4)
        self.assertEqual(p["ports"]["Gi1/0/4"]["oper"], "off")

    def test_the_mock_fixture_from_project_02_parses(self):
        """This tool consumes what project 02's collector produces. If that
        fixture changes shape, this test is what tells you."""
        fixture = (Path(__file__).resolve().parents[2] / "02-network-automation"
                   / "mock_devices" / "_default" / "show_power_inline.txt")
        self.assertTrue(fixture.exists(), f"missing fixture: {fixture}")
        p = parse_show_power_inline(fixture.read_text())
        self.assertIsNotNone(p["available_w"])
        self.assertGreater(len(p["ports"]), 0)


class TestLiveComparison(unittest.TestCase):

    def test_wrong_power_supply_installed_is_detected(self):
        a = analyse(plan(C9300_48P_715, ("IP Phone 8841", 10)), TYPES)
        live = parse_show_power_inline(TestShowPowerInlineParsing.SAMPLE)
        notes = compare_to_live(a, live)
        self.assertTrue(any("not what the plan says" in n for n in notes),
                        "planned for a 715W supply, switch reports 1100W available")

    def test_undocumented_devices_are_detected(self):
        a = analyse(plan(C9300_48P_1100R, ("IP Phone 8841", 20)), TYPES)
        live = parse_show_power_inline(TestShowPowerInlineParsing.SAMPLE)
        notes = compare_to_live(a, live)
        self.assertTrue(any("planned" in n and "drawing power" in n for n in notes))


class TestReferenceData(unittest.TestCase):
    """A typo in the reference data would be silent and would produce confident
    wrong answers, which is worse than an error."""

    def test_pd_power_is_always_below_pse_allocation(self):
        """Cable loss. The PSE must supply more than the PD receives."""
        for dt in TYPES.values():
            self.assertLess(dt.pd_max_w, dt.pse_allocated_w, dt.name)

    def test_typical_draw_never_exceeds_the_pd_maximum(self):
        for dt in TYPES.values():
            self.assertLessEqual(dt.typical_draw_w, dt.pd_max_w, dt.name)

    def test_class_allocations_match_the_standards(self):
        expected = {1: 4.0, 2: 7.0, 3: 15.4, 4: 30.0, 5: 45.0, 6: 60.0, 7: 75.0, 8: 90.0}
        for dt in TYPES.values():
            self.assertAlmostEqual(dt.pse_allocated_w, expected[dt.poe_class],
                                   msg=f"{dt.name} class {dt.poe_class}")

    def test_redundant_mode_never_offers_more_budget_than_combined(self):
        by_model = {}
        for m in MODELS.values():
            by_model.setdefault((m.model, m.psu_model), {})[m.psu_mode] = m.poe_available_w
        for key, modes in by_model.items():
            if "redundant" in modes and "combined" in modes:
                self.assertLess(modes["redundant"], modes["combined"], key)

    def test_redundant_budget_equals_a_single_supply(self):
        """That is what redundant means: losing one supply changes nothing."""
        by_model = {}
        for m in MODELS.values():
            by_model.setdefault((m.model, m.psu_model), {})[m.psu_mode] = m.poe_available_w
        for key, modes in by_model.items():
            if "redundant" in modes and "single" in modes:
                self.assertEqual(modes["redundant"], modes["single"], key)


if __name__ == "__main__":
    unittest.main()
