import unittest
from sofc_reported_properties import extract_properties
from sofc_reported_power import extract


class PropertyTests(unittest.TestCase):
    def doc(self, text):
        return {"path":"example.pdf","sha256":"test","category":"paper","pages":[{"page":1,"text":text}]}

    def test_table_column_count_and_normalization(self):
        header="Table 4 The fitting parameters as a function of temperature for ABC/SDC/ABC in air under zero dc bias conditions (standard deviations 5%). T (◦ C) 500 600 L (H) 4 ASR (/DEL cm2 ) "
        rows=extract_properties([self.doc(header+"1.5 0.3")])
        self.assertEqual([(r["value"],r["conditions"]["temperature_C"]) for r in rows],[(1.5,500),(0.3,600)])
        self.assertEqual(rows[0]["conditions"]["normalization"],"as_reported_in_symmetric_cell_table")
        self.assertFalse(extract_properties([self.doc(header+"1.5")]))

    def test_conductivity_by_composition_and_temperature(self):
        source = ("Table IV. Total conductivity (S/cm) in air\n"
                  "Sample 550 °C 675 °C\nLaFeO3 25 41\nSrFeO3 14\nLaCoO3 93 75")
        rows = extract_properties([self.doc(source)])
        self.assertEqual([(r["sample"], r["conditions"]["temperature_C"], r["value"]) for r in rows],
                         [("LaFeO3", 550, 25), ("LaFeO3", 675, 41),
                          ("LaCoO3", 550, 93), ("LaCoO3", 675, 75)])
        self.assertEqual(rows[0]["conditions"]["atmosphere"], "air")
        transposed = source.splitlines()[0] + "\nTemperature (°C) LaFeO3 LaCoO3\n675 41 75"
        self.assertEqual([(r["sample"], r["value"]) for r in extract_properties([self.doc(transposed)])],
                         [("LaFeO3", 41), ("LaCoO3", 75)])
        for changed in (source.replace("550", "675"), source.replace("Total", "Calculated total"),
                        source.replace("S/cm", "mS/cm"), source.replace("Total", "Ionic")):
            self.assertFalse(extract_properties([self.doc(changed)]))

    def test_panel_series_requires_matching_gas_and_order(self):
        text=("LaFeO3 (LF). Fig. 4a shows the I–V curves of the cell with an electrolyte thickness of 10 µm at various "
              "temperatures between 400 and 700 °C while applying air as the cathode atmosphere and hydrogen as the anode fuel. "
              "High power densities were achieved. For example, at an operating temperature of 600 °C, the peak power density reached ∼500 mW cm−2. "
              "A peak power density of ∼500 mW cm−2 at 600 °C was achieved for an anode-supported cell using a LF cathode. "
              "Fig. 4. Curves with (a) air and (b) oxygen as the cathode atmosphere and hydrogen as the anode fuel. "
              "The electrolyte fuel cell with LF cathode was fabricated which delivered peak power densities of 500 and 120 mW cm−2 at 600 and 450 °C, respectively. "
              "For a cell with a LF cathode, the corresponding peak power densities are 500 and 120 mW cm−2, respectively.")
        self.assertEqual([r["value"] for r in extract(self.doc(text))],[500,120])
        self.assertEqual(len(extract(self.doc(text.replace("(a) air","(a) oxygen")))),1)
        self.assertEqual(len(extract(self.doc(text.replace("are 500 and 120","are 120 and 500")))),1)
