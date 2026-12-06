import unittest

from sofc_region_results import extract_region_results


class RegionMeasurements(unittest.TestCase):
    doc = {"sha256": "seed", "path": "test.pdf"}
    method = "The region of interest in the BSCF cathode micrograph was segmented."

    def extract(self, *sentences):
        return extract_region_results(self.doc, [(3, " ".join(sentences))])

    def test_named_region_percent(self):
        observation, = self.extract(self.method, "The void area fraction was 38.4%.")
        self.assertEqual((observation["sample"], observation["value"], observation["unit"]),
                         ("BSCF", 38.4, "%"))
        self.assertEqual(observation["conditions"]["measurement_scope"], "2D_image_region")

    def test_adjacent_pages_and_role_only(self):
        pages = [(2, "The anode image was binarized. The selected area measured 5 × 8 μm."),
                 (3, "The selected region of the anode was analyzed. The porosity was 0.22.")]
        observation, = extract_region_results(self.doc, pages)
        self.assertEqual(observation["conditions"]["region_dimensions"], [5, 8])
        self.assertEqual(observation["review_reason"], "material_composition_unresolved")
        self.assertEqual({item["page"] for item in observation["source_locations"]}, {2, 3})

    def test_exclude_non_observations_and_mixed_regions(self):
        for text in ("The assumed porosity was 0.3.", "The literature value of porosity was 0.6.",
                     "The porosity was 0.3 to 0.6.", "In a 3D tomogram the porosity was 0.3.",
                     "The simulated microstructure had a porosity of 0.3.",
                     "The percentage porosity was 0.3.",
                     "The ROI measured 8 × 8 × 5 μm. The porosity was 0.3.",
                     "ROI A and ROI B were compared. The porosity was 0.2.",
                     "The LSM cathode was introduced. The porosity was 0.3."):
            with self.subTest(text=text):
                self.assertEqual(self.extract(self.method, text), [])

    def test_missing_region_specimen_or_image_method(self):
        for text in ("Bulk cathode porosity was 40%.",
                     "The porosity of the ROI was 0.11.",
                     "The selected anode image region was segmented. The porosity was 0.39.",
                     "The cathode ROI in a segmented voxel image had a porosity of 0.39.",
                     "The selected cathode region was simulated. Its porosity was 0.39."):
            with self.subTest(text=text):
                self.assertEqual(self.extract(text), [])
