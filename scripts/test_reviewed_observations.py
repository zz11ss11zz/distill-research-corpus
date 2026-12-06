"""Regression cases for cross-page bindings, swapped samples and explicit aliases."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from measurement_evidence import build_measurements
from property_candidates import build_property_candidates


class ReviewedObservationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.catalog = {"fields": {"temperature": "K", "coefficient": "ppm/K"},
                        "material": "S[12]", "targets": {"expansion": {
                            "match": "expansion", "conditions": ["temperature"], "result": "coefficient"}}}
        self.rules = {"measurement_reviews": "reviews.json", "property_catalog": self.catalog}
        quote = "S1 and S2 are shown in Table 3."
        self.facts = [{"fact_id": "f", "source_id": "paper", "page": 2, "evidence_text": quote,
                       "verification_status": "source_located_not_human_verified"}]
        self.docs = [{"source_id": "paper", "path": "paper.txt", "pages": [
            {"page": 1, "text": "Conditions for S1"}, {"page": 2, "text": quote}]}]
        anchor = {"source_id": "paper", "page": 2, "locator": "Table 3, row S1"}
        self.row = {"measurement_id": "a", "observation_id": "table3-row1", "fact_id": "f",
                    "property": "expansion", "steps": [{"kind": "reported", "step_id": "v",
                    "value": "19.6", "unit": "ppm/K", "anchor": anchor,"sample_id": "S1"}],
                    "pairing": {"status": "paired", "sample_id": "S1", "sample": "Co-rich S1",
                        "basis": "Table row label", "anchor": anchor, "conditions": [{
                            "field": "temperature", "value": "100–800 °C", "sample_id": "S1",
                            "anchor": {"source_id": "paper", "page": 1, "locator": "S1 dilatometry protocol"}}]}}

    def build(self, *rows):
        (self.root/"reviews.json").write_text(json.dumps({"schema_version": 1,"measurements": rows}), encoding="utf-8")
        self.index = build_measurements(self.root,self.rules,self.facts,self.docs,set())
        return self.index["measurements"]

    def test_cross_page_link_and_alias_without_regex_hit(self):
        alias = copy.deepcopy(self.row)
        alias.update(measurement_id="b")
        alias["pairing"]["sample"] = "sample one"
        repeat = dict(self.row, measurement_id="replicate", observation_id="replicate2")
        rows = self.build(alias,self.row,repeat)
        links = build_property_candidates(self.facts,self.docs,self.catalog,rows)["records"][0]["measurement_links"]
        self.assertEqual([r["canonical_measurement_id"] for r in links], ["a","a","replicate"])
        self.assertEqual(self.index["unique_measurement_ids"], ["a","replicate"])
        self.assertEqual(links[0]["pairing"]["conditions"][0]["anchor"]["page"], 1)
        self.assertEqual(links[0]["missing_reviewed_conditions"], [])

    def test_wrong_curve_or_gas_protocol_is_rejected(self):
        for obj in (self.row["steps"][0], self.row["pairing"]["conditions"][0]):
            obj["sample_id"] = "S2"
            with self.assertRaisesRegex(ValueError, "different sample"):
                self.build(self.row)
            obj["sample_id"] = "S1"
        other = copy.deepcopy(self.row)
        other["measurement_id"] = "z"
        other["steps"][0]["value"] = "16.5"
        with self.assertRaisesRegex(ValueError, "Conflicting assignments"):
            self.build(self.row,other)

    def test_supplement_needs_explicit_link_to_this_experiment(self):
        self.docs.append({"source_id": "si", "pages": [{"page": 1, "text": "S1 gas conditions"}]})
        self.row["pairing"]["conditions"][0]["anchor"]["source_id"] = "si"
        with self.assertRaisesRegex(ValueError, "reviewed source relationship"):
            self.build(self.row)
        self.row["related_sources"] = [{"source_id": "si", "role": "supplement",
                                       "basis": "The supplement identifies the parent paper and sample S1."}]
        self.assertEqual(self.build(self.row)[0]["measurement_id"], "a")
