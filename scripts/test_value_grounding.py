import unittest

from value_grounding import grounding_issues


class ValueGroundingTests(unittest.TestCase):
    def test_mismatched_atmosphere_and_negative_statement(self):
        self.assertIn("atmosphere_grounding", self.check_claim(
            "A12 measured 21 S/cm at 640 °C in argon.", conditions={"atmosphere": "air"}))
        self.assertIn("qualitative_grounding", self.check_claim(
            "A12 was not porous.", result_kind="qualitative", value="porous"))

    def check_claim(self, quote, *, source=None, page=1, temperature=640, **override):
        record = dict(page=1, result_kind="scalar", value=21, unit="S/cm", sample="A12",
                      conditions={"temperature_C": temperature},
                      evidence=[{"page": page, "text": quote}])
        record.update(override)
        return grounding_issues(record, {1: source if source is not None else quote, 2: quote})

    def test_numeric_claim_is_distinct_from_quoting_a_real_sentence(self):
        quote = "A12 measured 21 S/cm at 640 °C in air."
        self.assertEqual(self.check_claim(quote), [])
        for value in [210, -21, 2.1, 1]:
            self.assertIn("value_grounding", self.check_claim(quote, value=value))
        self.assertIn("unit_grounding", self.check_claim(quote, unit="mS/cm"))
        self.assertIn("sample_value_pairing", self.check_claim(quote, sample="A1"))
        self.assertIn("temperature_grounding", self.check_claim(quote, temperature=650))
        self.assertIn("source_value_anchor", self.check_claim(quote, page=2))
        self.assertIn("source_value_anchor", self.check_claim(quote, source="A12 measured 221 S/cm at 640 °C."))
        self.assertIn("temperature_grounding", self.check_claim(quote, conditions={"temperature": "650 °C"}))

    def test_rate_is_not_a_temperature(self):
        for unit in ("°C", "degC", "deg C"):
            self.assertFalse(self.check_claim(f"A12 measured 21 mAh/g at 0.5C and 25 {unit}.",
                                              temperature=25, unit="mAh/g"))
        self.assertTrue(self.check_claim("A12 measured 21 mAh/g at 0.5C.", temperature=0.5, unit="mAh/g"))

    def test_ambiguous_number_boundaries_and_clipped_units(self):
        for value, literal in ((21, "210"), (21, "1,021"), (1, "1,021"), (21, "1 021"),
                               (21, "1.21"), (21, "0.21"), (21, "− 21")):
            self.assertTrue(self.check_claim(f"A12 measured {literal} S/cm at 640 °C.", value=value), literal)
        quote = "A12 at 640 °C delivered 21 mW"
        self.assertTrue(self.check_claim(quote, unit="mW", source=quote + "/cm² in air."))
        self.assertEqual(self.check_claim(quote, unit="mW", source=quote + " in air."), [])

    def test_scientific_notation_case_and_denominators(self):
        for result in ("2.1 × 10¹", "2.1 × 10^1", "2.1e+01", "21.00"):
            self.assertEqual(self.check_claim(f"A12 measured {result} S/cm at 640 °C."), [], result)
        for result in ("−21", "2.1e−1", "21 × 10⁻³", "21.1", "1.21"):
            self.assertTrue(self.check_claim(f"A12 measured {result} S/cm at 640 °C."), result)
        quote = "A12 delivered 21 mW cm⁻² at 640 ◦C."
        self.assertEqual(self.check_claim(quote, unit="mW·cm^-2"), [])
        for unit in ("MW cm⁻²", "mW", "W cm⁻²", "mW cm²"):
            self.assertTrue(self.check_claim(quote, unit=unit), unit)
        self.assertEqual(self.check_claim("A12 measured 2.1 × 10⁻⁵ K⁻¹ at 640 °C.",
                                          value=2.1e-5, unit="K-1"), [])

    def test_multi_sample_table_and_sentence_cannot_certify_a_swapped_value(self):
        for quote in ("A12 and B13 reached 14 and 21 S/cm at 640 °C, respectively.",
                      "A12 640 °C 14 S/cm\nB13 640 °C 21 S/cm",
                      "A12 12 W/cm², B13 21 S/cm at 640 °C.",
                      "Sample S/cm 640 °C\nA12 14\nB13 21"):
            self.assertTrue(self.check_claim(quote), quote)
        source = "A12 640 °C 21 S/cm\nB13 640 °C 14 S/cm"
        self.assertEqual(self.check_claim(source.splitlines()[0], source=source), [])
        self.assertTrue(self.check_claim(source.splitlines()[1], source=source))
        self.assertTrue(self.check_claim("LaFeO3 reached 21 S/cm and LaCoO3 reached 14 mS/cm at 640 °C.",
                                        sample="LaCoO3"))

    def test_intervals_bounds_and_unreadable_text_remain_explicit(self):
        quote = "A12 measured 18 to 21 S/cm at 640 °C."
        self.assertEqual(self.check_claim(quote, result_kind="interval", value=[18, 21]), [])
        self.assertTrue(self.check_claim(quote, result_kind="interval", value=[21, 18]))
        self.assertTrue(self.check_claim(quote))
        self.assertTrue(self.check_claim("A12 measured >21 S/cm at 640 °C."))
        bound = "A12 measured ≥21 S/cm at 640 °C."
        self.assertEqual(self.check_claim(bound, result_kind="bound", operator=">="), [])
        for operator in (None, "<=", ">", "<"):
            self.assertIn("bound_grounding", self.check_claim(bound, result_kind="bound", operator=operator))
        self.assertTrue(self.check_claim(quote, source=""))
        self.assertEqual(self.check_claim("A12 was porous.", result_kind="qualitative", value="porous"), [])
