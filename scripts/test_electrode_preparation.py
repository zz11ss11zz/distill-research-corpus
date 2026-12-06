import unittest

from electrode_preparation import electrode_preparations, apply_preparations


class ElectrodePreparationTests(unittest.TestCase):
    def preparation(self, text):
        return electrode_preparations([{"page":2,"text":text}])

    def row(self, sample="AB1 cathode", kind="symmetric_cell", link=None, **conditions):
        return dict(sample=sample, property="ASR", page=6,
                    measurement_subject_role=kind, role_evidence={"page":4,"text":sample},
                    measurement_evidence={"page":2,"text":"EIS methods."},
                    evidence=[{"page":6,"text":"Table 3 measured resistances for "+sample}],
                    conditions=conditions, electrode_preparation_links=[link] if link else [])

    def test_layer_firing_excludes_powder_pellet_and_cross_device_gas(self):
        prep = self.preparation("AB1 powder was calcined at 700 °C for 5 h. "
            "Electrolyte pellets were sintered at 1350 °C for 7 h. "
            "AB1 ink was printed on both sides, then fired at 880 °C for 90 min in air. "
            "In a full cell, AB1 slurry was applied on the electrolyte and fired at 880 °C for 3 h.")
        self.assertEqual(len(prep),2)
        rows = [self.row(), self.row(kind="full_cell",link=prep[1]["candidate_id"],
                                    fabrication={"cathode_firing_atmosphere":"air",
                                                 "electrode_sintering_temperature_C":1350}),
                self.row(sample="XY2 cathode",link=prep[0]["candidate_id"],electrode_firing_temperature_C=880),
                self.row(kind="cathode",sample="AB1 dense bar",link=prep[0]["candidate_id"]),
                self.row(sample="XY2 cathode",fabrication={"temperature_C":1350,"atmosphere":"air"})]
        apply_preparations({"records":rows},prep,6)
        self.assertEqual(rows[0]["conditions"]["electrode_firing_duration_h"],1.5)
        self.assertEqual(rows[1]["conditions"]["electrode_firing_duration_h"],3)
        self.assertEqual(rows[0]["preparation_evidence"]["method"]["page"],2)
        self.assertEqual(rows[0]["preparation_evidence"]["applies_to"]["page"],6)
        self.assertNotIn("electrode_firing_atmosphere",rows[1]["conditions"])
        self.assertNotIn("fabrication",rows[1]["conditions"])
        self.assertIn("electrode_firing_atmosphere",rows[1]["missing_conditions"])
        self.assertNotIn("electrode_firing_temperature_C",rows[2]["conditions"])
        self.assertNotIn("preparation_evidence",rows[3])
        self.assertNotIn("fabrication",rows[4]["conditions"])
        self.assertIn("electrode_preparation_binding",rows[4]["missing_conditions"])

    def test_distinct_firing_temperatures_require_result_side_disambiguation(self):
        prep = self.preparation("AB1 cathode films on both sides were fired at 820 °C for 2 h in air. "
                                "AB1 cathode films on both sides were fired at 980 °C for 4 h in air.")
        ambiguous = self.row(link=prep[1]["candidate_id"],electrode_firing_temperature_C=980)
        clear = self.row(link=prep[0]["candidate_id"],electrode_firing_temperature_C=820)
        clear["evidence"][0]["text"] += " for the film fired at 820 °C."
        apply_preparations({"records":[ambiguous,clear]},prep,6)
        self.assertIn("electrode_preparation_binding",ambiguous["missing_conditions"])
        self.assertNotIn("electrode_firing_temperature_C",ambiguous["conditions"])
        self.assertEqual(clear["conditions"]["electrode_firing_duration_h"],2)

    def test_font_ligatures_and_temperature_symbol_preserve_source_anchor(self):
        text = "In the full cell, AB1 cathode layers were ﬁred at 870 ℃ for 3 h."
        selected, = self.preparation(text)
        self.assertEqual(selected["settings"]["electrode_firing_temperature_C"],870)
        self.assertEqual(selected["text"],text)
