import json
from pathlib import Path
import unittest

from quantity_contract import quantity_decision


class ThermalExposureTests(unittest.TestCase):
    def setUp(self):
        profile = Path(__file__).resolve().parents[1] / "examples/sofc/config/research-corpus.json"
        targets = json.loads(profile.read_text(encoding="utf-8"))["evidence_rules"]["property_catalog"]["targets"]
        self.contract = targets["thermal_stability"]["measurement_contract"]

    def observation(self, text, **fields):
        row = dict(measured_quantity="stability_observation", result_kind="qualitative", unit=None,
                   value=text, conditions={}, page=2, evidence_type="direct_observation",
                   measurement_evidence={"page": 2, "text": text}, quantity_evidence={"page": 2, "text": text})
        row.update(fields)
        return row

    def test_post_test_snapshot_with_fabrication_history_keeps_observation_and_inference(self):
        quote = "The cross-section contained no cracks"
        page = quote + ", suggesting that thermal expansion of the two materials was similar."
        row = self.observation(quote, value="No visible cracks after electrochemical testing.",
                               conditions={"method": "cross-sectional microscopy after impedance spectroscopy",
                                           "temperature_interval_C": [400, 750],
                                           "assembly_firing_duration_h": 4, "assembly_firing_temperature_C": 900},
                               evidence=[{"page": 1, "text": "The printed assembly was fired."}])
        physical = {1: "The electrode was held at 900 °C for 4 h during assembly firing.", 2: page}
        result = quantity_decision(row, self.contract, {1, 2}, source_pages=physical)
        self.assertEqual(result, ("pending_scope", ["thermal_exposure_not_established"]))
        audit = row["thermal_exposure_review"]
        self.assertEqual(audit["observation_evidence"]["text"], quote)
        self.assertEqual(audit["source_sentence"]["text"], page)
        self.assertEqual(audit["author_interpretation"]["evidence_type"], "author_inference")
        custom = {k: v for k, v in self.contract.items() if k != "required_exposure"}
        self.assertEqual(quantity_decision(row, custom, {1, 2}, source_pages=physical), ("records", []))

    def test_intervention_and_outcome_can_be_qualitative_or_quantitative(self):
        for text, quantity, kind, value, unit in [
            ("The coating remained intact after twenty thermal cycles.", "stability_observation",
             "qualitative", "Coating remained intact after thermal cycling", None),
            ("Resistance increased during isothermal aging at 650 °C for 18 h.", "performance_change_fraction",
             "scalar", 9, "%"),
            ("Variable-temperature XRD detected a phase transition on heating at 650 °C.", "transition_temperature",
             "scalar", 650, "°C"),
            ("The rocksalt phase persisted on cooling.", "stability_observation",
             "qualitative", "The rocksalt phase persisted on cooling.", None),
        ]:
            with self.subTest(text=text):
                row = self.observation(text, measured_quantity=quantity, result_kind=kind, value=value, unit=unit)
                self.assertEqual(quantity_decision(row, self.contract, {2}, source_pages={2: text}), ("records", []))

    def test_unsubstantiated_exposure_description_cannot_validate_a_snapshot(self):
        row = self.observation("The film remained intact after thermal cycling.")
        source = {2: "SEM showed an intact film after optical testing. No thermal cycling was performed."}
        self.assertEqual(quantity_decision(row, self.contract, {2}, source_pages=source)[0], "pending_scope")

    def test_same_page_different_composition_cannot_supply_an_exposure(self):
        after_eis = "SEM of the La0.2Sr0.8CoO3 film showed an intact interface after impedance testing."
        page = ("La0.8Sr0.2CoO3 was held at 650 °C for 10 h and showed a crack-free coating. " + after_eis)
        for locator in [after_eis, "Post-test SEM shows continuous contact of the target film."]:
            row = self.observation(locator, value="The interface retained its morphology after the thermal hold.",
                                   sample="La0.2Sr0.8CoO3", conditions={"temperature_C": 650, "duration_h": 10,
                                                                        "method": "SEM following impedance testing"})
            self.assertEqual(quantity_decision(row, self.contract, {2}, source_pages={2: page})[0], "pending_scope")
