from copy import deepcopy
import unittest

from power_atmosphere import check_power_atmosphere


class PowerAtmosphereTests(unittest.TestCase):
    def setUp(self):
        self.row = {"conditions": {"temperature_C": 625, "cell": "anode X / electrolyte Z / cathode Y",
                                   "atmosphere": {"fuel": "humidified H₂", "oxidant": "air"}},
                    "evidence": [{"page": 2, "text": "Cell power measurement"}]}

    def test_other_protocol_on_same_cell_and_page_does_not_supply_power_gas(self):
        original = "Impedance spectra on this single cell were measured using humidified hydrogen and air."
        pages = [{"page": 2, "text": original + " The peak power density was 310 mW/cm²."}]
        claims = deepcopy(self.row["conditions"]["atmosphere"])
        for quote in [None, original, "Power density was obtained with humidified hydrogen and air.",
                      "on this single cell were measured using humidified hydrogen and air"]:
            with self.subTest(quote=quote):
                row = deepcopy(self.row)
                if quote:
                    row["power_atmosphere_evidence"] = {"applicability": "power_test", "page": 2, "text": quote}
                check_power_atmosphere(row, pages)
                self.assertNotIn("atmosphere", row["conditions"])
                self.assertEqual(row["conditions"]["temperature_C"], 625)
                pending = row["pending_protocol_conditions"]["atmosphere"]
                self.assertEqual(pending["reported_conditions"]["atmosphere"], claims)
                self.assertEqual(pending["source_evidence"][0]["applicability"], "other_protocol")
                self.assertEqual(pending["source_evidence"][0]["text"], original)

    def test_direct_and_explicitly_shared_gas_supported_by_actual_page(self):
        for quote, basis in [
            ("Current–voltage measurements used humidified H₂ as fuel and air as oxidant.", "power_test"),
            ("All single-cell tests used wet hydrogen as fuel and air as oxidant.", "all_cell_tests"),
            ("Both impedance and current–voltage measurements used wet hydrogen and air.", "all_cell_tests"),
        ]:
            with self.subTest(quote=quote):
                row = deepcopy(self.row)
                row["power_atmosphere_evidence"] = {"page": 1, "text": quote, "applicability": basis}
                check_power_atmosphere(row, [{"page": 1, "text": quote}])
                self.assertEqual(row["conditions"]["atmosphere"], self.row["conditions"]["atmosphere"])
                self.assertEqual(row["power_atmosphere_evidence"]["applicability"], basis)

    def test_wrong_gas_fraction_page_or_reused_other_protocol_does_not_pass(self):
        quote = "Cell power densities were measured using humidified H₂ (2 vol% water) and air."
        pages = [{"page": 1, "text": quote}, {"page": 2, "text": "Table of results."}]
        for page, fraction, basis in [(1, 8, "power_test"), (2, 2, "power_test"), (1, 2, "other_protocol")]:
            row = deepcopy(self.row)
            row["conditions"]["atmosphere"]["fuel_water_percent"] = fraction
            row["power_atmosphere_evidence"] = {"page": page, "text": quote, "applicability": basis}
            check_power_atmosphere(row, pages)
            self.assertNotIn("atmosphere", row["conditions"])
            self.assertIn("atmosphere", row["missing_conditions"])
