#!/usr/bin/env python3
"""Tests for the triage engine.

    python3 -m unittest discover -s tests -q

A triage tool's tests are not really about the code. They are the policy's
regression suite: they pin down the decisions the team has agreed on, so that
tuning a regex to fix one ticket cannot silently change how a different class of
ticket is handled. That is the failure mode of every keyword-based triage system
that has ever been abandoned.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from triage import (  # noqa: E402
    PRIORITY_ORDER,
    Ticket,
    load_rules,
    load_tickets,
    triage,
)

RULES = load_rules(ROOT / "rules" / "triage.yaml")
SAMPLES = load_tickets(ROOT / "samples" / "tickets.json")
BY_ID = {t.id: t for t in SAMPLES}


def decide(**kwargs):
    kwargs.setdefault("id", "T-1")
    kwargs.setdefault("summary", "")
    return triage(Ticket(**kwargs), RULES)


class TestPriorityMatrix(unittest.TestCase):

    def test_site_wide_outage_is_p1(self):
        d = decide(summary="Building-wide outage, nobody can reach anything")
        self.assertEqual(d.priority, "P1")
        self.assertEqual(d.impact, "site")

    def test_one_user_completely_down_is_p3_not_p2(self):
        """Deliberate. One person down is real and is not a site emergency.
        Saying so out loud is what stops P2 from meaning nothing."""
        d = decide(summary="My port is dead, I cannot work")
        self.assertEqual(d.impact, "individual")
        self.assertEqual(d.priority, "P3")

    def test_low_urgency_at_site_scope_is_still_p3(self):
        """The 'I noticed one uplink LED is off' ticket. Cheapest outage you
        will ever prevent, and the easiest one to leave in the backlog."""
        d = decide(summary="Minor note: one of the MDF uplink LEDs looks off, no rush")
        self.assertEqual(d.impact, "site")
        self.assertEqual(d.priority, "P3")

    def test_group_scope_with_critical_urgency_is_p2(self):
        d = decide(summary="Several users in the lab are completely offline")
        self.assertEqual(d.impact, "group")
        self.assertEqual(d.priority, "P2")

    def test_every_matrix_cell_yields_a_valid_priority(self):
        for impact, row in RULES["priority_matrix"].items():
            for urgency, priority in row.items():
                self.assertIn(priority, PRIORITY_ORDER, f"{impact}/{urgency}")


class TestCategoryOrdering(unittest.TestCase):
    """Category order is load-bearing. These pin it down."""

    def test_a_patching_request_that_mentions_phones_is_not_a_voice_fault(self):
        d = triage(BY_ID["TKT-1005"], RULES)
        self.assertEqual(d.category, "move_add_change")
        self.assertEqual(d.queue, "field-services")

    def test_an_ap_that_will_not_power_up_is_a_power_ticket(self):
        """Sending this to the wireless queue costs a day, because the wireless
        team looks at RF and the problem is watts."""
        d = triage(BY_ID["TKT-1010"], RULES)
        self.assertEqual(d.category, "power")

    def test_a_phone_with_no_dial_tone_is_still_a_voice_ticket(self):
        d = triage(BY_ID["TKT-1009"], RULES)
        self.assertEqual(d.category, "voice")

    def test_a_circuit_id_makes_it_a_circuit_ticket(self):
        d = triage(BY_ID["TKT-1008"], RULES)
        self.assertEqual(d.category, "circuit")
        self.assertEqual(d.extracted.get("circuit_id"), "CX-884213")


class TestMonitoringAlerts(unittest.TestCase):

    def test_a_critical_alert_becomes_p1(self):
        d = triage(BY_ID["TKT-1003"], RULES)
        self.assertEqual(d.priority, "P1")
        self.assertEqual(d.queue, "network-oncall")
        self.assertTrue(any("monitoring-critical" in r for r in d.reasoning))

    def test_a_warning_alert_does_not_page(self):
        """Warning-severity alerts are daytime work by definition. Letting them
        page is how a team learns to filter the whole channel to trash."""
        d = triage(BY_ID["TKT-1004"], RULES)
        self.assertEqual(d.priority, "P3")

    def test_alert_names_drive_the_category(self):
        """The alert name is already standardised and is a much better signal
        than the prose around it."""
        self.assertEqual(triage(BY_ID["TKT-1003"], RULES).category, "outage")
        self.assertEqual(triage(BY_ID["TKT-1004"], RULES).category, "performance")
        self.assertEqual(triage(BY_ID["TKT-1015"], RULES).category, "power")


class TestOverrides(unittest.TestCase):

    def test_safety_beats_everything_and_keeps_its_queue(self):
        """A burning smell is not a network ticket. It goes to the people who
        can turn the power off, and the blanket 'all P1s to on-call' rule must
        not take it back."""
        d = triage(BY_ID["TKT-1007"], RULES)
        self.assertEqual(d.priority, "P1")
        self.assertEqual(d.queue, "facilities")
        self.assertIn("safety", d.tags)

    def test_vip_reporter_raises_the_floor(self):
        d = triage(BY_ID["TKT-1009"], RULES)
        self.assertEqual(d.priority, "P2")
        self.assertTrue(any("vip-escalation" in r for r in d.reasoning))

    def test_vip_rule_never_lowers_a_priority(self):
        """A floor is a floor. A VIP with a paper-cut does not get demoted from
        P1 by the same rule that promotes them from P3."""
        d = decide(summary="Building-wide outage", reporter="cio@plu.example")
        self.assertEqual(d.priority, "P1")

    def test_recurring_tickets_are_raised_and_tagged(self):
        """Three tickets for the same port in a month is one unresolved problem
        closed three times, not three incidents."""
        d = triage(BY_ID["TKT-1011"], RULES)
        self.assertEqual(d.priority, "P2")
        self.assertIn("needs-root-cause", d.tags)

    def test_new_deployment_routes_to_the_deployment_queue(self):
        d = triage(BY_ID["TKT-1013"], RULES)
        self.assertEqual(d.queue, "deployment")
        self.assertIn("verify-compliance", d.tags)

    def test_every_override_states_a_reason(self):
        """An override with no stated reason is somebody's preference, and it
        will be argued about forever."""
        for rule in RULES["overrides"]:
            self.assertTrue(rule.get("reason", "").strip(),
                            f"override {rule['name']} has no reason")


class TestHumanJudgement(unittest.TestCase):

    def test_a_human_set_priority_is_never_lowered(self):
        """The single most important behaviour here. Automation that quietly
        de-prioritises a person's judgement gets switched off, deservedly."""
        d = decide(summary="My port is dead", priority="P1")
        self.assertEqual(d.priority, "P1")
        self.assertTrue(any("never lowers" in r for r in d.reasoning))

    def test_a_human_set_priority_can_be_raised(self):
        d = decide(summary="Building-wide outage, everyone is down", priority="P4")
        self.assertEqual(d.priority, "P1")
        self.assertTrue(any("raised from the human-set" in r for r in d.reasoning))


class TestExtraction(unittest.TestCase):
    """These only work because of project 04's labeling standard. A ticket that
    quotes an outlet ID routes itself; one that says 'my office' cannot."""

    def test_outlet_id_and_room_are_pulled_out_of_prose(self):
        d = triage(BY_ID["TKT-1001"], RULES)
        self.assertEqual(d.extracted["outlet_id"], "IDF2-PP02-14")
        self.assertEqual(d.extracted["room"], "2140")
        self.assertEqual(d.extracted["space"], "IDF2")

    def test_device_and_interface_are_pulled_from_an_alert(self):
        d = triage(BY_ID["TKT-1004"], RULES)
        self.assertEqual(d.extracted["device"], "plu-idf1-sw01")
        self.assertEqual(d.extracted["interface"], "GigabitEthernet1/0/47")

    def test_nothing_is_invented_when_there_is_nothing_to_extract(self):
        d = decide(summary="The internet is broken in my office")
        self.assertNotIn("outlet_id", d.extracted)
        self.assertNotIn("device", d.extracted)


class TestExplainability(unittest.TestCase):

    def test_every_decision_explains_its_priority(self):
        for ticket in SAMPLES:
            d = triage(ticket, RULES)
            self.assertTrue(any("priority=" in r or "priority" in r for r in d.reasoning),
                            f"{ticket.id} has no priority reasoning")

    def test_every_decision_names_its_category_and_queue(self):
        for ticket in SAMPLES:
            d = triage(ticket, RULES)
            self.assertTrue(any(r.startswith("category=") for r in d.reasoning), ticket.id)
            self.assertTrue(any("queue" in r for r in d.reasoning), ticket.id)


class TestSLA(unittest.TestCase):

    def test_response_target_tightens_with_priority(self):
        mins = [RULES["sla"][p]["response_minutes"] for p in PRIORITY_ORDER]
        self.assertEqual(mins, sorted(mins), "a P2 must not be answered later than a P3")

    def test_p1_and_p2_are_not_business_hours_only(self):
        self.assertFalse(RULES["sla"]["P1"]["business_hours_only"])
        self.assertFalse(RULES["sla"]["P2"]["business_hours_only"])

    def test_due_times_are_computed_from_the_created_timestamp(self):
        d = triage(BY_ID["TKT-1003"], RULES)
        self.assertIn("response_due", d.sla)
        self.assertTrue(d.sla["response_due"] > BY_ID["TKT-1003"].created)


class TestPolicyIntegrity(unittest.TestCase):
    """Guards against a policy edit that is syntactically fine and wrong."""

    def test_every_category_has_a_queue(self):
        for cat in RULES["categories"]:
            self.assertIn(cat["name"], RULES["queues"],
                          f"category {cat['name']} has no queue and would fall "
                          f"through to the service desk silently")

    def test_every_matrix_row_covers_every_urgency_level(self):
        urgencies = {u["level"] for u in RULES["urgency"]}
        for impact, row in RULES["priority_matrix"].items():
            self.assertEqual(set(row), urgencies, f"matrix row {impact} is incomplete")

    def test_every_impact_level_has_a_matrix_row(self):
        impacts = {i["level"] for i in RULES["impact"]}
        self.assertEqual(set(RULES["priority_matrix"]), impacts)

    def test_exactly_one_default_per_axis(self):
        for axis in ("impact", "urgency"):
            defaults = [s for s in RULES[axis] if s.get("default")]
            self.assertEqual(len(defaults), 1,
                             f"{axis} must have exactly one default level")

    def test_the_last_category_matches_everything(self):
        self.assertTrue(RULES["categories"][-1]["match"].get("always"),
                        "a ticket that matches no category must still be routed")

    def test_every_pattern_compiles(self):
        import re
        for section in ("categories", "impact", "urgency"):
            for rule in RULES[section]:
                for pattern in (rule.get("match") or {}).get("any", []):
                    re.compile(pattern)
        for rule in RULES.get("extract", []):
            re.compile(rule["pattern"])


class TestSampleCorpusIsStable(unittest.TestCase):
    """A golden set. Tuning a regex to fix one ticket must not silently change
    the handling of a different class — which is exactly how keyword triage
    systems drift until nobody trusts them."""

    EXPECTED = {
        "TKT-1001": ("P3", "connectivity", "field-services"),
        "TKT-1002": ("P1", "connectivity", "network-oncall"),
        "TKT-1003": ("P1", "outage", "network-oncall"),
        "TKT-1004": ("P3", "performance", "network-engineering"),
        "TKT-1005": ("P4", "move_add_change", "field-services"),
        "TKT-1006": ("P3", "wireless", "wireless"),
        "TKT-1007": ("P1", "default", "facilities"),
        "TKT-1008": ("P1", "circuit", "network-oncall"),
        "TKT-1009": ("P2", "voice", "voice"),
        "TKT-1010": ("P4", "power", "field-services"),
        "TKT-1011": ("P2", "performance", "network-engineering"),
        "TKT-1012": ("P4", "documentation", "network-engineering"),
        "TKT-1013": ("P3", "move_add_change", "deployment"),
        "TKT-1014": ("P4", "access_request", "service-desk"),
        "TKT-1015": ("P3", "power", "field-services"),
    }

    def test_every_sample_ticket_lands_where_expected(self):
        for ticket in SAMPLES:
            with self.subTest(ticket=ticket.id):
                d = triage(ticket, RULES)
                self.assertEqual(
                    (d.priority, d.category, d.queue),
                    self.EXPECTED[ticket.id],
                    f"{ticket.id}: {d.summary}\n  reasoning:\n    "
                    + "\n    ".join(d.reasoning))

    def test_the_corpus_covers_every_priority(self):
        got = {triage(t, RULES).priority for t in SAMPLES}
        self.assertEqual(got, set(PRIORITY_ORDER),
                         "a corpus that never produces a P1 cannot test P1 handling")


if __name__ == "__main__":
    unittest.main()
