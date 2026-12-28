import unittest

from experimental_batch import known
from preparation_scope import classify_steps, source_quote_matches


class PreparationScopeTests(unittest.TestCase):
    def test_quote_equivalence_preserves_scientific_content_and_boundaries(self):
        page = "La(NO ₃)₃ was calci-\nned at 850˚C for 5 h. The ﬁlm was 20 µm thick."
        for quote in ["La(NO₃)₃ was calcined at 850 °C", "film was 20 μm thick", "5 h"]:
            self.assertTrue(source_quote_matches(quote, page), quote)
        for quote in ["La(NO₃)₂ was calcined", "50 °C", "0 μm", "20 mm", "850 K", "5 min"]:
            self.assertFalse(source_quote_matches(quote, page), quote)
        for quote, original in [("5 °C", "−5 °C"), ("1.0 MW", "1.0 mW"),
                                ("150 °C", "1 50 °C"), ("20 μm", "20 /H9262m"),
                                ("112", "112.5"), ("3 s", "0.3 s"), ("15%","1.5%")]:
            self.assertFalse(source_quote_matches(quote, original), (quote, original))

    def test_materials_measurement_specimens_and_unresolved_purpose_are_separate(self):
        def step(sample, stage, method, **fields):
            return dict(sample=sample, stage=stage, method=method, quote=method, page=1, inputs=[],
                        conditions={"operator": "≤", "temperature_C": 400}, **fields)
        rows = [
            step("working electrode", "electrode_fabrication", "Screen print the electrode ink."),
            step("solid substrate", "cell_assembly", "Fire the assembled substrate."),
            step("metal oxide", "material_synthesis", "Prepare oxide by a solid-state reaction."),
            step("analytical reference pellet", "cell_assembly", "Attach platinum wires as current collectors."),
            step("conductivity bar", "unresolved", "Connect leads to the four-probe contacts."),
            step("dosed specimen", "unresolved", "Cut a section for microscopy."),
            step("polymer strip", "test_preparation", "Make a testing coupon.", purpose="test_preparation"),
            step("unknown layer", "unresolved", "Coat the face.", purpose="unresolved"),
            step("reference pellet", "cell_assembly", "Connect leads for the four-probe test.",
                 purpose="material_preparation"),
            step("support", "cell_assembly", "Use the alternate sintering recipe.",
                 missing_fields=["temperature", "source_quote"]),
        ]
        text = " ".join(r["quote"] for r in rows[:-1])
        doc = dict(pages=[{"page": 1, "text": text}], sha256="hash", source_id="id", path="raw.pdf")
        groups = classify_steps(rows, doc, known)
        self.assertEqual([len(groups[k]) for k in ("preparation_steps", "test_preparation_steps",
                                                  "pending_preparation_steps")], [4, 4, 2])
        unknown = groups["pending_preparation_steps"][-1]
        self.assertEqual(unknown["reader_purpose"], "material_preparation")
        self.assertIn("conflicting_preparation_purpose", unknown["missing_fields"])
        incomplete = groups["preparation_steps"][-1]
        self.assertEqual(incomplete["status"], "preparation_fields_missing")
        self.assertEqual(incomplete["missing_fields"], ["source_quote", "temperature"])
        self.assertEqual(incomplete["conditions"], rows[-1]["conditions"])
        self.assertEqual(incomplete["quote"], rows[-1]["quote"])
        self.assertEqual(groups["test_preparation_steps"][0]["stage"], "cell_assembly")

    def test_only_unique_printed_process_modifiers_can_restore_a_shortened_quote(self):
        quote = "The oxide precursor was prepared by milling in a closed vessel."
        step = dict(sample="A", stage="material_synthesis", method="Milling", quote=quote, page=1,
                    inputs=[], conditions={}, missing_fields=["milling type", "duration"])
        def extract(text):
            doc = dict(pages=[{"page": 1, "text": text}], sha256="hash", source_id="id", path="raw.pdf")
            return classify_steps([step], doc, known)["preparation_steps"][0]
        wet = quote.replace("milling", "wet milling")
        dry = quote.replace("milling", "dry milling")
        row = extract(wet)
        self.assertEqual((row["method"], row["quote"], row["reader_quote"]), ("wet milling", wet, quote))
        self.assertEqual(row["missing_fields"], ["duration"])
        for source in (wet + " " + dry, wet.replace("oxide", "alloy"), wet.replace("wet", "not wet")):
            row = extract(source)
            self.assertEqual(row["method"], "Milling")
            self.assertIn("source_quote", row["missing_fields"])

    def test_a_quote_on_another_page_remains_pending_verification(self):
        doc = dict(pages=[{"page": 1, "text": "The pellet was characterized."},
                          {"page": 2, "text": "A resin was dried at 75 °C."}],
                   sha256="a", source_id="id", path="s.pdf")
        step = dict(sample="resin", stage="material_synthesis", purpose="material_preparation",
                    method="dry", page=1, quote="A resin was dried at 75 °C.", inputs=[], conditions={})
        row = classify_steps([step], doc, known)["preparation_steps"][0]
        self.assertEqual(row["missing_fields"], ["source_quote"])

    def test_geometry_of_tested_specimens_and_explicit_preparation_actions(self):
        cases = [
            ("The flexural tests used polyurethane coupons of 18 mm length.",
             "coupons of 18 mm length", "Mould test coupons.", True),
            ("Hardness was measured on a polished foil, 75 µm thick.",
             "polished foil, 75 μm thick", "Polish the foil.", True),
            ("The conductivity measurements used sintered disks of 8 mm diameter.",
             "sintered disks of 8 mm diameter", "Sinter disks.", True),
            ("Before flexural testing, the coupons of 18 mm length were hot pressed for 8 min.",
             "coupons of 18 mm length", "Hot press the coupons for 8 min.", False),
            ("The alumina disks of 8 mm diameter were sintered at 910 °C before hardness testing.",
             "alumina disks of 8 mm diameter", "Sinter the disks at 910 °C.", False),
            ("The films of 1 µm thickness were grown by sputtering before tensile testing.",
             "films of 1 µm thickness", "Grow the films by sputtering.", False),
        ]
        for text, quote, method, describes in cases:
            with self.subTest(text=text):
                doc = dict(pages=[{"page": 1, "text": text}], sha256="a", source_id="p", path="specimen.pdf")
                step = dict(page=1, quote=quote, method=method, conditions={"size": "as reported"},
                            purpose="material_preparation", sample="specimen", stage="material_synthesis", inputs=[])
                result = classify_steps([step], doc, known)
                if describes:
                    row = result["test_preparation_steps"][0]
                    self.assertEqual(row["record_kind"], "test_specimen_description")
                    self.assertIsNone(row["method"])
                    self.assertEqual(row["reader_method"], method)
                    self.assertEqual(row["reader_purpose"], "material_preparation")
                    self.assertEqual(row["specimen_description_evidence"]["text"], text)
                    self.assertEqual(row["conditions"], step["conditions"])
                    self.assertFalse(result["preparation_steps"])
                else:
                    self.assertEqual(result["preparation_steps"][0]["method"], method)
                    self.assertFalse(result["test_preparation_steps"])
