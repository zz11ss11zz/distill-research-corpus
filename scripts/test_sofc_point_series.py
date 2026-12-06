import unittest
from sofc_point_series import extract_point_series


class PointSeriesTests(unittest.TestCase):
    def test_bind_each_temperature_and_skip_orphans(self):
        sentence = "The BaFeO3 cathode exhibits Rp of 0.91 Ω cm² at 520 °C and 0.23 Ω cm² at 650 °C."
        doc = {"path": "paper.pdf", "sha256": "sample"}
        def extract(source):
            return extract_point_series(doc, [(4, source)])
        self.assertEqual([(r["value"], r["conditions"]["temperature_C"]) for r in extract(sentence)],
                         [(0.91, 520), (0.23, 650)])
        for bad in (sentence.replace("at 520 °C", ""), sentence.replace("BaFeO3", "xBaFeO3"),
                    sentence.replace("cathode", "composite cathode"), "Smith et al. [2] found " + sentence):
            self.assertEqual(extract(bad), [])
