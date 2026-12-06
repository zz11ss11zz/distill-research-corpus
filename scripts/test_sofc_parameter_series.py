import unittest

from sofc_parameter_series import extract_parameter_series


class ParameterSeriesTests(unittest.TestCase):
    family = "LaCo1−yFeyO3"
    method = ("An AC impedance spectroscopy experiment at 700 °C under OCV used "
              "LaCo1−yFeyO3-SDC/SDC/LaCo1−yFeyO3-SDC symmetric cells.")
    result = ("For y=0.8 and 0.2, the ASR was 0.87 and 1.19 Ω cm2 at 700 °C, "
              "respectively.")
    power = ("The single-cell power density was measured with Ni-SDC/SDC/LaCo1−yFeyO3-SDC "
             "using dry hydrogen as fuel and oxygen as oxidant. "
             "At 700 °C the peak power density for y=0.2 and 0.8 was "
             "900 and 1310 mW/cm², respectively.")

    def extract(self, *texts):
        return extract_parameter_series({"sha256":"test","path":"test.pdf"}, list(enumerate(texts,1)))

    def test_reordered_axis_composite_and_scope(self):
        rows = self.extract(self.method + " " + self.result + " " + self.power)
        self.assertEqual([(r["composition_parameter"]["y"], r["value"]) for r in rows],
                         [(0.8,0.87),(0.2,1.19),(0.2,900),(0.8,1310)])
        self.assertTrue(all(r["sample"].endswith("-SDC") for r in rows))
        self.assertEqual(rows[1]["conditions"]["pending_comparison_fields"], ["atmosphere"])
        self.assertEqual(rows[2]["conditions"]["oxidant"], "oxygen")
        self.assertEqual(rows[2]["unit"], "mW/cm²")

    def test_competing_axes_temperatures_lengths_and_units(self):
        for edited in [
            self.result.replace("and 0.2", "and 0.8"),
            self.result.replace("at 700 °C", "at 700 °C and 800 °C"),
            self.result.replace("and 0.2", ", 0.4 and 0.2"),
            self.result.replace("respectively", "under load"),
            self.result.replace("y=", "x="),
            self.result.replace("Ω cm2", "Ω"),
        ]:
            with self.subTest(edited=edited):
                self.assertFalse(self.extract(self.method + " " + edited))

    def test_geometry_change_cannot_lend_a_gas(self):
        self.assertFalse(self.extract(self.method, self.power.split(". ")[-1]))
        self.assertFalse(self.extract(self.method + " " + self.power.split(". ")[-1]))
        self.assertEqual(self.extract(self.method + " " + self.result)[0]["conditions"]["atmosphere"], None)
