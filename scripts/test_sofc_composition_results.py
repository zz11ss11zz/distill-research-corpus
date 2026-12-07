import unittest

from sofc_composition_results import extract_composition_results


def extract(*pages):
    doc = {"sha256": "example", "path": "test.pdf"}
    return extract_composition_results(doc, list(enumerate(pages, 1)))


class CompositionResultTests(unittest.TestCase):
    def test_shared_trailing_unit_and_multiple_specimens(self):
        for samples, numbers, expected in (
            ("NdFeO3 and LaFeO3", "125 and 180", [125, 180]),
            ("NdFeO3, LaFeO3 and SmFeO3", "125, 180 and 199", [125, 180, 199]),
        ):
            with self.subTest(numbers=numbers):
                rows = extract(f"At 650 °C in dry air, the conductivities of {samples} "
                               f"were {numbers} S/cm, respectively.")
                self.assertEqual([r["value"] for r in rows], expected)
                self.assertTrue(all(r["conditions"]["atmosphere"] == "dry air" for r in rows))

    def test_consecutive_statements_with_same_materials(self):
        first = "Electrical conductivities of NdFeO3 and LaFeO3 were measured in air at 710 °C."
        second = "Electrical conductivity reached 140 S/cm for NdFeO3 and 125 S/cm for LaFeO3."
        rows = extract(first + " " + second)
        self.assertEqual([(r["sample"], r["value"]) for r in rows], [("NdFeO3", 140), ("LaFeO3", 125)])
        self.assertTrue(all(len(r["source_locations"]) >= 2 for r in rows))
        self.assertEqual(extract(first.replace("NdFeO3 and LaFeO3", "BaCoO3") + " " + second), [])
        self.assertEqual(extract(first, second), [])
        self.assertEqual(extract(first.replace("710 °C", "620 °C and 710 °C") + " " + second), [])

    def test_refuses_ambiguous_pairing_conditions_and_other_specimens(self):
        base = "At 650 °C in air, the conductivities of NdFeO3 and LaFeO3 were 125 and 180 S/cm, respectively."
        self.assertFalse(extract(base.replace(", respectively", "")))
        self.assertFalse(extract(base.replace("650 °C", "650 °C and 750 °C")))
        self.assertFalse(extract(base.replace("NdFeO3 and", "NdFeO3, SmFeO3 and")))
        self.assertFalse(extract("The conductivity of BaCoO3 was measured in air. " + base.replace(" in air", "")))
        self.assertFalse(extract(base.replace("conductivities", "ionic conductivities")))

    def test_matching_family_for_impedance_configuration(self):
        method = "LaCo1−xFexO3 (LCF) electrodes were tested using LCF/GDC/LCF."
        result = ("For LaCo0.4Fe0.6O3 the ASR was about 0.32 Ω cm2 at 700 °C "
                  "in air under open circuit.")
        rows = extract(method, result)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["conditions"]["cell"], "LCF/GDC/LCF")
        self.assertTrue(rows[0]["approximate"])
        self.assertFalse(extract(method.replace("LaCo1", "SrCo1"), result))
        self.assertFalse(extract(method + " Samples were also tested with LCF/YSZ/LCF.", result))
