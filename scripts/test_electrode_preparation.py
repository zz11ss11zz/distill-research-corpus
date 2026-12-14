import unittest
from itertools import permutations

from electrode_preparation import (electrode_preparations, apply_preparations,
                                   reported_electrode_protocols, bind_reported_electrode_step)


class ElectrodePreparationTests(unittest.TestCase):
    def preparation(self, text):
        return electrode_preparations([{"page":2,"text":text}])

    def row(self, sample="AB1 cathode", kind="symmetric_cell", link=None, **conditions):
        return dict(sample=sample, property="ASR", result_kind="scalar", page=6,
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

    def test_sample_labelled_shared_step_requires_unique_device_and_source_evidence(self):
        quote = "fired at 925 °C for 90 min in dry oxygen"
        method = ("Symmetric cells were prepared with BixMnO3 electrodes. The electrolyte substrate was compacted and "
                  "sintered at 1400 °C for 8 h. Both cathodes were printed and " + quote + ".")
        pages = [{"page": 2, "text": method}, {"page": 6, "text": "Results for Bi0.1MnO3 and Bi0.12MnO3 cathodes."}]
        step = dict(stage="electrode_fabrication", purpose="material_preparation", page=2, quote=quote,
                    sample="Bi0.1MnO3 and Bi0.12MnO3 symmetric electrodes", conditions={"atmosphere": "dry oxygen"})
        def record(label="Bi0.1MnO3", cell="symmetric cell"):
            row = self.row(label+" cathode", kind="cathode", cell=cell)
            row.update(measurement_evidence=row["evidence"][0], evidence_type="direct_measurement",
                       missing_conditions=["electrode_preparation_binding", "normalization"])
            row["evidence"].append({"page": 2, "text": "Cell preparation."})
            return row
        steps = reported_electrode_protocols([step], pages)
        original = record()
        linked = bind_reported_electrode_step(original, steps, pages)
        self.assertEqual(linked["conditions"]["electrode_firing_temperature_C"], 925)
        self.assertEqual(linked["conditions"]["electrode_firing_duration_h"], 1.5)
        self.assertEqual(linked["conditions"]["electrode_firing_atmosphere"], "dry oxygen")
        self.assertEqual(linked["missing_conditions"], ["normalization"])
        self.assertNotIn("electrode_firing_duration_h", original["conditions"])
        self.assertEqual(linked["preparation_evidence"]["method"]["page"], 2)
        self.assertEqual(linked["preparation_evidence"]["applies_to"]["page"], 6)
        stack = "Bi0.1MnO3 | ZrO2 (QZ) | Bi0.1MnO3, symmetric cell"
        result = record(cell=stack)
        for middle in ("QZ", "ZrO2", "YSZ", "GDC"):
            bare = dict(step, sample=f"Bi0.1MnO3 | {middle} | Bi0.1MnO3")
            candidates = reported_electrode_protocols([bare], pages)
            updated = bind_reported_electrode_step(result, candidates, pages)
            self.assertEqual("electrode_firing_temperature_C" in updated["conditions"], middle in {"QZ", "ZrO2"})
            self.assertIs(original, bind_reported_electrode_step(original, candidates, pages))
        for row, candidates in [
            (record("Bi0.15MnO3"), steps), (record(cell="full cell"), steps),
            (original, steps+steps),
            (original, reported_electrode_protocols([dict(step, stage="material_synthesis")], pages)),
            (original, reported_electrode_protocols([dict(step, quote=quote.replace("925","1400"))], pages)),
            (original, reported_electrode_protocols([dict(step, sample="Bi0.1MnO3 symmetric reference electrode")], pages)),
        ]:
            self.assertIs(row, bind_reported_electrode_step(row, candidates, pages))
        self.assertNotIn(1400, [c["settings"]["electrode_firing_temperature_C"] for c in electrode_preparations(pages)])
        for wrong_method in (method.replace("BixMnO3", "Bi0.2MnO3"), method.replace("BixMnO3", "LaxMnO3")):
            wrong_pages = [dict(pages[0], text=wrong_method), pages[1]]
            protocols = reported_electrode_protocols([step], wrong_pages)
            self.assertIs(original, bind_reported_electrode_step(original, protocols, wrong_pages))

    def test_composition_qualifier_requires_source_substitution_and_equal_stack_ends(self):
        label = "La0.75Sr0.25MnO3"
        quote = "fired at 920 °C for 75 min in air"
        method = "Symmetric cells used La1-ySryMnO3 electrodes. The cathodes were printed and " + quote + "."
        pages = [{"page":2, "text":method}, {"page":6, "text":"Measured ASR for " + label + "."}]
        step = dict(stage="electrode_fabrication", purpose="material_preparation", page=2, quote=quote,
                    sample="Separate La0.75Sr0.25MnO3 and La0.8Sr0.2MnO3 symmetric electrodes")
        protocols = reported_electrode_protocols([step], pages)
        def record(sample, cell):
            row = self.row(sample, kind="cathode", cell=cell)
            row.update(measurement_evidence=row["evidence"][0], evidence_type="direct_measurement",
                       missing_conditions=["electrode_preparation_binding", "normalization"])
            row["evidence"].append({"page":2, "text":"Cell preparation."})
            return row
        cell = f"{label} | QZ | {label} symmetric cell"
        sample = label + " (y = .25) cathode"
        original = record(sample, cell)
        linked = bind_reported_electrode_step(original, protocols, pages)
        self.assertEqual(linked["conditions"]["electrode_firing_temperature_C"], 920)
        self.assertEqual(linked["missing_conditions"], ["normalization"])
        proof = linked["preparation_evidence"]["composition_assignment"]
        self.assertEqual(proof, {"variable":"y", "value":".25", "source":{"page":2, "text":"La1-ySryMnO3"}})
        for qualifier in ("(y = .25)", "y=.25"):
            for fields in permutations((label, "cathode", qualifier)):
                row = record(" ".join(fields), cell)
                updated = bind_reported_electrode_step(row, protocols, pages)
                self.assertEqual(updated["preparation_evidence"]["composition_assignment"], proof, fields)
                self.assertEqual(updated["conditions"], linked["conditions"], fields)
        for name, stack in [(sample.replace(".25)", ".75)"), cell), (sample.replace("y =", "x ="), cell),
                            (label + " (y=.25, cell B)",cell), (sample+" versus another cathode",cell),
                            (sample, cell.replace("| QZ |", "| QZ | AF1 +")), (sample, "symmetric cell"),
                            (sample, cell+" versus the reference cell"),
                            (sample + " (y=.25)", cell), (sample.replace("(y = .25)", "(y = .25, .50)"), cell),
                            (sample + " and La0.8Sr0.2MnO3", cell), (sample + " sample B", cell),
                            ("electrode " + sample, cell), (label + " cathode (y > .25)", cell)]:
            row = record(name, stack)
            self.assertIs(row, bind_reported_electrode_step(row, protocols, pages))
        other_variant = dict(step, sample=step["sample"]+" in cell B")
        self.assertIs(original, bind_reported_electrode_step(original, reported_electrode_protocols([other_variant], pages), pages))
        # A single named subject can still express a two-specimen observation.
        for comparison in (dict(original, result_kind="qualitative", value="Lower ASR than the undoped reference."),
                           dict(original, quantity_relation={"operation":"difference","operands":[label,"control"]})):
            self.assertIs(comparison, bind_reported_electrode_step(comparison, protocols, pages))

    def test_font_ligatures_and_temperature_symbol_preserve_source_anchor(self):
        text = "In the full cell, AB1 cathode layers were ﬁred at 870 ℃ for 3 h."
        selected, = self.preparation(text)
        self.assertEqual(selected["settings"]["electrode_firing_temperature_C"],870)
        self.assertEqual(selected["text"],text)

    def test_same_page_composite_series_require_the_figure_and_primary_firing_setting(self):
        prep = electrode_preparations([{"page":4, "text":
            "The PX+ZT cathodes on both faces were fired at 810 °C in oxygen for 1 h. "
            "Figure 11 shows the composition series. At 610 °C the resistance is 0.4. "
            "For the PX+ZT 82 composite cathodes, specimens were sintered at 790, 830, and 870 °C in air for 3 h. "
            "The firing series is displayed in Figure 12. The cathode fired at 830 °C gave resistance values of "
            "0.2 and 0.3, lower than those of the composite fired at 790 °C."}])
        def measurement(figure, value, sample="PX+ZT 82", detail=""):
            row = self.row(sample=sample,kind="composite_cathode",cell="PX+ZT|ZT|PX+ZT")
            row["value"] = value
            row["measurement_evidence"] = {"page":6, "text":f"Figure {figure}, R at 790 °C. {detail}"}
            return row
        first = measurement(11,0.4)
        second = measurement(12,0.3)
        conflict = measurement(12,0.2,detail="Film fired at 790 °C.")
        wrong_mix = measurement(12,0.2,sample="PX+ZT 28")
        wrong_mix["conditions"]["method"] = "EIS"
        ambiguous = measurement(12,0.5)
        apply_preparations({"records":[first,second,conflict,wrong_mix,ambiguous]},prep,6)
        self.assertEqual(first["conditions"]["electrode_firing_temperature_C"],810)
        self.assertEqual(first["conditions"]["electrode_firing_atmosphere"],"oxygen")
        self.assertEqual(second["conditions"]["electrode_firing_temperature_C"],830)
        self.assertEqual(second["conditions"]["comparison_electrode_firing_temperature_C"],790)
        self.assertEqual(second["conditions"]["electrode_firing_atmosphere"],"air")
        self.assertEqual(second["preparation_evidence"]["series"]["page"],4)
        self.assertEqual(second["preparation_evidence"]["applies_to"]["page"],6)
        for row in (conflict,wrong_mix,ambiguous):
            self.assertNotIn("preparation_evidence",row)

    def test_preparation_passages_and_microscopy_captions_are_not_competing_cell_recipes(self):
        pages = [{"page":2,"text":"OP4 slurry was printed onto one side and fired at 920 °C for 3 h to form a single cell. "
                               "Aged OP4 electrodes were annealed after exposure at 650 °C for 70 h."},
                 {"page":6,"text":"Figure 3b shows the surface SEM image of the OP4 cathode fired at 920 °C for 3 h."}]
        prep = electrode_preparations(pages)
        cell = self.row(sample="OP4 full cell",kind="full_cell",
                        fabrication={"temperature_C":920,"duration_h":3,"electrode_firing_method":"as printed"})
        surface = self.row(sample="OP4 cathode",kind="cathode",method="surface SEM")
        surface["evidence"] = [{"page":6,"text":"Figure 3b shows pores."}]
        powder = self.row(sample="OP4 dense bar",kind="cathode",method="SEM")
        powder["evidence"] = [{"page":6,"text":"Figure 3a shows grains."}]
        apply_preparations({"records":[cell,surface,powder]},prep,6)
        self.assertEqual(cell["conditions"]["electrode_firing_temperature_C"],920)
        self.assertEqual(cell["conditions"]["fabrication"],{"temperature_C":920,"duration_h":3,"electrode_firing_method":"as printed"})
        self.assertNotIn("preparation_review_candidates",cell)
        self.assertEqual(surface["preparation_evidence"]["method"]["page"],6)
        self.assertNotIn("preparation_evidence",powder)

    def test_assembly_conditions_require_the_same_stack_and_measured_figure(self):
        prep = electrode_preparations([
            {"page":2,"text":"The membrane electrode assembly (Ni-YSZ|SDC|AB-CD) was fired at 970 °C for 4 h."},
            {"page":5,"text":"A single cell with the configuration Ni-YSZ|YSZ|SDC|AB-CD was used. Figure 9 shows its power curves."}])
        def cell(stack,figure):
            r = self.row(sample="AB-CD full cell",kind="full_cell",cell=stack)
            r["page"] = 5
            r["measurement_evidence"] = {"page":5,"text":f"Figure {figure}: power curve."}
            return r
        target = cell("Ni-YSZ|YSZ|SDC|AB-CD",9)
        wrong = cell("Ni-YSZ|Other|SDC|AB-CD",9)
        different = cell("Ni-YSZ|YSZ|SDC|AB-CD",3)
        apply_preparations({"records":[target,wrong,different]},prep,6)
        self.assertEqual(target["conditions"]["assembly_firing_temperature_C"],970)
        self.assertEqual(target["conditions"]["assembly_firing_duration_h"],4)
        self.assertEqual(target["preparation_evidence"]["step_role"],"assembly_firing")
        self.assertNotIn("electrode_firing_temperature_C",target["conditions"])
        self.assertNotIn("preparation_evidence",wrong)
        self.assertNotIn("preparation_evidence",different)

    def test_symmetric_device_and_layers_keep_their_own_heat_treatments(self):
        quote = "the symmetrical cells were fired at 900 °C for 5 h in air"
        method = ("On the QZ substrate a thin film was coated and fired at 630 °C for 1 h. "
                  "The MB1 ink was printed on both sides and finally " + quote + ".")
        pages = [{"page":2,"text":method}]
        prep = electrode_preparations(pages)
        device = next(c for c in prep if c["step_role"] == "assembly_firing")
        self.assertEqual([(c["settings"]["electrode_firing_temperature_C"],c["step_role"]) for c in prep],
                         [(630,"electrode_layer_firing"),(900,"assembly_firing")])
        treatments = [{"step_role":"thin layer","temperature_C":630,"duration_h":1}]
        correct = self.row(sample="MB1 cathode",kind="cathode",cell="MB1/QZ/MB1 symmetric cell",
                           electrode_preparation=treatments,link=device["candidate_id"])
        wrong = self.row(sample="MB1 cathode",kind="cathode",cell="MB1/YZ/MB1 symmetric cell",
                         link=device["candidate_id"])
        apply_preparations({"records":[correct,wrong]},prep,6)
        self.assertEqual(correct["conditions"]["assembly_firing_duration_h"],5)
        self.assertEqual(correct["conditions"]["electrode_preparation"],treatments)
        self.assertNotIn("electrode_firing_temperature_C",correct["conditions"])
        self.assertNotIn("assembly_firing_temperature_C",wrong["conditions"])
        # The same correction applies to an earlier reading with a stale role.
        old = dict(correct,preparation_evidence=dict(correct["preparation_evidence"],step_role="electrode_layer_firing"),
                   conditions={"cell":"MB1/QZ/MB1 symmetric cell","electrode_firing_temperature_C":900,
                               "electrode_firing_duration_h":1,"electrode_preparation":treatments})
        step = dict(stage="cell_assembly",purpose="material_preparation",page=2,quote=quote,sample="MB1/QZ/MB1")
        fixed = bind_reported_electrode_step(old,reported_electrode_protocols([step],pages),pages)
        self.assertEqual(fixed["conditions"]["assembly_firing_duration_h"],5)
        self.assertEqual(fixed["conditions"]["electrode_firing_duration_h"],1)
        self.assertNotIn("electrode_firing_temperature_C",fixed["conditions"])
        self.assertEqual(fixed["preparation_evidence"]["step_role"],"assembly_firing")
        self.assertIn("electrode_firing_temperature_C",old["conditions"])
