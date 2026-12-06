import unittest

from sofc_expansion_tables import extract_expansion_tables


class ExpansionTableTests(unittest.TestCase):
    def extract(self, header, rows, note="Reference temperature: 25 °C.", caption="Table IV. Measured thermal expansion coefficients"):
        table = "\n".join((caption, header, *rows, note))
        return extract_expansion_tables({"sha256": "hash", "path": "paper.pdf"}, [(7, table)])

    def test_composition_rows_reordered_columns_and_signed_coefficients(self):
        rows = self.extract("Material | α_c (10⁻⁶ K⁻¹) | Temperature (°C) | α_avg (10⁻⁶ K⁻¹) | α_a (10⁻⁶ K⁻¹)",
                            ["LaFeO3 | -2.1 | 600 | 3.1 | 4.2", "LaCoO3 | — | 500 | 7.2 | 8.9"])
        self.assertEqual([(r["sample"], r["conditions"]["direction"], r["value"]) for r in rows],
                         [("LaFeO3", "c", -2.1e-6), ("LaFeO3", "average", 3.1e-6),
                          ("LaFeO3", "a", 4.2e-6), ("LaCoO3", "average", 7.2e-6),
                          ("LaCoO3", "a", 8.9e-6)])
        self.assertEqual(rows[-1]["conditions"]["temperature_interval_C"], [25, 500])

    def test_initial_temperature_is_explicit_and_lattice_cells_are_not_tec(self):
        header = "T (K) c (Å) TEC (K⁻¹) along the b axis mean CTE (K⁻¹)"
        lines = ["300 1.2", "920 1.3 0.00002 0.00003"]
        args = (header, lines)
        title = "Table 8. Thermal expansion coefficients of SrTiO3"
        self.assertEqual(self.extract(*args, note="", caption=title), [])
        rows = self.extract(*args, note="Initial temperature of 300 K.", caption=title)
        self.assertEqual([(r["conditions"]["direction"], r["value"]) for r in rows], [("b", 2e-5), ("average", 3e-5)])
        self.assertEqual(rows[0]["conditions"]["temperature_interval_K"], [300, 920])

    def test_ambiguity_missing_unit_uncertain_column_count(self):
        header = "T (°C) α_c (10⁻⁶ K⁻¹) α_a (10⁻⁶ K⁻¹)"
        for cap, hdr, row in [
            ("Table 2. TEC of LaFeO3 and LaCoO3", header, "600 2 3"),
            ("Table 2. Literature TEC of LaFeO3", header, "600 2 3"),
            ("Table 2. TEC of LaFeO3", header, "600 2"),
            ("Table 2. TEC of LaFeO3", header.replace("α_a", "α_c"), "600 2 3"),
            ("Table 2. TEC of LaFeO3", header.replace(" (10⁻⁶ K⁻¹)", ""), "600 2 3"),
        ]:
            with self.subTest(cap=cap, hdr=hdr, row=row):
                self.assertEqual(self.extract(hdr, [row], caption=cap), [])
