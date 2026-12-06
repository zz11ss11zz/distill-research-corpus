import unittest
from validate_source_reading import validate


class SourceReadingTests(unittest.TestCase):
    def test_reported_property_requires_record_and_valid_location(self):
        docs = [{"category": "paper", "sha256": "AF", "pages": [{"page": 2}]}]
        coverage = [{"source_sha256": "af", "property": "ASR", "status": "reported"}]
        reading = {"coverage": coverage, "records": []}
        with self.assertRaisesRegex(ValueError, "without a source result"):
            validate(reading, docs, ["ASR"])
        row = dict(source_sha256="af", property="ASR", value=0.15, unit="Ω cm²", sample="test electrode",
                   result_kind="scalar", conditions={}, evidence=[{"page": 2, "text": "Table 1"}], page=2)
        reading["records"] = [row]
        self.assertEqual(validate(reading, docs, ["ASR"])["records_by_kind"]["scalar"], 1)
        row["conditions"]["electrode_area"] = "10 mm diameter"
        with self.assertRaisesRegex(ValueError, "Length entered as area"):
            validate(reading, docs, ["ASR"])
        row["conditions"] = {"electrode_diameter_mm": 10}
        row["evidence"][0]["page"] = 3
        with self.assertRaisesRegex(ValueError, "locator"):
            validate(reading, docs, ["ASR"])
