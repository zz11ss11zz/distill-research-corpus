import unittest
from sofc_reported_power import extract


class ReportedPowerTests(unittest.TestCase):
    def rows(self, values="320 and 190", temps="750 and 700", prefix=""):
        text = (prefix + "Fig. 2 shows the single-cell performance of Ni-GDC/GDC/LSF operating at different "
                "temperatures with dry hydrogen as fuel and ambient air as oxidant. The maximum power densities "
                f"of the single-cell reach {values} mW cm /C02 at {temps} /C176C, respectively.")
        return extract({"path":"test.pdf","sha256":"test","pages":[
            {"page":1,"text":"La0.8Sr0.2FeO3 (LSF) was prepared."},{"page":3,"text":text}]})

    def test_order_units_and_location(self):
        rows=self.rows()
        self.assertEqual([(r["value"],r["temperature_C"]) for r in rows],[(320,750),(190,700)])
        self.assertEqual(rows[0]["sample"],"LSF")
        self.assertEqual(rows[0]["unit"],"mW/cm²")
        self.assertEqual([x["page"] for x in rows[0]["evidence"]],[3,1])

    def test_incomplete_or_secondary_series(self):
        self.assertFalse(self.rows(temps="750 and 700 and 650"))
        self.assertFalse(self.rows(prefix="In previous work "))
