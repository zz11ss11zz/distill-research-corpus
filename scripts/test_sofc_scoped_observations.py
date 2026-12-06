import unittest
from sofc_scoped_observations import extract_scoped, scoped_candidate


class ScopeTests(unittest.TestCase):
    def observations(self,text):
        return extract_scoped({"path":"article.pdf","sha256":"test"},[(3,text)],"ABF")

    def test_extents_and_comparison_roles(self):
        rows=self.observations("ABF conductivity ranged from 12 to 28 S/cm between 500 and 680 °C. "
                               "The anode was more porous than the cathode.")
        self.assertEqual(rows[0]["value"],[12,28])
        self.assertEqual(rows[0]["conditions"]["temperature_interval_C"],[500,680])
        self.assertEqual(rows[1]["conditions"]["comparison_role"],"cathode")
        self.assertIsNone(rows[1]["unit"])

    def test_cell_scope(self):
        rows=self.observations("At 720 °C the combined anode and cathode Rp of the full cell was 0.17 Ω cm² "
                               "whereas symmetric cell Rp was 0.52 Ω cm².")
        self.assertEqual([r["conditions"]["normalization"] for r in rows],
                         ["whole_cell_anode_plus_cathode","symmetric_cell_author_reported"])

    def test_property_and_partner(self):
        ionic="oxide_ion_conductivity"
        self.assertFalse(scoped_candidate(ionic,"Total conductivity reached 36 S/cm; ionic conductivity was undetermined."))
        self.assertTrue(scoped_candidate(ionic,"Oxide-ion conductivity was 0.012 S/cm in air."))
        ysz="ysz_high_temperature_compatibility"
        self.assertFalse(scoped_candidate(ysz,"YSZ was a reference. The cathode reacted with SDC."))
        self.assertTrue(scoped_candidate(ysz,"The cathode reacted with YSZ at 1100 °C."))
