#!/usr/bin/env python3
"""Tests for the loss budget calculator.

    python3 -m unittest discover -s tools -q

Every arithmetic assertion here is worked by hand in the test name or comment, so
a failure tells you which reference value moved rather than just that a number
changed.
"""

import unittest

from loss_budget import (
    APPLICATIONS,
    Link,
    TIA_MAX_ATTENUATION,
    TYPICAL_ATTENUATION,
    compute,
    what_fits,
)


class TestDesignBudget(unittest.TestCase):

    def test_worked_example_from_the_docs(self):
        # 0.212 km x 1.0 + 2 x 0.75 + 2 x 0.30 = 0.212 + 1.5 + 0.6 = 2.312
        r = compute(Link("idf2", 212, "OS2", 1310, connectors=2, splices=2))
        self.assertAlmostEqual(r.design_budget_db, 2.312, places=3)

    def test_expected_uses_typical_values(self):
        # 0.212 x 0.35 + 2 x 0.25 + 2 x 0.08 = 0.0742 + 0.5 + 0.16 = 0.7342
        r = compute(Link("idf2", 212, "OS2", 1310, connectors=2, splices=2))
        self.assertAlmostEqual(r.expected_db, 0.734, places=3)

    def test_connectors_are_mated_pairs_not_ends(self):
        """The most common arithmetic error in fiber work.

        Two panels, one patch cord at each end = 2 mated pairs. Counting 4
        connector ends inflates the budget by 1.5 dB, which is enough to reject
        a perfectly good design.
        """
        two_pairs = compute(Link("a", 100, "OS2", 1310, connectors=2, splices=0))
        four_ends = compute(Link("b", 100, "OS2", 1310, connectors=4, splices=0))
        self.assertAlmostEqual(four_ends.design_budget_db - two_pairs.design_budget_db,
                               1.5, places=3)

    def test_zero_length_link_is_just_the_connectors(self):
        r = compute(Link("patch", 0, "OS2", 1310, connectors=1, splices=0))
        self.assertAlmostEqual(r.design_budget_db, 0.75, places=3)

    def test_outside_plant_has_a_lower_attenuation_allowance(self):
        inside = compute(Link("a", 10000, "OS2", 1310, connectors=0, splices=0))
        outside = compute(Link("b", 10000, "OS2-OSP", 1310, connectors=0, splices=0))
        self.assertAlmostEqual(inside.design_budget_db, 10.0, places=3)
        self.assertAlmostEqual(outside.design_budget_db, 5.0, places=3)


class TestVerdict(unittest.TestCase):

    def test_measurement_under_the_limit_passes(self):
        r = compute(Link("a", 212, "OS2", 1310, 2, 2,
                         application="1000BASE-LX", measured_db=0.74))
        self.assertEqual(r.verdict, "PASS")
        self.assertAlmostEqual(r.margin_db, 3.76, places=2)

    def test_measurement_over_the_limit_fails(self):
        r = compute(Link("a", 212, "OS2", 1310, 2, 2,
                         application="1000BASE-LX", measured_db=5.0))
        self.assertEqual(r.verdict, "FAIL")
        self.assertLess(r.margin_db, 0)

    def test_thin_margin_passes_but_is_flagged(self):
        r = compute(Link("a", 212, "OS2", 1310, 2, 2,
                         application="1000BASE-LX", measured_db=4.3))
        self.assertEqual(r.verdict, "PASS")
        self.assertTrue(any("margin" in n for n in r.notes),
                        "a link passing by 0.2 dB should say so")

    def test_measurement_above_design_budget_is_flagged_even_when_passing(self):
        """The case the tool exists for.

        3.0 dB passes 1000BASE-LX (4.5 dB) with margin to spare, and is still
        well over what 212 m of OS2 with 2 pairs and 2 splices can account for.
        Something is wrong; the light getting through does not make it right.
        """
        r = compute(Link("a", 212, "OS2", 1310, 2, 2,
                         application="1000BASE-LX", measured_db=3.0))
        self.assertEqual(r.verdict, "PASS")
        self.assertTrue(any("design budget" in n for n in r.notes))

    def test_contamination_hint_for_a_moderately_high_reading(self):
        r = compute(Link("a", 212, "OS2", 1310, 2, 2,
                         application="1000BASE-LX", measured_db=1.9))
        self.assertTrue(any("contamination" in n for n in r.notes))

    def test_no_measurement_means_no_verdict(self):
        r = compute(Link("a", 212, "OS2", 1310, 2, 2, application="1000BASE-LX"))
        self.assertEqual(r.verdict, "unknown")
        self.assertIsNone(r.margin_db)


class TestApplicationLimits(unittest.TestCase):

    def test_length_beyond_reach_is_flagged(self):
        r = compute(Link("long", 800, "OM4", 850, 2, 0, application="10GBASE-SR"))
        self.assertTrue(any("reach" in n for n in r.notes))

    def test_design_budget_exceeding_the_application_limit_is_flagged(self):
        """40GBASE-SR4 allows 1.5 dB. Three mated pairs at TIA worst case is
        2.25 dB before a metre of fiber — a plant that carried gigabit for a
        decade can fail the day it is asked to carry 40G."""
        r = compute(Link("mpo", 100, "OM4", 850, connectors=3, splices=0,
                         application="40GBASE-SR4"))
        self.assertTrue(any("exceeds" in n for n in r.notes))

    def test_unknown_application_fiber_combination_raises(self):
        with self.assertRaises(ValueError):
            compute(Link("a", 100, "OM4", 850, 2, 0, application="10GBASE-LR"))

    def test_unknown_wavelength_raises_with_a_useful_message(self):
        with self.assertRaises(ValueError) as ctx:
            compute(Link("a", 100, "OS2", 1625, 2, 0))
        self.assertIn("1625", str(ctx.exception))


class TestWhatFits(unittest.TestCase):

    def test_short_os2_link_supports_every_single_mode_application(self):
        fits = what_fits(Link("a", 212, "OS2", 1310, 2, 2))
        self.assertTrue(all(ok for _, _, ok, _ in fits))
        self.assertTrue(all(f in {a for a, _ in APPLICATIONS} for f, _, _, _ in fits))

    def test_a_plant_with_too_many_connectors_rules_out_parallel_optics(self):
        fits = dict((app, ok) for app, _, ok, _ in what_fits(
            Link("a", 100, "OM4", 850, connectors=3, splices=0)))
        self.assertFalse(fits["40GBASE-SR4"])
        self.assertTrue(fits["1000BASE-SX"])


class TestReferenceData(unittest.TestCase):
    """Guards against a typo in the reference tables, which would be invisible."""

    def test_typical_attenuation_is_never_worse_than_the_tia_maximum(self):
        for key, typical in TYPICAL_ATTENUATION.items():
            self.assertLessEqual(typical, TIA_MAX_ATTENUATION[key], f"{key}")

    def test_every_typical_has_a_maximum(self):
        self.assertEqual(set(TYPICAL_ATTENUATION), set(TIA_MAX_ATTENUATION))

    def test_faster_applications_are_less_tolerant(self):
        self.assertLess(APPLICATIONS[("40GBASE-SR4", "OM4")][0],
                        APPLICATIONS[("10GBASE-SR", "OM4")][0])
        self.assertLess(APPLICATIONS[("25GBASE-SR", "OM4")][0],
                        APPLICATIONS[("10GBASE-SR", "OM4")][0])


if __name__ == "__main__":
    unittest.main()
