import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from experimental_batch import effective_scope, effective_targets, run_batch
from quantity_contract import quantity_decision


class BatchTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root / "out"
        self.output.mkdir()
        self.pdf = self.root / "test.pdf"
        self.pdf.write_bytes(b"synthetic paper")
        self.sha = hashlib.sha256(self.pdf.read_bytes()).hexdigest()
        docs = [{"category": "paper", "source_id": "test", "sha256": self.sha,
                 "path": self.pdf.name, "pages": [{"page": 1}, {"page": 2}]}]
        (self.output / "documents.json").write_text(json.dumps(docs), encoding="utf-8")
        self.targets = {"conductivity": {"conditions": ["temperature", "atmosphere"]}}
        self.manifest = {"scope": {"profile_sha256": "profile", "evidence_rules": {
            "property_catalog": {"targets": self.targets}}}}
        self.record = {"source_sha256": self.sha, "property": "conductivity", "result_kind": "scalar",
                       "value": 1.4, "unit": "S/cm", "sample": "A2O3", "page": 1,
                       "measurement_subject_role": "solid_electrolyte", "evidence_type": "direct_measurement",
                       "role_evidence": {"page": 1, "text": "Table 1"},
                       "measurement_evidence": {"page": 1, "text": "Table 1"},
                       "conditions": {"temperature_C": 650, "atmosphere": "not reported"},
                       "evidence": [{"page": 1, "text": "Table 1"}]}
        self.reading = {"coverage": [{"source_sha256": self.sha, "property": "conductivity", "status": "reported"}],
                        "records": [self.record], "reading_batches": [
                            dict(verify_calls=1, calls=[{"completed": True}]*2, read_seconds=1, verify_seconds=1)]}

    @patch("pdf_semantic_reader.read_paper")
    def test_comparison_audit(self, reader):
        path = self.output / "documents.json"
        docs = json.loads(path.read_text())
        quotes = [f"A12 measured {v} S/cm at 650 °C in air." for v in (21, 22)]
        docs[0]["pages"][0]["text"] = " ".join(quotes)
        path.write_text(json.dumps(docs))
        def candidate(i):
            loc = dict(page=1, text=quotes[i])
            return dict(self.record, sample="A12", value=21+i, evidence=[loc],
                        measurement_evidence=loc, role_evidence=loc,
                        conditions=dict(temperature_C=650, atmosphere="air"))
        def check(*rows):
            reader.return_value = dict(self.reading, records=list(rows))
            payload = self.run_batch(force=True)
            self.assertNotRegex(json.dumps(payload), r'"needs_[a-z]+"')
            for path in (self.output / ".pdf_reading_cache").glob("*.json"):
                self.assertNotIn("requires_verification", path.read_text(encoding="utf-8"))
            for record in payload["records"]:
                self.assertIn(record["comparison_status"], record["check_results"])
            return payload["summary"]
        self.assertEqual(check(candidate(0))["by_comparison_status"], {"auto_verified": 1})
        default = dict(candidate(0), comparison_status="requires_verification", verification_status="machine_candidate")
        self.assertEqual(check(default)["by_comparison_status"], {"auto_verified": 1})
        self.assertEqual(check(dict(default, review_reason="suspect label"))["by_comparison_status"],
                         {"reader_reported_issue": 1})
        missing = candidate(0)
        del missing["conditions"]["atmosphere"]
        self.assertEqual(check(missing)["by_comparison_status"], {"conditions_missing": 1})
        paraphrase = check(dict(missing, result_kind="qualitative", value="porous"))
        self.assertEqual(paraphrase["by_comparison_status"], {"conditions_missing": 1})
        self.assertEqual(paraphrase["by_review_reason"], {"qualitative_grounding": 1})
        self.assertEqual(check(candidate(0), candidate(1))["by_comparison_status"], {"source_conflict": 2})
        for changes, status in [(dict(value=210), "value_unmatched"),
                                (dict(comparison_status="requires_verification"), "reader_requested_review"),
                                (dict(comparability_status="requires_verification"), "reader_requested_review"),
                                (dict(requires_verification=True), "reader_requested_review"),
                                (dict(review_reasons=["unresolved specimen"]), "reader_reported_issue")]:
            result = check(dict(candidate(0), **changes))
            self.assertEqual(result["by_comparison_status"], {status: 1})
            self.assertTrue(result["by_review_reason"])

    def run_batch(self, **options):
        return run_batch(self.root, self.output, self.manifest, **options)

    @patch("pdf_semantic_reader.read_paper")
    def test_merge_restatements_retain_gaps_and_incremental_cache(self, reader):
        self.reading["records"].append(dict(self.record, page=2, evidence=[{"page": 2, "text": "Conclusion"}]))
        reader.return_value = self.reading
        result = self.run_batch()
        self.assertEqual(result["summary"]["record_count"], 1)
        row = result["records"][0]
        self.assertEqual(row["comparison_status"], "source_quote_unmatched")
        self.assertEqual(row["check_results"], ["source_quote_unmatched", "conditions_missing"])
        self.assertEqual(row["missing_conditions"], ["atmosphere"])
        self.assertEqual([e["page"] for e in row["evidence"]], [1, 2])
        self.assertEqual(self.run_batch()["summary"]["sources_reused"], 1)
        self.assertEqual(reader.call_count, 1)
        self.manifest["scope"]["profile_sha256"] = "updated"
        self.run_batch()
        self.assertEqual(reader.call_count, 2)

    @patch("pdf_semantic_reader.read_paper")
    def test_invalid_fresh_read_cannot_return_old_complete_result(self, reader):
        reader.return_value = self.reading
        self.run_batch()
        self.reading["coverage"] = []
        with self.assertRaisesRegex(ValueError, "document/property"):
            self.run_batch(force=True)
        result = json.loads((self.output / "experimental_results.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "failed")
        self.assertFalse(result["records"])

    @patch("pdf_semantic_reader.read_paper")
    def test_corrupt_cache_rereads_but_mutated_source_is_blocked(self, reader):
        reader.return_value = self.reading
        self.run_batch()
        cache = next((self.output / ".pdf_reading_cache").glob("*.json"))
        cache.write_text("{}", encoding="utf-8")
        self.assertEqual(self.run_batch()["summary"]["sources_read"], 1)
        self.pdf.write_bytes(b"source replaced")
        with self.assertRaisesRegex(ValueError, "identity changed"):
            self.run_batch()

    @patch("pdf_semantic_reader.read_paper")
    def test_undefined_sample_and_unit_are_explicitly_pending(self, reader):
        self.record.update(sample="cathode", unit="unresolved")
        self.record["conditions"]["atmosphere"] = "N2"
        reader.return_value = self.reading
        row = self.run_batch()["records"][0]
        self.assertEqual(row["missing_conditions"], ["sample_identity", "unit"])
        self.assertEqual(row["comparison_status"], "source_quote_unmatched")

    @patch("pdf_semantic_reader.read_paper")
    def test_export_separates_role_evidence_and_test_configuration(self, reader):
        rules = self.manifest["scope"]["evidence_rules"]
        rules["experimental_scope"] = {"accepted_subject_roles": ["composite_cathode", "full_cell", "symmetric_cell"]}
        self.record["conditions"]["cell"] = "symmetric_cell"
        self.reading["records"] = [
            dict(self.record, sample="oxygen electrode", measurement_subject_role="composite_cathode",
                 evidence_type="derived_from_measured_data"),
            dict(self.record, sample="device", measurement_subject_role="full_cell"),
            dict(self.record, sample="symmetric pair", measurement_subject_role="symmetric_cell"),
            self.record,
            dict(self.record, sample="electrode", measurement_subject_role="composite_cathode",
                 evidence_type="author_inference"),
            dict(self.record, sample="unknown", measurement_subject_role="unresolved"),
            dict(self.record, sample="no measurement anchor", measurement_subject_role="full_cell",
                 measurement_evidence={"page": 25, "text": "outside original PDF"}),
        ]
        reader.return_value = self.reading
        result = self.run_batch()
        self.assertEqual([r["sample"] for r in result["records"]], ["oxygen electrode", "device", "symmetric pair"])
        self.assertEqual([r["scope_reasons"] for r in result["excluded_scope"]],
                         [["non_target_material_role"], ["author_inference"]])
        self.assertEqual([r["scope_reasons"] for r in result["pending_scope"]],
                         [["measurement_subject_role"], ["measurement_evidence"]])
        self.assertEqual(result["summary"]["by_comparison_status"], {"source_quote_unmatched": 3})
        self.assertEqual(result["coverage"][0]["in_scope_count"], 3)
        self.assertEqual(reader.call_args.kwargs["scope"], rules["experimental_scope"])
        # Configuring a different material system must invalidate old admission decisions.
        rules["experimental_scope"] = {"accepted_subject_roles": ["solid_electrolyte"]}
        result = self.run_batch()
        self.assertEqual([r["sample"] for r in result["records"]], ["A2O3"])
        self.assertEqual(result["summary"]["sources_read"], 1)

    @patch("pdf_semantic_reader.read_paper")
    def test_only_excluded_evidence_and_legacy_reader_without_role(self, reader):
        self.record["evidence_type"] = "simulation"
        # An indirect claim can coexist with an explicit absence of a measurement.
        self.reading["coverage"][0]["status"] = "not_reported"
        reader.return_value = self.reading
        result = self.run_batch()
        self.assertEqual(result["coverage"][0]["scope_finding"], "only_non_target_or_indirect_results")
        self.assertEqual(result["coverage"][0]["status"], "not_reported")
        self.assertFalse(result["records"])
        self.record.pop("measurement_subject_role")
        self.record.pop("evidence_type")
        result = self.run_batch(force=True)
        self.assertEqual(result["coverage"][0]["status"], "unresolved")
        self.assertEqual(result["summary"]["pending_scope_count"], 1)
        self.assertFalse(result["records"])
        self.assertFalse(result["excluded_scope"])

    @patch("pdf_semantic_reader.read_paper")
    def test_direct_candidate_conflicting_with_coverage_is_pending(self, reader):
        self.reading["coverage"][0]["status"] = "figure_only"
        reader.return_value = self.reading
        result = self.run_batch()
        self.assertFalse(result["records"])
        self.assertEqual(result["pending_scope"][0]["scope_reasons"], ["conflicting_source_coverage"])

    def test_legacy_sofc_profile_inherits_current_role_scope(self):
        scope = effective_scope({"extract_reported_full_cell_power": True})
        self.assertIn("composite_cathode", scope["accepted_subject_roles"])
        self.assertNotIn("electrolyte", scope["accepted_subject_roles"])
        self.assertEqual(effective_scope({}), {})

    @patch("pdf_semantic_reader.read_paper")
    def test_sofc_measured_quantities_and_dimension_conflicts(self, reader):
        docs = json.loads((self.output / "documents.json").read_text(encoding="utf-8"))
        docs[0]["pages"][0]["text"] = "The parent phase persisted after annealing in humid Ar."
        (self.output / "documents.json").write_text(json.dumps(docs), encoding="utf-8")
        rules = self.manifest["scope"]["evidence_rules"]
        rules.update(extract_reported_full_cell_power=True)
        rules["property_catalog"]["targets"] = {name: {"conditions": []} for name in ("ASR", "thermal_stability")}
        self.reading["coverage"] = [dict(self.reading["coverage"][0], property=name)
                                    for name in rules["property_catalog"]["targets"]]
        base = dict(self.record, measurement_subject_role="cathode", evidence_type="derived_from_measured_data",
                    quantity_evidence={"page": 2, "text": "Reported quantity and its definition in the figure"})
        def observed(prop, quantity, unit, **kwargs):
            return dict(base, property=prop, measured_quantity=quantity, unit=unit, **kwargs)
        operands = [{"quantity_id": "polarization_resistance", "identity": state, "page": 2,
                     "text": "The aged electrode Rp was 5% above its initial Rp."}
                    for state in ["initial Rp", "Rp after aging"]]
        self.reading["records"] = [
            observed("ASR", "polarization_resistance", "mΩ·cm²"),
            observed("ASR", "localized_resistance", "ohm m^2", conditions={"component": "high-frequency branch"}),
            observed("ASR", "resistance_change_fraction", "%", conditions={"basis": "relative change during aging"},
                     quantity_relation={"operation": "fractional_change", "operands": operands}),
            observed("ASR", "resistance_ratio", "dimensionless",
                     quantity_relation={"operation": "ratio", "operands": operands}),
            observed("ASR", "other", "kJ mol⁻¹"),
            observed("ASR", "polarization_resistance", "eV"),
            observed("ASR", "localized_resistance", "dimensionless"),
            observed("ASR", "resistance_ratio", "dimensionless", conditions={"quantity": "oxygen pressure exponent"},
                     quantity_relation={"operation": "ratio", "operands": operands}),
            dict(observed("ASR", "resistance_change_fraction", "1"),
                 quantity_evidence={"page": 2, "text": "Fitted scaling exponent for the coefficient."}),
            dict(observed("ASR", "resistance_ratio", "1", quantity_relation={"operation": "ratio", "operands": operands}),
                 quantity_evidence={"page": 2, "text": "The log-log fit yields a reaction order."}),
            observed("ASR", "resistance_ratio", "dimensionless",
                     quantity_relation={"operation": "ratio", "operands": [operands[0], operands[0]]}),
            observed("ASR", "unresolved", "Ω·cm²"),
            observed("ASR", "polarization_resistance", None),
            dict(observed("thermal_stability", "stability_observation", None, result_kind="qualitative",
                          value="The parent phase persisted after annealing.", conditions={"gas": "humid Ar"}),
                 measurement_evidence={"page": 1, "text": "The parent phase persisted after annealing"}),
            observed("thermal_stability", "stability_observation", "Å"),
            observed("thermal_stability", "transition_temperature", "nm"),
        ]
        reader.return_value = self.reading
        result = self.run_batch()
        self.assertEqual([r["measured_quantity"] for r in result["records"]], [
            "polarization_resistance", "localized_resistance", "resistance_change_fraction", "resistance_ratio",
            "stability_observation"])
        self.assertEqual(result["records"][-1]["conditions"]["gas"], "humid Ar")
        self.assertEqual([r["scope_reasons"][0] for r in result["excluded_scope"]], [
            "non_target_measurand", "incompatible_quantity_dimension", "incompatible_quantity_dimension",
            "non_target_measurand", "non_target_measurand", "non_target_quantitative_result",
            "incompatible_quantity_dimension"])
        self.assertEqual([r["scope_reasons"][0] for r in result["pending_scope"]], [
            "conflicting_quantity_evidence", "quantity_relation", "measured_quantity", "unresolved_quantity_unit"])
        for bucket in ("records", "excluded_scope", "pending_scope"):
            self.assertTrue(all(r["quantity_evidence"] in r["evidence"] for r in result[bucket]))
        self.assertEqual(result["coverage"][0]["in_scope_count"], 4)

    def test_custom_quantity_contract_and_unknown_projects(self):
        # A different domain can choose its own measured quantity, native unit and evidence type.
        contract = {"quantity_ids": ["gas_permeability"], "numeric_dimensions": {"gas_permeability": ["unit:Barrer"]},
                    "evidence_types": ["derived_from_measured_data"]}
        targets = {"permeation": {"conditions": [], "measurement_contract": contract}}
        self.assertEqual(effective_targets({"property_catalog": {"targets": targets}}), targets)
        self.assertIs(effective_targets(self.manifest["scope"]["evidence_rules"]), self.targets)
        row = dict(self.record, measured_quantity="gas_permeability", unit="Barrer",
                   quantity_evidence={"text": "Pressure-dependent permeability", "page": 1})
        self.assertEqual(quantity_decision(row, contract, {1})[1], ["non_target_evidence_type"])
        row["evidence_type"] = "derived_from_measured_data"
        self.assertEqual(quantity_decision(row, contract, {1}), ("records", []))
        self.assertEqual(quantity_decision(row, contract, {2})[0], "pending_scope")
        row["unit"] = "unrecognized_unit"
        self.assertEqual(quantity_decision(row, contract, {1}), ("pending_scope", ["unresolved_quantity_unit"]))
        bad = dict(contract, numeric_dimensions={"gas_permeability": ["fictional_dimension"]})
        with self.assertRaisesRegex(ValueError, "dimension"):
            effective_targets({"property_catalog": {"targets": {"permeation": {"measurement_contract": bad}}}})
