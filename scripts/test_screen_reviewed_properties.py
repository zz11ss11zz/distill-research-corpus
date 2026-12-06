import unittest

from screen_reviewed_properties import evaluate


class ScreeningTests(unittest.TestCase):
    def setUp(self):
        self.test = {"property": "rp", "unit": "ohm", "limit": {"max": 0.15},
                     "conditions": {"temperature": {"min": 650, "max": 650}}}
        self.rules = [{"id": 1, "group": "hard", "tests": [self.test]},
                      {"id": 7, "group": "bonus", "tests": [dict(self.test, property="other")]}]
        self.row = {"evidence_id": "r", "property": "rp", "unit": "ohm", "value": 0.15,
                    "conditions": {"temperature": 650}, "pending": []}

    def test_four_states_and_conflict(self):
        for updates, expected in [({}, "meets"), ({"value": 0.151}, "does_not_meet"),
                                  ({"conditions": {"temperature": 600}}, "condition_mismatch"),
                                  ({"conditions": {}}, "insufficient_evidence"),
                                  ({"pending": ["normalization"]}, "insufficient_evidence")]:
            result = evaluate([dict(self.row, **updates)], self.rules)
            self.assertEqual(result["counts"]["hard"], {expected: 1})
            self.assertEqual(result["counts"]["bonus"], {"insufficient_evidence": 1})
        conflict = evaluate([self.row, dict(self.row, value=0.16)], self.rules)["criteria"][0]
        self.assertTrue(conflict["parts"][0]["conflicting_results"])
        self.assertEqual(conflict["status"], "insufficient_evidence")

    def test_compound_strict_boundary_and_precision(self):
        self.rules[0]["tests"].append(dict(self.test, property="theory", unit="boolean", limit={"one_of": [True]}))
        self.assertEqual(evaluate([self.row], self.rules)["criteria"][0]["status"], "insufficient_evidence")
        theory = dict(self.row, property="theory", unit="boolean", value=True)
        self.test["limit"] = {"lt": 0.15}
        self.assertEqual(evaluate([self.row, theory], self.rules)["criteria"][0]["status"], "does_not_meet")
        plot = dict(self.row, acquisition="digitized_from_figure", value=0.14)
        self.assertEqual(evaluate([plot, theory], self.rules)["criteria"][0]["status"], "insufficient_evidence")
